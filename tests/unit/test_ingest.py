from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, DiskFullError
from glassbox.core.settings import Settings
from glassbox.ingest.formats import detect_format
from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash
from glassbox.ingest.preflight import check_disk_space
from glassbox.ingest.registry import ingest_dataset
from glassbox.storage.local import LocalDatasetStorage


@pytest.fixture
def small_parquet(tmp_path: Path) -> Path:
    path = tmp_path / "small.parquet"
    table = pa.table({"number": [1, 2, None], "label": ["a", "b", "c"]})
    pq.write_table(table, path)
    return path


def _settings(tmp_path: Path) -> Settings:
    return Settings(home=tmp_path / "home", _env_file=None)


def _budget() -> ResourceBudget:
    return ResourceBudget(memory_gb=2, threads=1, time_minutes=2)


def test_magic_detection_ignores_extension(tmp_path: Path, small_parquet: Path) -> None:
    csv_path = tmp_path / "renamed.parquet"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    parquet_path = tmp_path / "renamed.csv"
    shutil.copyfile(small_parquet, parquet_path)
    assert detect_format(csv_path) == "csv"
    assert detect_format(parquet_path) == "parquet"


@pytest.mark.parametrize("content", [b"", b"\x00\x01junk", b"a,b\n\xff,1\n"])
def test_format_detection_rejects_invalid_input(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "input.csv"
    path.write_bytes(content)
    with pytest.raises(DataError):
        detect_format(path)


def test_format_detection_rejects_directory_and_escaping_symlink(
    tmp_path: Path, small_parquet: Path
) -> None:
    with pytest.raises(DataError, match="directory"):
        detect_format(tmp_path)
    link_dir = tmp_path / "nested"
    link_dir.mkdir()
    link = link_dir / "input.parquet"
    try:
        link.symlink_to(small_parquet)
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    with pytest.raises(DataError, match="escapes"):
        detect_format(link)


def test_format_detection_enforces_max_input_size(
    small_parquet: Path,
) -> None:
    with pytest.raises(DataError, match="max_input_gb"):
        detect_format(small_parquet, max_input_gb=1e-12)


def test_format_detection_reports_missing_file(tmp_path: Path) -> None:
    from glassbox.core.errors import MissingFileError

    with pytest.raises(MissingFileError):
        detect_format(tmp_path / "missing.csv")


def test_parquet_registers_and_writes_metadata(
    tmp_path: Path, small_parquet: Path
) -> None:
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)
    report = ingest_dataset(small_parquet, storage, settings, _budget())
    dataset_dir = storage.dataset_path(report.dataset_hash)
    assert report.rows == 3
    assert report.columns == 2
    assert (dataset_dir / "data.parquet").is_file()
    assert (
        json.loads((dataset_dir / "metadata.json").read_text())["source_sha256"]
        == report.source_sha256
    )
    assert storage.list() == [report.dataset_hash]


def test_storage_rejects_non_hash_path_components(tmp_path: Path) -> None:
    storage = LocalDatasetStorage(tmp_path)
    with pytest.raises(DataError, match="hash"):
        storage.dataset_path("../outside")


def test_csv_round_trip_and_repeat_identity(tmp_path: Path) -> None:
    source = tmp_path / "hostile space .. ☃ ; DROP TABLE.csv"
    source.write_text("id,name\n1,Ada\n2,Lin\n", encoding="utf-8")
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)
    first = ingest_dataset(source, storage, settings, _budget())
    second = ingest_dataset(source, storage, settings, _budget())
    assert (storage.dataset_path(first.dataset_hash) / "data.parquet").is_file()
    assert (first.source_sha256, first.schema_hash, first.dataset_hash) == (
        second.source_sha256,
        second.schema_hash,
        second.dataset_hash,
    )
    assert any(d.decision == "already registered" for d in second.decisions)
    assert "DROP TABLE" in second.source_filename
    assert not (settings.home / source.name).exists()
    table = pq.read_table(storage.dataset_path(first.dataset_hash) / "data.parquet")
    assert table.to_pylist() == [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Lin"}]


def test_quoted_semicolon_csv_is_stream_normalized_and_ledgered(
    tmp_path: Path,
) -> None:
    content = 'id;"feature;description";label\n1;"red;green";"A, B"\n2;blue;C\n'
    source = tmp_path / "semicolon.csv"
    source.write_text(content, encoding="utf-8")
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)

    report = ingest_dataset(source, storage, settings, _budget())

    assert report.rows == 2
    assert report.columns == 3
    assert report.source_sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    assert source.read_text(encoding="utf-8") == content
    delimiter = next(
        decision for decision in report.decisions if decision.subject == "csv_delimiter"
    )
    assert delimiter.decision == "semicolon"
    assert delimiter.evidence["normalized_to_comma"] is True
    table = pq.read_table(storage.dataset_path(report.dataset_hash) / "data.parquet")
    assert table.to_pylist() == [
        {"id": 1, "feature;description": "red;green", "label": "A, B"},
        {"id": 2, "feature;description": "blue", "label": "C"},
    ]


@pytest.mark.skipif(os.name == "nt", reason="Windows forbids quotes in filenames")
def test_quote_in_source_filename_is_data_only(tmp_path: Path) -> None:
    source = tmp_path / 'hostile " filename.csv'
    source.write_text("x\n1\n", encoding="utf-8")
    settings = _settings(tmp_path)
    report = ingest_dataset(
        source, LocalDatasetStorage(settings.home), settings, _budget()
    )
    assert "&quot;" in report.source_filename
    assert report.rows == 1


def test_late_type_conflict_falls_back_and_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "mixed.csv"
    with source.open("w", encoding="utf-8", newline="") as stream:
        stream.write("value\n")
        stream.writelines("12\n" for _ in range(1_000_001))
        stream.write("later-text\n")
    settings = _settings(tmp_path)
    report = ingest_dataset(
        source, LocalDatasetStorage(settings.home), settings, _budget()
    )
    assert report.rows == 1_000_002
    assert (
        pq.read_schema(
            settings.home / "datasets" / report.dataset_hash / "data.parquet"
        )[0].type
        == pa.string()
    )
    fallback = [d for d in report.decisions if d.decision == "type_fallback_varchar"]
    assert len(fallback) == 1
    assert fallback[0].subject == "value"
    assert not any(
        d.decision == "warning=all_varchar_fallback" for d in report.decisions
    )


def test_malformed_csv_is_typed_and_lenient_mode_succeeds(tmp_path: Path) -> None:
    source = tmp_path / "malformed.csv"
    source.write_text("a,b\n1,2\n3,4,5\n6,7\n", encoding="utf-8")
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)
    with pytest.raises(DataError, match="CSV"):
        ingest_dataset(source, storage, settings, _budget())
    report = ingest_dataset(source, storage, settings, _budget(), lenient=True)
    assert report.rows == 2


def test_dataset_hash_ignores_row_groups_but_not_logical_changes(
    tmp_path: Path,
) -> None:
    table = pa.table({"value": list(range(10)), "name": ["x"] * 10})
    first = tmp_path / "first.parquet"
    second = tmp_path / "second.parquet"
    changed = tmp_path / "changed.parquet"
    renamed = tmp_path / "renamed.parquet"
    pq.write_table(table, first, row_group_size=2)
    pq.write_table(table, second, row_group_size=7)
    pq.write_table(pa.table({"value": [*range(9), 99], "name": ["x"] * 10}), changed)
    pq.write_table(pa.table({"other": list(range(10)), "name": ["x"] * 10}), renamed)
    base_schema = schema_hash(parquet_schema(first))
    assert dataset_hash(first) == dataset_hash(second)
    assert dataset_hash(first) != dataset_hash(changed)
    assert schema_hash(parquet_schema(changed)) == base_schema
    assert dataset_hash(first) != dataset_hash(renamed)
    assert schema_hash(parquet_schema(renamed)) != base_schema


def test_generator_parquet_and_csv_hashes_explain_dtype_differences(
    tmp_path: Path,
) -> None:
    import pyarrow.csv as pacsv
    from benchmarks.generate import generate

    parquet_path = tmp_path / "generated.parquet"
    generate(rows=5_000, cols=50, out=parquet_path, chunk_rows=1_000)
    table = pq.read_table(parquet_path)
    csv_path = tmp_path / "generated.csv"
    pacsv.write_csv(table, csv_path)
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)
    csv_report = ingest_dataset(csv_path, storage, settings, _budget())
    parquet_report = ingest_dataset(parquet_path, storage, settings, _budget())
    assert csv_report.rows == parquet_report.rows == table.num_rows
    # CSV inference widens generator float32 columns to float64.
    assert csv_report.dataset_hash != parquet_report.dataset_hash
    assert csv_report.schema_hash != parquet_report.schema_hash


def test_staging_is_cleaned_after_storage_failure(
    tmp_path: Path, small_parquet: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)

    def fail(*args: object, **kwargs: object) -> Path:
        raise OSError("injected failure")

    monkeypatch.setattr(storage, "put_dataset", fail)
    with pytest.raises(DataError, match="injected failure"):
        ingest_dataset(small_parquet, storage, settings, _budget())
    assert list((settings.home / "tmp").iterdir()) == []


def test_interrupted_conversion_cleans_staging_without_dataset_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import glassbox.ingest.registry as registry

    source = tmp_path / "interrupted.csv"
    source.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
    settings = _settings(tmp_path)
    storage = LocalDatasetStorage(settings.home)

    def interrupt_conversion(*args: object, **kwargs: object) -> object:
        output_path = args[1]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"partial parquet")
        raise KeyboardInterrupt

    monkeypatch.setattr(registry, "convert_csv_to_parquet", interrupt_conversion)
    with pytest.raises(KeyboardInterrupt):
        ingest_dataset(source, storage, settings, _budget())

    assert list((settings.home / "tmp").iterdir()) == []
    assert storage.list() == []


def test_preflight_reports_required_and_available_bytes(tmp_path: Path) -> None:
    with pytest.raises(DiskFullError, match="required .* available"):
        check_disk_space(1, tmp_path, factor=10**20)


def test_cli_ingest_prints_dataset_summary(tmp_path: Path, small_parquet: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["ingest", str(small_parquet)],
        env={"GLASSBOX_HOME": str(tmp_path / "home"), "GLASSBOX_THREADS": "1"},
    )
    assert result.exit_code == 0, result.output
    assert '"dataset_id"' in result.output
    assert '"rows": 3' in result.output
