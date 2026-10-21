"""Frozen JSON-safe preprocessing choices and thresholds."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ModelFamily = Literal["linear", "gbdt"]
TrainingMode = Literal["IN_MEMORY", "SAMPLED", "OUT_OF_CORE"]


class PreprocessingConfig(BaseModel):
    """Thresholds used while planning feature encodings."""

    model_config = ConfigDict(frozen=True)

    low_cardinality_max: int = Field(default=30, ge=2)
    rare_level_min_frequency: int = Field(default=10, ge=1)
    frequency_smoothing: float = Field(default=1.0, ge=0)
    gbdt_category_max_levels: int = Field(default=5000, ge=2)
    missing_indicator_null_share: float = Field(default=0.05, ge=0, le=1)
    quantile_abs_skew_threshold: float = Field(default=2.0, ge=0)
    quantile_kurtosis_threshold: float = Field(default=10.0, ge=0)
    sparse_onehot_min_features: int = Field(default=1000, ge=1)
    quantile_fit_rows: int = Field(default=100_000, ge=1)
    quantile_n_quantiles: int = Field(default=1000, ge=1)
    transform_batch_rows: int = Field(default=100_000, ge=1)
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
    numeric_quantile_columns: list[str] = Field(default_factory=list)
    numeric_standard_columns: list[str] = Field(default_factory=list)
    quantile_abs_skew_threshold: float = 2.0
    quantile_kurtosis_threshold: float = 10.0
    sparse_onehot_min_features: int = 1000
    quantile_fit_rows: int = 100_000
    quantile_n_quantiles: int = 1000
    transform_batch_rows: int = 100_000
    boolean_columns: list[str]
    categorical_low_columns: list[str]
    categorical_high_columns: list[str]
    datetime_columns: list[str]
    datetime_formats: dict[str, str] = Field(default_factory=dict)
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
    sparse_one_hot: bool = False
    seed: int = 42
    training_mode: TrainingMode = "IN_MEMORY"
    feature_use_reason: str | None = None
