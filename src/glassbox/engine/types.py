"""Validated data-engine references and aggregate specifications."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator

AGGREGATE_FUNCTIONS = frozenset(
    {
        "count",
        "count_nulls",
        "count_distinct",
        "approx_count_distinct",
        "min",
        "max",
        "mean",
        "stddev",
        "quantile",
        "approx_quantile",
        "corr",
        "skewness",
        "kurtosis",
        "count_zeros",
        "count_negatives",
        "min_length",
        "max_length",
        "avg_length",
    }
)


class DatasetRef(BaseModel):
    """Reference to one local Parquet file."""

    model_config = ConfigDict(frozen=True)

    path: Path

    @field_validator("path")
    @classmethod
    def require_parquet_path(cls, path: Path) -> Path:
        if path.suffix.lower() not in {".parquet", ".pq"}:
            raise ValueError("Dataset path must point to a Parquet file")
        return path


class AggSpec(BaseModel):
    """One allow-listed aggregate operation."""

    model_config = ConfigDict(frozen=True)

    func: str
    column: str
    alias: str
    params: dict[str, str | int | float] | None = None

    @field_validator("func")
    @classmethod
    def require_allowed_function(cls, func: str) -> str:
        normalized = func.lower()
        if normalized not in AGGREGATE_FUNCTIONS:
            raise ValueError(f"Unsupported aggregate function: {func}")
        return normalized


class DuplicateCount(BaseModel):
    """Scalar duplicate-row totals; NULL values compare equal within a row."""

    model_config = ConfigDict(frozen=True)

    total_rows: int
    distinct_rows: int
    duplicate_rows: int
