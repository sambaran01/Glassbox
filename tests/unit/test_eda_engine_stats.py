import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import InvalidColumnError
from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.analyzers.categorical import CategoricalAnalyzer
from glassbox.eda.models import AnalysisMode
from glassbox.eda.planner import AnalyzerPlan
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling.models import (
    ColumnClassification,
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
)


@pytest.fixture
def stats_engine(tmp_path: Path) -> tuple[DuckDBEngine, DatasetRef]:
    path = tmp_path / "stats.parquet"
    pq.write_table(
        pa.table(
            {
                '列 " α\nname': [0.0, 1.0, 2.0, 100.0, None, None],
                "category\nname": ["a", "a", "b", "c", None, "a"],
                "empty": pa.array([None] * 6, type=pa.float64()),
            }
        ),
        path,
    )
    engine = DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    )
    try:
        yield engine, DatasetRef(path=path)
    finally:
        engine.close()


def test_histogram_outliers_and_mad(
    stats_engine: tuple[DuckDBEngine, DatasetRef],
) -> None:
    engine, ds = stats_engine
    histogram = engine.histogram(ds, '列 " α\nname', 4, 0, 4)
    assert (
        histogram.column("count").to_pylist()
        == np.histogram(np.array([0.0, 1.0, 2.0]), bins=4, range=(0, 4))[0].tolist()
    )
    assert histogram.column("underflow")[0].as_py() == 0
    assert histogram.column("overflow")[0].as_py() == 1
    outliers = engine.outlier_counts(ds, '列 " α\nname', [(0, 2), (0, 10)])
    assert outliers.column("above").to_pylist() == [1, 1]
    assert engine.mad(ds, '列 " α\nname', 1.5) == 1.0
    assert engine.mad(ds, "empty", 0.0) is None


def test_category_stats_exact_entropy_and_nulls(
    stats_engine: tuple[DuckDBEngine, DatasetRef],
) -> None:
    engine, ds = stats_engine
    result = engine.category_stats(ds, "category\nname", 2, 2).to_pylist()[0]
    assert result["distinct_levels"] == 3
    assert result["top_k_rows"] == 4
    assert result["rare_levels"] == 2
    assert result["rare_rows"] == 2
    assert result["top_values"][0] == {"value": "a", "count": 3}
    expected = -0.6 * np.log(0.6) - 0.4 * np.log(0.2)
    assert result["entropy"] == pytest.approx(expected)
    empty = engine.category_stats(ds, "empty", 10, 5).to_pylist()[0]
    assert empty["distinct_levels"] == 0


def test_category_sample_and_missing_column(
    stats_engine: tuple[DuckDBEngine, DatasetRef],
) -> None:
    engine, ds = stats_engine
    result = engine.category_stats_sample(ds, "category\nname", 2, 2, 1.0, 42)
    assert result.to_pylist()[0]["distinct_levels"] == 3
    with pytest.raises(InvalidColumnError):
        engine.histogram(ds, "not-present", 10, 0, 1)


def test_sampled_entropy_uses_miller_madow_and_is_marked_approximate(
    stats_engine: tuple[DuckDBEngine, DatasetRef],
) -> None:
    engine, ds = stats_engine
    raw = engine.category_stats_sample(ds, "category\nname", 20, 2, 1.0, 42)
    stats = raw.to_pylist()[0]
    profile = DatasetProfile(
        profiler_version="test",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        rows=6,
        columns=1,
        file_size_bytes=1,
        estimated_memory_bytes=1,
        missingness=MissingnessSummary(
            columns_with_nulls=1,
            worst_columns=["category\nname"],
            total_null_cells=1,
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=0, full_row_duplicate_fraction=0
        ),
        column_profiles=[
            ColumnProfile(
                name="category\nname",
                dtype="VARCHAR",
                null_count=1,
                null_pct=1 / 6,
                distinct_count=3,
                distinct_is_exact=True,
            )
        ],
        seconds=0,
        analysis_status={},
    )
    analyzer = CategoricalAnalyzer()
    context = AnalysisContext(
        engine=engine,
        dataset_ref=ds,
        dataset_hash=profile.dataset_hash,
        profile=profile,
        classification=[
            ColumnClassification(
                name="category\nname",
                role=ColumnRole.CATEGORICAL,
                confidence=1,
                reasons=["test"],
                evidence={},
            )
        ],
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        config={},
        deadline=time.monotonic() + 60,
        ledger=Ledger(InMemoryLedgerStore(), "entropy"),
    )
    plan = AnalyzerPlan(
        analyzer="categorical",
        mode=AnalysisMode.SAMPLED,
        estimate=Estimate("SAMPLED", 0.1, 100, 1),
        columns=("category\nname",),
        skipped={},
        reason="test",
        implementation=analyzer,
    )
    result = analyzer.run(context, plan)
    column = result.columns["category\nname"]
    expected = float(stats["entropy"]) + (int(stats["distinct_levels"]) - 1) / (
        2 * int(stats["non_null_rows"])
    )
    assert column["entropy_nats"] == pytest.approx(expected)
    assert column["entropy_is_approximate"] is True
