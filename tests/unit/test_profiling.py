"""Tests for exact/batched dataset profiling and ordered classification."""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import InvalidColumnError, InvalidConfigError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling import (
    AnalysisStatus,
    ClassifierConfig,
    ColumnRole,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.classifier import _arrow_sample_share
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.profiling.profiler import _canonical_skewness, _profile_from_row
from glassbox.storage.local import LocalDatasetStorage


@pytest.fixture
def budget() -> ResourceBudget:
    return ResourceBudget(memory_gb=2, threads=2, time_minutes=10)


def _profile(
    engine: DuckDBEngine,
    ref: DatasetRef,
    budget: ResourceBudget,
    *,
    storage: LocalDatasetStorage | None = None,
    dataset_hash: str | None = None,
    profiler_version: str = "1",
    run_id: str = "profile",
):
    return profile_dataset(
        engine,
        ref,
        Ledger(InMemoryLedgerStore(), run_id),
        ProfilerConfig(profiler_version=profiler_version),
        budget,
        storage=storage,
        dataset_hash=dataset_hash,
    )


def test_profile_stats_batching_and_hostile_unicode_names(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    hostile = 'a"; DROP TABLE x; --'
    path = tmp_path / "profile.parquet"
    pq.write_table(
        pa.table(
            {
                hostile: [0.0, -2.0, None, 4.0],
                "列 名": ["alpha", "beta", None, "beta"],
                "all_null": pa.array([None] * 4, type=pa.string()),
            }
        ),
        path,
    )
    ref = DatasetRef(path=path)
    with DuckDBEngine(budget, tmp_path) as engine:
        result = _profile(engine, ref, budget)
        profiles = {item.name: item for item in result.column_profiles}
        assert result.rows == 4 and result.columns == 3
        assert {
            "schema",
            "sample",
            "aggregate_batch_numeric_1",
            "distinct_counts",
            "quantiles",
            "top_values",
            "duplicates",
            "ledger_writing",
            "cache_read",
        } <= set(result.timings)
        assert profiles[hostile].null_count == 1
        assert profiles[hostile].min == -2.0
        assert profiles[hostile].zeros_pct == pytest.approx(1 / 3)
        assert profiles["列 名"].top_values[0].value == "beta"
        assert profiles["all_null"].distinct_count == 0
        assert profiles["all_null"].sample_values == []
        classifications = classify_columns(result, ClassifierConfig())
        result = write_classification_ledger(
            Ledger(InMemoryLedgerStore(), "classify"),
            result,
            classifications,
            engine,
            ref,
        )
        assert result.duplicates.duplicates_excluding_identifiers is not None


@pytest.mark.parametrize(
    "table,expected",
    [
        (pa.table({"v": pa.array([], type=pa.int64())}), AnalysisStatus.WARNING),
        (pa.table({"v": [3]}), AnalysisStatus.SUCCESS),
    ],
)
def test_profile_zero_and_one_row_datasets(
    tmp_path: Path,
    budget: ResourceBudget,
    table: pa.Table,
    expected: AnalysisStatus,
) -> None:
    path = tmp_path / f"edge-{table.num_rows}.parquet"
    pq.write_table(table, path)
    with DuckDBEngine(budget, tmp_path) as engine:
        profile = _profile(engine, DatasetRef(path=path), budget)
    assert profile.analysis_status["profile"] == expected
    assert profile.rows == table.num_rows


def test_exact_unique_column_proves_full_rows_have_no_duplicates(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    path = tmp_path / "unique-complete.parquet"
    pq.write_table(pa.table({"id": [1, 2, 3], "value": [7, 7, 7]}), path)
    ref = DatasetRef(path=path)
    with DuckDBEngine(budget, tmp_path) as engine:

        class NoDuplicateScanEngine:
            def __getattr__(self, name: str) -> object:
                return getattr(engine, name)

            def duplicate_row_count(
                self, dataset: DatasetRef, columns: list[str] | None = None
            ) -> object:
                raise AssertionError(
                    "unique complete column should prove zero duplicates"
                )

        profile = _profile(NoDuplicateScanEngine(), ref, budget)  # type: ignore[arg-type]
    assert profile.duplicates.full_row_duplicates == 0


def test_failure_isolation_marks_only_the_column_that_failed(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    path = tmp_path / "failure.parquet"
    pq.write_table(pa.table({"good": [1, 2, 3], "bad": [4, 5, 6]}), path)
    ref = DatasetRef(path=path)
    with DuckDBEngine(budget, tmp_path) as engine:

        class FailingEngine:
            def __getattr__(self, name: str) -> object:
                return getattr(engine, name)

            def aggregate(self, dataset: DatasetRef, specs: list[object]) -> pa.Table:
                if any(getattr(spec, "column", None) == "bad" for spec in specs):
                    raise InvalidColumnError("injected bad-column failure")
                return engine.aggregate(dataset, specs)  # type: ignore[arg-type]

        profile = _profile(FailingEngine(), ref, budget)  # type: ignore[arg-type]
    columns = {item.name: item for item in profile.column_profiles}
    assert columns["good"].status == AnalysisStatus.SUCCESS
    assert columns["bad"].status == AnalysisStatus.FAILED
    assert "injected" in (columns["bad"].failure_reason or "")
    assert profile.analysis_status["aggregates"] == AnalysisStatus.WARNING


def test_cache_hit_skips_aggregate_and_profiler_version_invalidates(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    path = tmp_path / "cache.parquet"
    pq.write_table(pa.table({"x": [1, 2, 3], "category": ["a", "b", "a"]}), path)
    ref = DatasetRef(path=path)
    storage = LocalDatasetStorage(tmp_path / "home")
    calls = 0
    with DuckDBEngine(budget, tmp_path) as engine:

        class CountingEngine:
            def __getattr__(self, name: str) -> object:
                return getattr(engine, name)

            def aggregate(self, dataset: DatasetRef, specs: list[object]) -> pa.Table:
                nonlocal calls
                calls += 1
                return engine.aggregate(dataset, specs)  # type: ignore[arg-type]

        wrapper = CountingEngine()
        first = _profile(wrapper, ref, budget, storage=storage, dataset_hash="a" * 64)
        calls_after_miss = calls
        second = _profile(
            wrapper,
            ref,
            budget,
            storage=storage,
            dataset_hash="a" * 64,
            run_id="second",
        )
        assert calls == calls_after_miss
        assert second.analysis_status["aggregates"] == AnalysisStatus.SKIPPED
        classify_columns(second, ClassifierConfig(), engine=wrapper, dataset_ref=ref)  # type: ignore[arg-type]
        classify_columns(
            second,
            ClassifierConfig(near_constant_share=0.994),
            engine=wrapper,
            dataset_ref=ref,
        )  # type: ignore[arg-type]
        assert calls == calls_after_miss
        _profile(
            wrapper,
            ref,
            budget,
            storage=storage,
            dataset_hash="a" * 64,
            profiler_version="2",
            run_id="version-2",
        )
        assert calls > calls_after_miss
        assert first.rows == second.rows


def test_classifier_overrides_and_typed_errors(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    path = tmp_path / "override.parquet"
    pq.write_table(pa.table({"value": [1, 2, 3]}), path)
    ref = DatasetRef(path=path)
    with DuckDBEngine(budget, tmp_path) as engine:
        profile = _profile(engine, ref, budget)
        with pytest.raises(InvalidColumnError):
            classify_columns(profile, ClassifierConfig(), target="missing")
        with pytest.raises(InvalidColumnError):
            classify_columns(profile, ClassifierConfig(), overrides={"missing": "TEXT"})
        with pytest.raises(InvalidConfigError, match="Invalid override role"):
            classify_columns(profile, ClassifierConfig(), overrides={"value": "bad"})
        output = classify_columns(
            profile, ClassifierConfig(), overrides={"value": "CATEGORICAL"}
        )
    assert output[0].role == ColumnRole.CATEGORICAL
    assert output[0].overridden


@pytest.mark.slow
def test_generator_ground_truth_mapping_20k(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    parquet = generate(20_000, tmp_path / "synth20k.parquet", chunk_rows=10_000)
    sidecar = Path(f"{parquet}.meta.json")
    import json

    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    ref = DatasetRef(path=parquet)
    with DuckDBEngine(budget, tmp_path) as engine:
        profile = _profile(engine, ref, budget)
        classifications = classify_columns(
            profile,
            ClassifierConfig(),
            target=metadata["target"],
            engine=engine,
            dataset_ref=ref,
        )
        ledger = Ledger(InMemoryLedgerStore(), "classification")
        classified_profile = write_classification_ledger(
            ledger, profile, classifications, engine, ref
        )
    # Metadata marks leakage purpose, but this classifier assigns underlying
    # types: leaky -> BOOLEAN, temporal_leaky -> DATETIME, target -> TARGET.
    meta_to_role = {
        "identifier": ColumnRole.IDENTIFIER,
        "numerical": ColumnRole.NUMERICAL,
        "categorical": ColumnRole.CATEGORICAL,
        "high_cardinality": ColumnRole.HIGH_CARDINALITY,
        "boolean": ColumnRole.BOOLEAN,
        "datetime": ColumnRole.DATETIME,
        "constant": ColumnRole.CONSTANT,
        "near_constant": ColumnRole.NEAR_CONSTANT,
        "leaky": ColumnRole.BOOLEAN,
        "temporal_leaky": ColumnRole.DATETIME,
        "target": ColumnRole.TARGET,
    }
    assert len(classifications) == metadata["cols"]
    assert len(
        ledger.query(stage="column_classification", include_superseded=True)
    ) == len(classifications)
    observed = {item.name: item for item in classifications}
    disagreements = [
        (name, info["role"], observed[name].role.value)
        for name, info in metadata["columns"].items()
        if meta_to_role[info["role"]] != observed[name].role
    ]
    assert disagreements == []
    numeric_categorical_disagreements = [
        name
        for name, info in metadata["columns"].items()
        if info["role"] in {"numerical", "categorical"}
        and observed[name].role.value
        != ("NUMERICAL" if info["role"] == "numerical" else "CATEGORICAL")
    ]
    assert numeric_categorical_disagreements == []
    assert [item.name for item in classifications if item.needs_review] == [
        "visit_count",
        "purchase_count",
        "support_tickets",
        "zero_inflated_count",
    ]
    assert classified_profile.duplicates.duplicates_excluding_identifiers is not None


def test_profile_300_columns_and_single_column(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    many = {f"col_{index}": [1, 2, 3] for index in range(300)}
    many_path = tmp_path / "many.parquet"
    pq.write_table(pa.table(many), many_path)
    single_path = tmp_path / "single.parquet"
    pq.write_table(pa.table({"single": [None, None]}), single_path)
    with DuckDBEngine(budget, tmp_path) as engine:
        many_profile = _profile(engine, DatasetRef(path=many_path), budget)
        single_profile = _profile(engine, DatasetRef(path=single_path), budget)
    assert many_profile.columns == 300
    assert single_profile.columns == 1
    assert single_profile.column_profiles[0].null_count == 2


def test_approximate_distinct_count_is_clamped_to_non_null_rows() -> None:
    profile = _profile_from_row(
        "x",
        "DOUBLE",
        {"nulls": 0, "distinct": 12, "count": 10, "min": 0.0, "max": 9.0},
        {
            "nulls": "nulls",
            "distinct": "distinct",
            "count": "count",
            "min": "min",
            "max": "max",
        },
        10,
        [],
    )
    assert profile.distinct_count == 10
    assert profile.distinct_is_exact is False
    assert profile.unique_ratio == 1.0


def test_skewness_normalization_absorbs_measured_platform_roundoff() -> None:
    linux_normal_01 = 0.0003564174791336892
    windows_normal_01 = 0.0003564174791336778
    linux_normal_02 = 0.013913089448317532
    windows_normal_02 = 0.013913089448317522

    assert _canonical_skewness(linux_normal_01) == _canonical_skewness(
        windows_normal_01
    )
    assert _canonical_skewness(linux_normal_02) == _canonical_skewness(
        windows_normal_02
    )
    assert _canonical_skewness(0.0139130894483) != _canonical_skewness(0.01391308945)
    assert _canonical_skewness(float("nan")) is None


def test_arrow_sample_mode_share_matches_exact_python_frequency() -> None:
    values = pa.chunked_array([["a", "b", None], ["a", "a", "c", None]])
    assert _arrow_sample_share(values) == pytest.approx(3 / 5)


def test_identifier_requires_exact_near_uniqueness(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    import numpy as np

    rng = np.random.default_rng(42)
    path = tmp_path / "identifiers.parquet"
    pq.write_table(
        pa.table(
            {
                "merchant_id": rng.integers(0, 50_000, 20_000, dtype=np.int32),
                "unique_id": range(20_000),
            }
        ),
        path,
    )
    with DuckDBEngine(budget, tmp_path) as engine:
        profile = _profile(engine, DatasetRef(path=path), budget)
        result = classify_columns(profile, ClassifierConfig())
    roles = {item.name: item.role for item in result}
    assert roles["merchant_id"] != ColumnRole.IDENTIFIER
    assert roles["unique_id"] == ColumnRole.IDENTIFIER


@pytest.mark.slow
def test_profile_and_classifications_match_golden_20k_seed42(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    root = Path(__file__).resolve().parents[2]
    source = generate(20_000, tmp_path / "source.parquet", seed=42, chunk_rows=1_000)
    from glassbox.core.settings import Settings
    from glassbox.ingest.registry import ingest_dataset

    settings = Settings(home=tmp_path / "home", _env_file=None)
    storage = LocalDatasetStorage(settings.home)
    report = ingest_dataset(source, storage, settings, budget)
    ref = DatasetRef(path=storage.dataset_path(report.dataset_hash) / "data.parquet")
    deterministic_budget = ResourceBudget(
        memory_gb=budget.memory_gb, threads=1, time_minutes=budget.time_minutes
    )
    with DuckDBEngine(deterministic_budget, tmp_path, settings=settings) as engine:
        profile = profile_dataset(
            engine,
            ref,
            Ledger(InMemoryLedgerStore(), "golden"),
            ProfilerConfig(),
            deterministic_budget,
            storage=storage,
            dataset_hash=report.dataset_hash,
            schema_hash=report.schema_hash,
            force=True,
        )
        classifications = classify_columns(
            profile, ClassifierConfig(), target="churn", engine=engine, dataset_ref=ref
        )
    actual_profile = profile.model_dump(mode="json")
    for key in ("created_at", "seconds", "timings"):
        actual_profile.pop(key, None)
    expected_profile = json.loads(
        (root / "tests/fixtures/profile_20k_seed42.json").read_text(encoding="utf-8")
    )
    expected_classes = json.loads(
        (root / "tests/fixtures/classifications_20k_seed42.json").read_text(
            encoding="utf-8"
        )
    )
    assert actual_profile == expected_profile
    assert [
        item.model_dump(mode="json") for item in classifications
    ] == expected_classes


def test_large_profile_cache_hit_uses_no_engine_queries(
    tmp_path: Path, budget: ResourceBudget
) -> None:
    from benchmarks.worker import _CountingEngine

    path = generate(21_000, tmp_path / "cache-large.parquet", chunk_rows=1_000)
    ref = DatasetRef(path=path)
    storage = LocalDatasetStorage(tmp_path / "cache-home")
    with DuckDBEngine(budget, tmp_path) as raw_engine:
        engine = _CountingEngine(raw_engine)
        first = profile_dataset(
            engine,
            ref,
            Ledger(InMemoryLedgerStore(), "cache-first"),
            ProfilerConfig(),
            budget,
            storage=storage,
            dataset_hash="c" * 64,
        )
        first_classes = classify_columns(
            first,
            ClassifierConfig(),
            target="churn",
            engine=engine,
            dataset_ref=ref,
            storage=storage,
        )
        write_classification_ledger(
            Ledger(InMemoryLedgerStore(), "ledger-first"),
            first,
            first_classes,
            engine,
            ref,
            storage=storage,
        )
        engine.query_count = 0
        cached = profile_dataset(
            engine,
            ref,
            Ledger(InMemoryLedgerStore(), "cache-second"),
            ProfilerConfig(),
            budget,
            storage=storage,
            dataset_hash="c" * 64,
        )
        cached_classes = classify_columns(
            cached,
            ClassifierConfig(),
            target="churn",
            engine=engine,
            dataset_ref=ref,
            storage=storage,
        )
        write_classification_ledger(
            Ledger(InMemoryLedgerStore(), "ledger-second"),
            cached,
            cached_classes,
            engine,
            ref,
            storage=storage,
        )
    assert engine.query_count == 0
    assert [item.model_dump(mode="json") for item in first_classes] == [
        item.model_dump(mode="json") for item in cached_classes
    ]
