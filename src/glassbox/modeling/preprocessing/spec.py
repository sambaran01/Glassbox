"""Frozen JSON-safe preprocessing choices and thresholds."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ModelFamily = Literal["linear", "gbdt"]
TrainingMode = Literal["IN_MEMORY", "SAMPLED"]


class PreprocessingConfig(BaseModel):
    """Thresholds used while planning feature encodings."""

    model_config = ConfigDict(frozen=True)

    low_cardinality_max: int = Field(default=30, ge=2)
    rare_level_min_frequency: int = Field(default=10, ge=1)
    frequency_smoothing: float = Field(default=1.0, ge=0)
    gbdt_category_max_levels: int = Field(default=5000, ge=2)
    missing_indicator_null_share: float = Field(default=0.05, ge=0, le=1)
    numeric_impute_strategy: Literal["median", "mean"] = "median"
    scale_numeric: bool = True
    log_transform_numeric: bool = False
    suspect_names: tuple[str, ...] = ()


class ExcludedColumn(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    reason: str


class PreprocessingSpec(BaseModel):
    """Complete portable preprocessing plan; learned values are intentionally absent."""

    model_config = ConfigDict(frozen=True)

    model_family: ModelFamily
    included_columns: list[str]
    excluded_columns: list[ExcludedColumn]
    numeric_columns: list[str]
    boolean_columns: list[str]
    categorical_low_columns: list[str]
    categorical_high_columns: list[str]
    datetime_columns: list[str]
    gbdt_categorical_columns: list[str]
    target: str
    numeric_impute_strategy: Literal["median", "mean"]
    scale_numeric: bool
    log_transform_numeric: bool
    min_frequency: int
    frequency_smoothing: float
    missing_indicator_columns: list[str]
    nan_policy: Literal["impute_and_indicate", "preserve"]
    low_cardinality_max: int
    gbdt_category_max_levels: int
    seed: int = 42
    training_mode: TrainingMode = "IN_MEMORY"
    feature_use_reason: str | None = None
