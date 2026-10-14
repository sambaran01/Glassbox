"""Frozen, render-ready experiment configuration objects."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.preprocessing.spec import PreprocessingSpec, TrainingMode
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec


class ModelSpec(BaseModel):
    """Model constructor choices without learned estimator state."""

    model_config = ConfigDict(frozen=True)

    name: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int = 42
    threads: int = 1
    early_stopping: dict[str, Any] = Field(default_factory=dict)

    @field_validator("params", "early_stopping")
    @classmethod
    def json_safe(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            json.dumps(value, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("model configuration must be JSON serializable") from exc
        return value


class ExperimentConfig(BaseModel):
    """Complete immutable input needed to reproduce and render an experiment."""

    model_config = ConfigDict(frozen=True)

    dataset_hash: str
    schema_hash: str
    problem: ProblemSpec
    split: SplitSpec
    preprocessing: PreprocessingSpec
    training_mode: TrainingMode
    sample_rows: int | None = None
    sample_seed: int | None = None
    model: ModelSpec
    search: SearchSpec = Field(default_factory=SearchSpec)
    budget: ResourceBudget
    seed: int = 42
    primary_metric: str
    # Kept as JSON at the modeling seam so the lower-level modeling package
    # does not depend on the higher-level feature-engineering subsystem.
    feature_engineering: dict[str, Any] | None = None
    # JSON-safe approved cleaning policy; kept at this seam to avoid a modeling
    # dependency on the feature-engineering layer.
    cleaning: dict[str, Any] | None = None
    glassbox_version: str = "0.0.1"
    code_version: str = "unknown"

    @property
    def config_hash(self) -> str:
        """SHA-256 of canonical JSON for all experiment-defining inputs."""
        config = self.model_dump(mode="json")
        # Omit the new optional field when absent so legacy config identities
        # retain their pre-feature-engineering canonical payload.
        if config.get("feature_engineering") is None:
            config.pop("feature_engineering", None)
        if config.get("cleaning") is None:
            config.pop("cleaning", None)
        payload = json.dumps(
            config,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
