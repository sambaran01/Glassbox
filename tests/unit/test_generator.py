import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate

from glassbox.core.budget import ResourceBudget
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef


def test_generation_is_deterministic(tmp_path: Path) -> None:
    output = tmp_path / "repeat.parquet"
    generate(rows=5_000, cols=48, out=output, seed=9, chunk_rows=1_000)
    first = pq.read_table(output)
    generate(rows=5_000, cols=48, out=output, seed=9, chunk_rows=1_000)
    second = pq.read_table(output)
    assert first.equals(second)


def test_smaller_dataset_is_prefix_of_larger_dataset(tmp_path: Path) -> None:
    smaller = tmp_path / "small.parquet"
    larger = tmp_path / "large.parquet"
    generate(rows=2_000, cols=47, out=smaller, seed=17, chunk_rows=1_000)
    generate(rows=5_000, cols=47, out=larger, seed=17, chunk_rows=1_000)
    small_table = pq.read_table(smaller)
    large_prefix = pq.read_table(larger).slice(0, 2_000)
    assert small_table.equals(large_prefix)


def test_metadata_matches_parquet_schema_and_requested_cols(tmp_path: Path) -> None:
    output = tmp_path / "nested" / "sample.parquet"
    generate(rows=2_500, cols=47, out=output, chunk_rows=1_000)
    table = pq.read_table(output)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    assert metadata["rows"] == table.num_rows == 2_500
    assert metadata["cols"] == table.num_columns == 47
    assert metadata["requested_cols"] == 47
    assert list(metadata["columns"]) == table.column_names
    parquet = pq.ParquetFile(output)
    assert parquet.metadata.num_row_groups == 3


def test_identifiers_constant_and_near_constant_values(tmp_path: Path) -> None:
    output = tmp_path / "values.parquet"
    generate(rows=5_000, cols=50, out=output, chunk_rows=1_000)
    table = pq.read_table(output)
    customer_ids = table["customer_id"].to_numpy()
    assert len(np.unique(customer_ids)) == 5_000
    assert len(table["constant_value"].unique()) == 1
    near_constant = table["near_constant_value"].to_numpy()
    assert np.count_nonzero(near_constant == 1.0) / len(near_constant) >= 0.995


def test_null_rates_match_ground_truth_with_tolerance(tmp_path: Path) -> None:
    output = tmp_path / "nulls.parquet"
    generate(rows=5_000, cols=50, out=output, seed=31, chunk_rows=1_000)
    table = pq.read_table(output)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    for name, info in metadata["columns"].items():
        actual_rate = table[name].null_count / table.num_rows
        assert abs(actual_rate - info["null_rate"]) <= 0.04, name


def test_binary_target_leak_and_temporal_leakage(tmp_path: Path) -> None:
    output = tmp_path / "binary.parquet"
    generate(rows=5_000, cols=50, out=output, seed=23, chunk_rows=1_000)
    table = pq.read_table(output)
    target = table["churn"].to_numpy()
    refunds = table["refund_status"].to_numpy(zero_copy_only=False)
    valid = ~table["refund_status"].is_null().to_numpy()
    assert 0.11 <= target.mean() <= 0.19
    assert np.mean(target[valid] == refunds[valid]) >= 0.9
    event_dates = table["event_date"].to_numpy()
    post_dates = table["post_event_date"].to_numpy()
    valid_dates = (target == 1) & ~np.isnat(event_dates) & ~np.isnat(post_dates)
    assert np.all(post_dates[valid_dates] > event_dates[valid_dates])


def test_regression_target_is_skewed_and_refund_is_derived_from_price(
    tmp_path: Path,
) -> None:
    output = tmp_path / "regression.parquet"
    generate(
        rows=5_000,
        cols=44,
        out=output,
        seed=13,
        task="regression",
        chunk_rows=1_000,
    )
    table = pq.read_table(output)
    price = table["price"].to_numpy()
    refunds = table["refund_status"].to_numpy(zero_copy_only=False)
    valid = ~table["refund_status"].is_null().to_numpy()
    assert price.min() > 0
    assert float(np.quantile(price, 0.9)) > float(np.median(price))
    assert np.corrcoef(price[valid], refunds[valid])[0, 1] > 0.3


def test_low_cols_keeps_all_special_columns(tmp_path: Path) -> None:
    output = tmp_path / "minimum.parquet"
    generate(rows=10, cols=5, out=output, chunk_rows=10)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    table = pq.read_table(output)
    assert table.num_columns == len(metadata["columns"]) > 5
    assert metadata["requested_cols"] == 5


def test_duplicate_feature_rows_exist_within_each_chunk(tmp_path: Path) -> None:
    output = tmp_path / "duplicates.parquet"
    generate(rows=2_000, cols=44, out=output, chunk_rows=1_000)
    parquet = pq.ParquetFile(output)
    for row_group_index in range(parquet.num_row_groups):
        rows = parquet.read_row_group(row_group_index).drop(["customer_id"]).to_pylist()
        row_keys = [tuple(row.values()) for row in rows]
        assert len(set(row_keys)) < len(row_keys)


def test_dataset_can_be_read_by_duckdb_engine(tmp_path: Path) -> None:
    output = tmp_path / "duckdb.parquet"
    generate(rows=1_250, cols=46, out=output, chunk_rows=500)
    with DuckDBEngine(
        ResourceBudget(memory_gb=1, threads=1, time_minutes=1), tmp_path
    ) as engine:
        ref = DatasetRef(path=output)
        assert engine.row_count(ref) == 1_250
        assert len(engine.schema(ref)) == 46


@pytest.mark.slow
def test_default_chunk_size_generates_one_hundred_thousand_rows(
    tmp_path: Path,
) -> None:
    output = tmp_path / "slow.parquet"
    generate(rows=100_000, cols=44, out=output)
    parquet = pq.ParquetFile(output)
    assert parquet.metadata.num_rows == 100_000
    assert parquet.metadata.num_row_groups == 1
