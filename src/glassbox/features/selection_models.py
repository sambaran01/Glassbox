"""Versioned configuration and portable evidence models for feature selection."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SelectionConfig(BaseModel):
    """Strict deterministic caps and methods for advisory feature evaluation."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    variance_threshold: float = Field(default=0.0, ge=0.0, le=1e12)
    binary_prevalence_threshold: float = Field(default=0.001, ge=0.0, lt=0.5)
    near_constant_prevalence_threshold: float = Field(default=0.99, gt=0.5, le=1.0)
    redundancy_threshold: float = Field(default=0.95, gt=0.0, le=1.0)
    univariate_method: Literal[
        "mutual_information", "f_score", "chi2", "f_regression"
    ] = "mutual_information"
    max_features: int = Field(default=500, ge=1, le=5000)
    max_pairs: int = Field(default=10000, ge=0, le=1000000)
    max_samples: int = Field(default=10000, ge=2, le=1000000)
    max_output_bytes: int = Field(default=16 * 1024 * 1024, ge=1024, le=256 * 1024**2)
    non_finite_policy: Literal["error", "zero"] = "error"
    random_seed: int = Field(default=0, ge=0, le=2**32 - 1)
    enable_permutation_importance: bool = False
    importance_partition: Literal["training", "validation"] = "training"
    importance_metric: Literal[
        "accuracy",
        "f1",
        "average_precision",
        "roc_auc",
        "r2",
        "neg_mean_absolute_error",
    ] = "accuracy"
    positive_class: str | int | float | bool | None = None
    importance_max_features: int = Field(default=20, ge=1, le=500)
    importance_repeats: int = Field(default=3, ge=1, le=20)

    @model_validator(mode="after")
    def finite_thresholds(self) -> SelectionConfig:
        for name in (
            "variance_threshold",
            "binary_prevalence_threshold",
            "near_constant_prevalence_threshold",
            "redundancy_threshold",
        ):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        if isinstance(self.positive_class, float) and not math.isfinite(
            self.positive_class
        ):
            raise ValueError("positive_class must be finite")
        return self


class FeatureSelectionArtifact(BaseModel):
    """Bounded, integrity-checked selection evidence; never an execution plan."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    transformation_state_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    configuration_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    partition_identity: str = Field(min_length=1, max_length=256)
    problem_type: Literal[
        "binary_classification", "multiclass_classification", "regression"
    ]
    rows_available: int = Field(ge=1)
    rows_evaluated: int = Field(ge=1)
    sampled: bool
    evaluated_features: list[str]
    feature_results: list[dict[str, Any]]
    redundancy_groups: list[dict[str, Any]]
    skipped_methods: list[dict[str, str]]
    diagnostics: list[dict[str, Any]]
    resource_estimates: dict[str, Any]
    ledger_run_id: str | None = None
    artifact_identity: str = Field(pattern=r"^[0-9a-f]{64}$")


def selection_config_identity(config: SelectionConfig) -> str:
    """Return the canonical SHA-256 identity of a selection configuration."""
    encoded = json.dumps(
        config.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def verify_selection_artifact(artifact: FeatureSelectionArtifact) -> bool:
    """Verify canonical artifact integrity."""
    payload = artifact.model_dump(mode="json")
    identity = str(payload.pop("artifact_identity"))
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest() == identity


def load_selection_artifact(data: str | bytes) -> FeatureSelectionArtifact:
    """Safely validate bounded JSON and its canonical integrity identity."""
    encoded = data.encode("utf-8") if isinstance(data, str) else data
    if len(encoded) > 256 * 1024**2:
        raise ValueError("selection artifact exceeds the 256 MiB safety limit")
    artifact = FeatureSelectionArtifact.model_validate_json(encoded)
    if not verify_selection_artifact(artifact):
        raise ValueError("selection artifact integrity check failed")
    return artifact


def with_artifact_identity(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe selection document with its content identity."""
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    return {**payload, "artifact_identity": hashlib.sha256(encoded).hexdigest()}
