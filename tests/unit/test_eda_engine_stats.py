from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import InvalidColumnError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef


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
