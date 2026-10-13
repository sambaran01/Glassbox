from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import (
    DuckDBFailureError,
    InvalidColumnError,
    MemoryLimitError,
    MissingFileError,
)
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.identifiers import quote_identifier
from glassbox.engine.types import AggSpec, DatasetRef


@pytest.fixture
def dataset(tmp_path: Path) -> DatasetRef:
    table = pa.table(
        {
            'a"; DROP TABLE x; --': [1, 2, None, 4, 5, 6, 7, 8, 9, 10] * 100,
            "group value": ["A"] * 600 + ["B"] * 400,
            "other": [float(value) for value in range(1000)],
        }
    )
    path = tmp_path / "tiny.parquet"
    pq.write_table(table, path)
    return DatasetRef(path=path)


@pytest.fixture
def engine(tmp_path: Path) -> DuckDBEngine:
    return DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=2, time_minutes=1), tmp_path
    )


def test_quote_identifier() -> None:
    assert quote_identifier('a"b') == '"a""b"'
    assert quote_identifier("column name") == '"column name"'
    assert quote_identifier("列") == '"列"'
    with pytest.raises(ValueError):
        quote_identifier("")
    with pytest.raises(ValueError):
        quote_identifier("bad\x00name")


def test_dataset_ref_requires_parquet_suffix(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        DatasetRef(path=tmp_path / "data.csv")


def test_aggregate_function_is_whitelisted() -> None:
    with pytest.raises(ValidationError):
        AggSpec(func="sum; DROP TABLE x", column="value", alias="result")


def test_duckdb_settings_are_applied(tmp_path: Path) -> None:
    temp_directory = tmp_path / "spill"
    temp_directory.mkdir()
    configured = DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=2, time_minutes=1),
        temp_directory,
        settings=Settings(duckdb_memory_fraction=0.5, _env_file=None),
    )
    rows = configured._connection.execute(
        f"SELECT {quote_identifier('name')}, {quote_identifier('value')} "
        "FROM duckdb_settings() "
        f"WHERE {quote_identifier('name')} IN "
        "('memory_limit', 'threads', 'temp_directory')"
    ).fetchall()
    settings = dict(rows)
    assert settings["memory_limit"].startswith("953.6 MiB")
    assert "MiB" in settings["memory_limit"]
    assert settings["threads"] == "2"
    assert Path(settings["temp_directory"]) == Path(str(temp_directory.resolve()))


def test_aggregate_with_nulls_and_groups(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    result = engine.aggregate(
        dataset,
        [
            AggSpec(func="count", column='a"; DROP TABLE x; --', alias="n"),
            AggSpec(func="count_nulls", column='a"; DROP TABLE x; --', alias="nulls"),
            AggSpec(func="mean", column="other", alias="average"),
        ],
        group_by=["group value"],
    )
    values = {row["group value"]: row for row in result.to_pylist()}
    assert values["A"] == {
        "group value": "A",
        "n": 540,
        "nulls": 60,
        "average": 299.5,
    }
    assert values["B"] == {
        "group value": "B",
        "n": 360,
        "nulls": 40,
        "average": 799.5,
    }
    assert engine.row_count(dataset) == 1000


def test_remaining_aggregate_functions(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    specs = [
        AggSpec(func="count_distinct", column="other", alias="distinct_count"),
        AggSpec(func="approx_count_distinct", column="other", alias="approx_count"),
        AggSpec(func="min", column="other", alias="minimum"),
        AggSpec(func="max", column="other", alias="maximum"),
        AggSpec(func="stddev", column="other", alias="deviation"),
        AggSpec(func="quantile", column="other", alias="median", params={"q": 0.5}),
        AggSpec(
            func="approx_quantile",
            column="other",
            alias="approx_median",
            params={"q": 0.5},
        ),
        AggSpec(
            func="corr",
            column="other",
            alias="correlation",
            params={"other_column": "other"},
        ),
    ]
    result = engine.aggregate(dataset, specs).to_pylist()[0]
    assert result["distinct_count"] == 1000
    assert result["approx_count"] == pytest.approx(1000, abs=200)
    assert result["minimum"] == 0
    assert result["maximum"] == 999
    assert result["deviation"] > 0
    assert result["median"] == 499.5
    assert result["approx_median"] == pytest.approx(499.5, abs=3)
    assert result["correlation"] == pytest.approx(1.0)


def test_extended_aggregates_and_exact_top_values(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    hostile = 'a"; DROP TABLE x; --'
    stats = engine.aggregate(
        dataset,
        [
            AggSpec(func="count_zeros", column="other", alias="zeros"),
            AggSpec(func="count_negatives", column="other", alias="negatives"),
            AggSpec(func="skewness", column="other", alias="skew"),
            AggSpec(func="kurtosis", column="other", alias="kurt"),
            AggSpec(func="min_length", column="group value", alias="min_len"),
            AggSpec(func="max_length", column="group value", alias="max_len"),
            AggSpec(func="avg_length", column="group value", alias="avg_len"),
        ],
    ).to_pylist()[0]
    assert stats["zeros"] == 1
    assert stats["negatives"] == 0
    assert stats["skew"] is not None
    assert stats["kurt"] is not None
    assert (stats["min_len"], stats["max_len"], stats["avg_len"]) == (1, 1, 1.0)
    values = engine.top_values(dataset, "group value", 10).to_pylist()
    assert values == [{"value": "A", "count": 600}, {"value": "B", "count": 400}]
    assert engine.top_values(dataset, hostile, 1).to_pylist() == [
        {"value": 1, "count": 100}
    ]
    assert engine.top_value_share(dataset, "group value") == pytest.approx(0.6)
    with pytest.raises(InvalidColumnError):
        engine.top_values(dataset, "missing", 1)


def test_hostile_column_is_treated_as_identifier(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    hostile = 'a"; DROP TABLE x; --'
    result = engine.to_arrow(dataset, columns=[hostile], limit=1)
    assert result.column_names == [hostile]
    assert engine.row_count(dataset) == 1000


def test_sample_is_deterministic_and_approximately_sized(
    tmp_path: Path, dataset: DatasetRef
) -> None:
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
    with (
        DuckDBEngine(budget, tmp_path) as first,
        DuckDBEngine(budget, tmp_path) as second,
    ):
        first_sample = first.sample(dataset, fraction=0.2, seed=42)
        second_sample = second.sample(dataset, fraction=0.2, seed=42)
    assert first_sample.equals(second_sample)
    assert first_sample.num_rows == pytest.approx(200, abs=30)


def test_stratified_sample_preserves_class_proportions(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    sample = engine.sample(dataset, fraction=0.2, seed=19, stratify_on="group value")
    groups = sample.column("group value").to_pylist()
    ratio_a = groups.count("A") / len(groups)
    assert ratio_a == pytest.approx(0.6, abs=0.08)


def test_sample_columns_projects_requested_columns_without_changing_rows(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    projected = engine.sample_columns(
        dataset,
        fraction=0.2,
        seed=19,
        columns=['a"; DROP TABLE x; --', "other"],
        stratify_on="group value",
    )
    full = engine.sample(dataset, fraction=0.2, seed=19, stratify_on="group value")
    assert projected.column_names == ['a"; DROP TABLE x; --', "other"]
    assert projected.num_rows == full.num_rows
    assert projected.column(1).equals(full.column("other"))
    with pytest.raises(InvalidColumnError):
        engine.sample_columns(dataset, 0.2, 19, ["missing"])


def test_to_arrow_projection_and_limit(
    engine: DuckDBEngine, dataset: DatasetRef
) -> None:
    result = engine.to_arrow(dataset, columns=["other", "group value"], limit=7)
    assert result.column_names == ["other", "group value"]
    assert result.num_rows == 7


def test_invalid_column_and_missing_file_are_typed(
    engine: DuckDBEngine, dataset: DatasetRef, tmp_path: Path
) -> None:
    with pytest.raises(InvalidColumnError):
        engine.to_arrow(dataset, columns=["unknown"])
    with pytest.raises(MissingFileError):
        engine.row_count(DatasetRef(path=tmp_path / "missing.parquet"))


def test_corrupt_parquet_raises_typed_duckdb_failure(
    engine: DuckDBEngine, tmp_path: Path
) -> None:
    corrupt_file = tmp_path / "corrupt.parquet"
    corrupt_file.write_bytes(b"not parquet data")
    with pytest.raises(DuckDBFailureError):
        engine.row_count(DatasetRef(path=corrupt_file))


def test_context_manager_closes_connection(tmp_path: Path) -> None:
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    ) as connected:
        connection = connected._connection
    with pytest.raises(duckdb.ConnectionException):
        connection.execute("SELECT 1")


def test_duplicate_row_count_handles_nulls_subsets_and_hostile_columns(
    tmp_path: Path,
) -> None:
    hostile = 'a"; DROP TABLE x; --'
    path = tmp_path / "duplicates.parquet"
    pq.write_table(
        pa.table({hostile: [1, 1, None, None], "b": ["x", "x", None, "y"]}),
        path,
    )
    ref = DatasetRef(path=path)
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    ) as engine:
        all_columns = engine.duplicate_row_count(ref)
        subset = engine.duplicate_row_count(ref, columns=[hostile])
        assert all_columns.total_rows == 4
        assert all_columns.distinct_rows == 3
        assert all_columns.duplicate_rows == 1
        assert subset.distinct_rows == 2
        assert subset.duplicate_rows == 2
        with pytest.raises(InvalidColumnError):
            engine.duplicate_row_count(ref, columns=["missing"])


def test_wide_row_hash_duplicate_count_matches_exact_grouping(tmp_path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    payload = {f"c{index}": [index, index, index + 1] for index in range(51)}
    path = tmp_path / "wide-duplicates.parquet"
    pq.write_table(pa.table(payload), path)
    ref = DatasetRef(path=path)
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path / "tmp"
    ) as engine:
        hashed = engine.duplicate_row_count(ref)
        exact = engine.duplicate_row_count(ref, exact=True)
    assert hashed == exact
    assert hashed.duplicate_rows == 1


def test_out_of_memory_maps_to_memory_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "tiny.parquet"
    pq.write_table(pa.table({"key": ["value"]}), path)
    engine = DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    )

    class OutOfMemoryConnection:
        def execute(self, sql: str, parameters: list[object]) -> object:
            raise duckdb.OutOfMemoryException("Out of Memory Error injected")

        def close(self) -> None:
            pass

    monkeypatch.setattr(engine, "_connection", OutOfMemoryConnection())
    ref = DatasetRef(path=path)
    try:
        with pytest.raises(MemoryLimitError, match="Out of Memory Error"):
            engine.row_count(ref)
    finally:
        engine.close()
