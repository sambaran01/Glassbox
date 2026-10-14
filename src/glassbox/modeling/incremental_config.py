"""Approval-bound configuration for deterministic incremental SGD runs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class IncrementalTrainingConfig(BaseModel):
    """Resource and optimizer settings frozen into an experiment plan."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    batch_rows: int = Field(default=4096, ge=1, le=1_000_000)
    epochs: int = Field(default=10, ge=1, le=500)
    alpha: float = Field(default=0.0001, gt=0, allow_inf_nan=False)
    penalty: Literal["l2", "l1", "elasticnet"] = "l2"
    learning_rate: Literal["optimal", "constant", "invscaling", "adaptive"] = "constant"
    eta0: float = Field(default=0.01, gt=0, le=10, allow_inf_nan=False)
    power_t: float = Field(default=0.5, gt=0, le=1, allow_inf_nan=False)
    validation_score_memory_fraction: float = Field(
        default=0.2, gt=0, le=0.3, allow_inf_nan=False
    )

    @model_validator(mode="after")
    def adaptive_rate_has_initial_step(self) -> IncrementalTrainingConfig:
        if self.learning_rate == "adaptive" and self.eta0 <= 0:
            raise ValueError("adaptive learning rate requires eta0 > 0")
        return self


class LightGBMSequenceConfig(BaseModel):
    """Admission-bound controls for LightGBM's Sequence input path.

    LightGBM still builds native binned Dataset storage for all rows; these
    limits bound Python-side reads and reject estimates above the planner cap.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    batch_rows: int = Field(default=4096, ge=1, le=1_000_000)
    max_features: int = Field(default=2048, ge=1, le=20_000)
    sequence_cache_mb: int = Field(default=64, ge=1, le=512)
    max_row_group_mb: int = Field(default=128, ge=1, le=512)
    dataset_memory_multiplier: float = Field(default=5.0, ge=2.0, le=12.0)
    validation_score_memory_fraction: float = Field(
        default=0.1, gt=0, le=0.3, allow_inf_nan=False
    )


class XGBoostExternalMemoryConfig(BaseModel):
    """Approved Python-batch, native-dataset, and scratch-disk limits."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    batch_rows: int = Field(default=4096, ge=1, le=1_000_000)
    max_features: int = Field(default=2048, ge=1, le=20_000)
    max_source_batch_mb: int = Field(default=128, ge=1, le=512)
    max_cache_mb: int = Field(default=4096, ge=16, le=1_048_576)
    dataset_memory_multiplier: float = Field(
        default=16.0, ge=16.0, le=64.0, allow_inf_nan=False
    )
    validation_score_memory_fraction: float = Field(
        default=0.1, gt=0, le=0.3, allow_inf_nan=False
    )
