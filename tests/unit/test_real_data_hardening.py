from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.cli.output import configure_streams, safe_echo, safe_text
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError
from glassbox.core.settings import Settings
from glassbox.engine.types import DatasetRef
from glassbox.ingest import convert
from glassbox.ingest.formats import detect_trailing_summary_rows
from glassbox.ingest.registry import ingest_dataset
from glassbox.modeling.preprocessing.portable import frame_from_arrow
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.profiling.classifier import (
    ClassifierConfig,
    _detect_date_format,
    classify_columns,
)
from glassbox.profiling.models import (
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
)
from glassbox.storage.local import LocalDatasetStorage


def lending_like_csv(
    path: Path,
    rows: int = 5_000,
    *,
    interior_summaries: bool = False,
    sparse_numeric: bool = False,
) -> Path:
    """Build a bounded synthetic loan file with dates and padded summaries."""
    names = [
        "id",
        "amount",
        "int_rate",
        "term",
        "emp_length",
        "issue_d",
        "earliest_cr_line",
        "token",
        "stray_numeric",
        "borrower_note",
        "loan_status",
        "ambiguous_date",
        "sparse_numeric",
        "leading_code",
        *[f"extra_{index}" for index in range(28)],
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(names)
        for index in range(rows):
            note = "line one, quoted\n第二行 😀" if index == 12 else f"note {index}"
            row: list[object] = [
                index + 1,
                1000.25 + index,
                12.5,
                " 36 months",
                "10+ years" if index % 3 else "< 1 year",
                "Dec-2015",
                "Aug-2003",
                "NAME" if index % 2 else "N/A",
                "unknown" if index == 4_500 else index * 2,
                note,
                "Fully Paid" if index % 2 else "Charged Off",
                "01/02/2020",
                str(index + 0.5) if sparse_numeric and index >= 4_096 else "",
                "00123" if index % 2 else "00456",
                *[index % 5 for _ in range(28)],
            ]
            if index < 3:
                row[10] = ""
            writer.writerow(row)
            if interior_summaries and index in {4_400, 4_700}:
                writer.writerow(
                    [
                        "Total amount funded in policy code 1",
                        *("" for _ in range(len(names) - 1)),
                    ]
                )
                writer.writerow(
                    [
                        "Total amount funded in policy code 2",
                        *("" for _ in range(len(names) - 1)),
                    ]
                )
        writer.writerow(
            ["Total amount funded in policy code 1", *([""] * (len(names) - 1))]
        )
        writer.writerow(
            ["Total amount funded in policy code 2", *([""] * (len(names) - 1))]
        )
    return path


def _run_settings(
    tmp_path: Path,
) -> tuple[Settings, LocalDatasetStorage, ResourceBudget]:
    settings = Settings(home=tmp_path / "home", _env_file=None)
    return (
        settings,
        LocalDatasetStorage(settings.home),
        ResourceBudget(memory_gb=2, threads=1, time_minutes=2),
    )


def test_footer_detector_flags_only_low_fill_trailing_records(tmp_path: Path) -> None:
    source = lending_like_csv(tmp_path / "loans.csv", rows=20)
    footer = detect_trailing_summary_rows(source)
    assert len(footer) == 2
    assert footer[-1].line_number is None
    assert "Total amount funded in policy code 2" in footer[-1].escaped_text
    assert footer[-1].non_empty_fields == 1
    assert footer[-1].fill_ratio == pytest.approx(1 / 42)


def test_footer_and_column_fallback_are_reported_and_nulls_preserved(
    tmp_path: Path,
) -> None:
    source = lending_like_csv(tmp_path / "loans.csv")
    settings, storage, budget = _run_settings(tmp_path)
    report = ingest_dataset(source, storage, settings, budget)
    assert report.rows == 5_000
    assert report.footer_rows == 2
    assert [item["line_number"] for item in report.footer_examples] == [5_003, 5_004]
    assert any(item.subject == "trailing_summary_rows" for item in report.decisions)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata_store:
        from glassbox.orchestration.register import register_ingested_dataset

        registered = register_ingested_dataset(
            metadata_store,
            report,
            storage_uri=str(storage.dataset_path(report.dataset_hash)),
        )
        ledger_entries = metadata_store.ledger_store_for(
            registered.run_id
        ).list_for_run(registered.run_id)
    footer_entries = [
        entry for entry in ledger_entries if entry.subject == "trailing_summary_rows"
    ]
    assert len(footer_entries) == 2
    assert footer_entries[0].confidence == 0.9
    assert footer_entries[0].alternatives == ["keep as data"]
    assert footer_entries[0].overridable is True
    fallbacks = {
        str(item.evidence.get("offending_value"))
        for item in report.decisions
        if item.decision == "type_fallback_varchar"
    }
    assert "unknown" in fallbacks
    assert not any(
        item.decision == "warning=all_varchar_fallback" for item in report.decisions
    )
    table = pq.read_table(storage.dataset_path(report.dataset_hash) / "data.parquet")
    assert table.schema.field("stray_numeric").type == __import__("pyarrow").string()
    assert table.column("token").to_pylist()[1] == "NAME"
    assert table.column("token").to_pylist()[0] is None
    assert "line one, quoted\n第二行 😀" in table.column("borrower_note").to_pylist()
    null_decision = next(
        item for item in report.decisions if item.subject == "null_tokens"
    )
    assert null_decision.evidence["effective"] == report.null_tokens


def test_footer_off_keeps_summary_records_and_falls_back_per_column(
    tmp_path: Path,
) -> None:
    source = lending_like_csv(tmp_path / "loans.csv")
    settings, storage, budget = _run_settings(tmp_path)
    report = ingest_dataset(source, storage, settings, budget, footer="off")
    assert report.rows == 5_002
    fallback_columns = [
        item.subject
        for item in report.decisions
        if item.decision == "type_fallback_varchar"
    ]
    assert set(fallback_columns) == {"id", "stray_numeric"}
    assert not any(
        item.decision == "warning=all_varchar_fallback" for item in report.decisions
    )
    schema = pq.read_schema(storage.dataset_path(report.dataset_hash) / "data.parquet")
    assert schema.field("amount").type != __import__("pyarrow").string()


def test_auto_removes_typed_rejected_interior_rows_and_promotes_sparse_numeric(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_second_pass(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("interior summary handling must use one CSV pass")

    monkeypatch.setattr(convert, "_sparse_rejected_records", unexpected_second_pass)
    monkeypatch.setattr(convert, "_filter_line_numbers", unexpected_second_pass)
    source = lending_like_csv(
        tmp_path / "interior.csv",
        rows=5_000,
        interior_summaries=True,
        sparse_numeric=True,
    )
    settings, storage, budget = _run_settings(tmp_path)
    report = ingest_dataset(source, storage, settings, budget, footer="auto")
    assert report.rows == 5_000
    assert report.footer_rows == 6
    assert len(report.footer_examples) == 6
    assert [item.subject for item in report.decisions].count("sparse_numeric") == 1
    assert any(
        item.subject == "sparse_numeric" and item.decision == "type_promoted_double"
        for item in report.decisions
    )
    parquet_path = storage.dataset_path(report.dataset_hash) / "data.parquet"
    schema = pq.read_schema(parquet_path)
    assert str(schema.field("sparse_numeric").type) == "double"
    assert str(schema.field("leading_code").type) == "string"
    table = pq.read_table(parquet_path, columns=["id"])
    assert all(isinstance(value, int) for value in table["id"].to_pylist())


def test_trailing_mode_keeps_interior_typed_conflicts_as_column_fallback(
    tmp_path: Path,
) -> None:
    source = lending_like_csv(
        tmp_path / "interior-kept.csv", rows=5_000, interior_summaries=True
    )
    settings, storage, budget = _run_settings(tmp_path)
    report = ingest_dataset(source, storage, settings, budget, footer="trailing")
    assert report.rows == 5_004
    assert report.footer_rows == 2
    assert any(
        item.subject == "id" and item.decision == "type_fallback_varchar"
        for item in report.decisions
    )


def test_null_token_options_and_fast_reingest_hit_and_miss(tmp_path: Path) -> None:
    source = tmp_path / "values.csv"
    source.write_text("name,value\nNAME,NA\nother,known\n", encoding="utf-8")
    settings, storage, budget = _run_settings(tmp_path)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        first = ingest_dataset(source, storage, settings, budget, source_index=metadata)
        second = ingest_dataset(
            source, storage, settings, budget, source_index=metadata
        )
        assert any(
            item.decision == "already registered (source hash match)"
            for item in second.decisions
        )
        assert first.dataset_hash == second.dataset_hash
        source.write_text("name,value\nNAME,NA\nchanged,known\n", encoding="utf-8")
        changed = ingest_dataset(
            source, storage, settings, budget, source_index=metadata
        )
        assert changed.dataset_hash != first.dataset_hash
        no_defaults = ingest_dataset(
            source,
            storage,
            settings,
            budget,
            no_default_null_tokens=True,
            null_tokens=["custom"],
        )
        values = pq.read_table(
            storage.dataset_path(no_defaults.dataset_hash) / "data.parquet"
        )
        assert values.column("value").to_pylist()[0] == "NA"


def test_malformed_rows_strict_and_lenient(tmp_path: Path) -> None:
    source = tmp_path / "bad.csv"
    source.write_text("a,b\n1,2\n3,4,5\n6,7\n", encoding="utf-8")
    settings, storage, budget = _run_settings(tmp_path)
    with pytest.raises(DataError, match="line"):
        ingest_dataset(source, storage, settings, budget)
    report = ingest_dataset(source, storage, settings, budget, lenient=True)
    assert report.rows == 2
    assert report.malformed_rows == 1
    assert report.malformed_examples[0]["line_number"] == 3
    assert any(item.subject == "malformed_rows" for item in report.decisions)


def test_interrupted_ingest_cleans_its_staging_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import glassbox.ingest.registry as registry

    source = tmp_path / "interrupt.csv"
    source.write_text("id\n1\n", encoding="utf-8")
    settings, storage, budget = _run_settings(tmp_path)

    def interrupt(*_args: object, **_kwargs: object) -> object:
        raise KeyboardInterrupt

    monkeypatch.setattr(registry, "convert_csv_to_parquet", interrupt)
    with pytest.raises(KeyboardInterrupt):
        ingest_dataset(source, storage, settings, budget)
    assert list((settings.home / "tmp").iterdir()) == []
    assert storage.list() == []


def test_date_format_detection_and_ambiguity() -> None:
    month_year = _detect_date_format(["Dec-2015", "Aug-2003", "Jan-2020"], 10)
    assert month_year["datetime_format"] == "%b-%Y"
    assert month_year["date_parse_ratio"] == 1
    ambiguous = _detect_date_format(["01/02/2020", "03/04/2021"], 10)
    assert ambiguous["date_format_ambiguous"] is True
    assert ambiguous["datetime_format"] is None
    disambiguated = _detect_date_format(["13/02/2020", "03/04/2021"], 10)
    assert disambiguated["datetime_format"] == "%d/%m/%Y"


def test_classifier_records_datetime_format_and_ambiguous_alternative() -> None:
    def dataset_profile(values: list[str]) -> DatasetProfile:
        distinct = len(set(values))
        return DatasetProfile(
            profiler_version="test",
            dataset_hash="a" * 64,
            schema_hash="b" * 64,
            rows=len(values),
            columns=1,
            file_size_bytes=1,
            estimated_memory_bytes=1,
            missingness=MissingnessSummary(
                columns_with_nulls=0, worst_columns=[], total_null_cells=0
            ),
            duplicates=DuplicateSummary(
                full_row_duplicates=0, full_row_duplicate_fraction=0
            ),
            column_profiles=[
                ColumnProfile(
                    name="issue_d",
                    dtype="VARCHAR",
                    null_count=0,
                    null_pct=0,
                    distinct_count=distinct,
                    distinct_is_exact=True,
                    unique_ratio=distinct / len(values),
                    avg_length=7,
                    sample_values=values,
                )
            ],
            seconds=0,
            analysis_status={},
        )

    parsed = classify_columns(
        dataset_profile(["Dec-2015", "Aug-2003", "Jan-2020"]),
        ClassifierConfig(),
    )[0]
    assert parsed.role == ColumnRole.DATETIME
    assert parsed.evidence["datetime_format"] == "%b-%Y"
    ambiguous = classify_columns(
        dataset_profile(["01/02/2020", "01/02/2020", "03/04/2021"]),
        ClassifierConfig(),
    )[0]
    assert ambiguous.role == ColumnRole.CATEGORICAL
    assert ambiguous.needs_review is True
    assert "DATETIME" in ambiguous.alternatives
    assert ambiguous.evidence["date_format_ambiguous"] is True


def test_classifier_ignores_incompatible_legacy_sampling_cache(tmp_path: Path) -> None:
    class LegacyStorage:
        def __init__(self) -> None:
            self.requested: list[str] = []

        def get_profile_cache(
            self, _dataset: str, profiler_hash: str, _config_hash: str
        ) -> str | None:
            self.requested.append(profiler_hash)
            if profiler_hash == hashlib.sha256(b"classifier-sampling-v1").hexdigest():
                return json.dumps(
                    {
                        "sampled_rows": 3,
                        "sampled_shares": {"issue_d": 1 / 3},
                        "string_evidence": {
                            "issue_d": {
                                "date_parse_sample_size": 3,
                                "date_parse_ratio": 1.0,
                                "datetime_format": "%b-%Y",
                                "whitespace_share": 0.0,
                            }
                        },
                    }
                )
            return None

        def put_profile_cache(self, *_args: object) -> None:
            pass

    class SampleEngine:
        def sample(self, *_args: object, **_kwargs: object) -> pa.Table:
            return pa.table({"issue_d": ["Dec-2015", "Aug-2003", "Jan-2020"]})

    profile = DatasetProfile(
        profiler_version="test",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        rows=20_001,
        columns=1,
        file_size_bytes=1,
        estimated_memory_bytes=1,
        missingness=MissingnessSummary(
            columns_with_nulls=0, worst_columns=[], total_null_cells=0
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=0, full_row_duplicate_fraction=0
        ),
        column_profiles=[
            ColumnProfile(
                name="issue_d",
                dtype="VARCHAR",
                null_count=0,
                null_pct=0,
                distinct_count=3,
                distinct_is_exact=True,
                unique_ratio=3 / 20_001,
                sample_values=["Dec-2015", "Aug-2003", "Jan-2020"],
            )
        ],
        seconds=0,
        analysis_status={},
    )
    storage = LegacyStorage()
    result = classify_columns(
        profile,
        ClassifierConfig(),
        engine=SampleEngine(),  # type: ignore[arg-type]
        dataset_ref=DatasetRef(path=tmp_path / "unused.parquet"),
        storage=storage,  # type: ignore[arg-type]
    )[0]
    assert result.role == ColumnRole.DATETIME
    assert result.evidence["datetime_format"] == "%b-%Y"
    assert (
        hashlib.sha256(b"classifier-sampling-v1").hexdigest() not in storage.requested
    )
    assert hashlib.sha256(b"classifier-sampling-v2").hexdigest() in storage.requested


def test_portable_loader_uses_the_selected_date_format() -> None:
    import pyarrow as pa

    table = pa.table({"issue_d": ["Dec-2015", "bad"], "target": [0, 1]})
    spec = {
        "numeric_columns": [],
        "boolean_columns": [],
        "categorical_low_columns": [],
        "categorical_high_columns": [],
        "gbdt_categorical_columns": [],
        "datetime_columns": ["issue_d"],
        "datetime_formats": {"issue_d": "%b-%Y"},
        "model_family": "linear",
    }
    X, _y, _index = frame_from_arrow(table, spec, {"target": "target"})
    assert str(X["issue_d"].iloc[0]) == "2015-12-01 00:00:00"
    assert X.attrs["date_parse_failures"]["issue_d"]["count"] == 1
    assert X.attrs["date_parse_failures"]["issue_d"]["share"] == 0.5


@pytest.mark.parametrize("encoding", ["cp1252", "cp437"])
def test_safe_cli_output_handles_legacy_encodings(
    monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding=encoding, errors="strict")
    monkeypatch.setattr(sys, "stdout", stream)
    configure_streams()
    safe_echo("emoji 😀 CJK 漢字\nnext\x1b[31mred\x1b[0m " + "x" * 10_000)
    stream.flush()
    output = buffer.getvalue().decode(encoding, errors="replace")
    assert "\\n" in output
    assert "\\x1b[31m" in output
    assert "\\x1b[31m" in safe_text("\x1b[31mred\x1b[0m")
    assert "x" * 100 in output
    assert "\x1b" not in output


def test_ingest_report_metadata_is_json_safe(tmp_path: Path) -> None:
    source = lending_like_csv(tmp_path / "loans.csv", rows=10)
    settings, storage, budget = _run_settings(tmp_path)
    report = ingest_dataset(source, storage, settings, budget)
    metadata = json.loads(
        (storage.dataset_path(report.dataset_hash) / "metadata.json").read_text()
    )
    assert metadata["footer_rows"] == 2
    assert metadata["ingest_report"]["null_tokens"] == report.null_tokens
