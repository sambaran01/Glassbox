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
