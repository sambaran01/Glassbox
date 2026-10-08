"""Typed profile and classification records."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from glassbox.profiling.timing import StageTiming


class AnalysisStatus(StrEnum):
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class ValueCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: Any
    count: int = Field(ge=0)


class ColumnProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    dtype: str
    status: AnalysisStatus = AnalysisStatus.SUCCESS
    failure_reason: str | None = None
    null_count: int | None = None
    null_pct: float | None = None
    distinct_count: int | None = None
    distinct_is_exact: bool = True
    unique_ratio: float | None = None
    min: Any = None
    max: Any = None
    mean: float | None = None
    std: float | None = None
    skewness: float | None = None
    kurtosis: float | None = None
    zeros_pct: float | None = None
    negatives_pct: float | None = None
    quantiles: dict[str, float | None] = Field(default_factory=dict)
    quantiles_approximate: bool = True
    min_length: int | None = None
    max_length: int | None = None
    avg_length: float | None = None
    top_values: list[ValueCount] = Field(default_factory=list)
    sample_values: list[str] = Field(default_factory=list)


class MissingnessSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    columns_with_nulls: int
    worst_columns: list[str]
    total_null_cells: int


class DuplicateSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    full_row_duplicates: int
    full_row_duplicate_fraction: float
    duplicates_excluding_identifiers: int | None = None
    duplicate_fraction_excluding_identifiers: float | None = None


class DatasetProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    profile_schema_version: int = 1
    profiler_version: str
    dataset_hash: str
    schema_hash: str
    rows: int
    columns: int
    file_size_bytes: int
    estimated_memory_bytes: int
    missingness: MissingnessSummary
    duplicates: DuplicateSummary
    column_profiles: list[ColumnProfile]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    seconds: float
    analysis_status: dict[str, AnalysisStatus]
    timings: dict[str, StageTiming] = Field(default_factory=dict)


class ColumnRole(StrEnum):
    NUMERICAL = "NUMERICAL"
    CATEGORICAL = "CATEGORICAL"
    BOOLEAN = "BOOLEAN"
    DATETIME = "DATETIME"
    IDENTIFIER = "IDENTIFIER"
    TEXT = "TEXT"
    CONSTANT = "CONSTANT"
    NEAR_CONSTANT = "NEAR_CONSTANT"
    HIGH_CARDINALITY = "HIGH_CARDINALITY"
    TARGET = "TARGET"
    UNKNOWN = "UNKNOWN"


class ColumnClassification(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    role: ColumnRole
    confidence: float = Field(ge=0, le=1)
    reasons: list[str] = Field(min_length=1)
    evidence: dict[str, Any]
    alternatives: list[str] = Field(default_factory=list)
    recommend_exclude: bool = False
    needs_review: bool = False
    warnings: list[str] = Field(default_factory=list)
    overridden: bool = False
    override_reason: str | None = None
    previous_role: str | None = None
    previous_reasons: list[str] = Field(default_factory=list)
    previous_confidence: float | None = None
