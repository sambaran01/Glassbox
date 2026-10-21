"""Typed request boundaries for verified model comparisons."""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.provenance.evaluation import canonical_json_bytes
from glassbox.reporting.model_comparison import ModelComparisonConfig


def model_comparison_idempotency_key(
    baseline_training_job_id: str,
    candidate_training_job_id: str,
    baseline_package_manifest_sha256: str,
    candidate_package_manifest_sha256: str,
    comparison_config: ModelComparisonConfig,
    *,
    baseline_failure_report_sha256: str | None = None,
    candidate_failure_report_sha256: str | None = None,
) -> str:
    """Bind deduplication to both immutable runs and the complete config."""
    key_material = {
        "schema_version": 1,
        "baseline_training_job_id": baseline_training_job_id,
        "candidate_training_job_id": candidate_training_job_id,
        "baseline_package_manifest_sha256": baseline_package_manifest_sha256,
        "candidate_package_manifest_sha256": candidate_package_manifest_sha256,
        "config": comparison_config.model_dump(mode="json"),
    }
    if baseline_failure_report_sha256 is not None:
        key_material["baseline_failure_report_sha256"] = baseline_failure_report_sha256
    if candidate_failure_report_sha256 is not None:
        key_material["candidate_failure_report_sha256"] = (
            candidate_failure_report_sha256
        )
    return (
        "model-comparison-v1:"
        + hashlib.sha256(canonical_json_bytes(key_material)).hexdigest()
    )


class ModelComparisonSubmission(BaseModel):
    """Select two successful training jobs; paths and trust anchors stay server-side."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    baseline_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    candidate_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    comparison_config: ModelComparisonConfig = Field(
        default_factory=ModelComparisonConfig
    )

    @model_validator(mode="after")
    def distinct_training_jobs(self) -> ModelComparisonSubmission:
        if self.baseline_training_job_id == self.candidate_training_job_id:
            raise ValueError("baseline and candidate training jobs must differ")
        return self
