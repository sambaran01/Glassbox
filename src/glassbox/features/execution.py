"""Strict approved feature-engineering configuration for experiment plans."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from glassbox.features.specs import TransformSpec


class ExplicitFeatureSelection(BaseModel):
    """An approval-bound, ordered set of transformed outputs to retain."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    mode: Literal["explicit"]
    retained_features: list[str] = Field(min_length=1, max_length=100_000)

    @field_validator("retained_features")
    @classmethod
    def unique_nonempty(cls, value: list[str]) -> list[str]:
        if any(not name for name in value) or len(value) != len(set(value)):
            raise ValueError("retained feature names must be unique and non-empty")
        return value


class FeatureEngineeringProvenance(BaseModel):
    """Optional source-artifact identities and explicit review notes."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    discovery_artifact_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    selection_artifact_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    recommendation_ids: list[str] = Field(default_factory=list, max_length=10_000)
    recommendation_evidence_references: dict[str, list[str]] = Field(
        default_factory=dict, max_length=10_000
    )
    manual_modifications: list[str] = Field(default_factory=list, max_length=1_000)

    @field_validator("recommendation_ids", "manual_modifications")
    @classmethod
    def bounded_strings(cls, value: list[str]) -> list[str]:
        if any(not item or len(item) > 4096 for item in value):
            raise ValueError(
                "provenance strings must be non-empty and at most 4096 chars"
            )
        return value

    @field_validator("recommendation_evidence_references")
    @classmethod
    def bounded_evidence_references(
        cls, value: dict[str, list[str]]
    ) -> dict[str, list[str]]:
        if any(
            not recommendation_id
            or len(references) > 20
            or any(not reference or len(reference) > 4096 for reference in references)
            for recommendation_id, references in value.items()
        ):
            raise ValueError("recommendation evidence references exceed limits")
        return value


class FeatureEngineeringConfig(BaseModel):
    """Versioned executable feature configuration; absent means legacy behavior."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    transformations: TransformSpec
    selection: ExplicitFeatureSelection | None = None
    provenance: FeatureEngineeringProvenance = Field(
        default_factory=FeatureEngineeringProvenance
    )

    @property
    def identity(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def validate_feature_engineering_config(
    value: object,
    *,
    target: str,
    included_columns: list[str],
    excluded_columns: list[str],
    dataset_fingerprint: str,
    schema_fingerprint: str,
    model_name: str | None = None,
) -> FeatureEngineeringConfig:
    """Validate operation sources against a frozen experiment's raw schema."""
    config = FeatureEngineeringConfig.model_validate(value)
    spec = config.transformations
    sparse_output_operations = [
        operation.operation_id
        for operation in spec.operations
        if operation.type == "hashing"
        or (
            operation.type == "one_hot" and operation.params.get("sparse", True) is True
        )
    ]
    if model_name == "hist_gradient_boosting" and sparse_output_operations:
        raise ValueError(
            "HistGradientBoosting does not accept sparse feature-engineering "
            f"outputs: {sparse_output_operations}"
        )
    sources = {source for op in spec.operations for source in op.sources}
    if target in sources or spec.target not in {None, target}:
        raise ValueError(
            "target-derived predictors are forbidden in feature engineering"
        )
    if target in spec.excluded_columns:
        raise ValueError("target cannot be listed as an excluded feature source")
    excluded = set(excluded_columns) | set(spec.excluded_columns)
    overlap = sorted(sources & excluded)
    if overlap:
        raise ValueError(f"feature transformations use excluded sources: {overlap}")
    unknown = sorted(sources - set(included_columns))
    if unknown:
        raise ValueError(f"feature transformations use unapproved sources: {unknown}")
    if spec.dataset_fingerprint not in {None, dataset_fingerprint}:
        raise ValueError("transformation dataset fingerprint differs from plan")
    if spec.schema_fingerprint not in {None, schema_fingerprint}:
        raise ValueError("transformation schema fingerprint differs from plan")
    return config
