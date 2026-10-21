"""Server-owned admission and controls for the Failure Lab API."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from glassbox.provenance.evaluation import verify_evaluation_evidence
from glassbox.reporting.failure_analysis import FailureAnalysisConfig
from glassbox.reporting.feature_eligibility import (
    FAILURE_FEATURE_POLICY_VERSION,  # noqa: F401
    _is_server_blocked_feature,  # noqa: F401
    ensure_report_features_eligible,  # noqa: F401
    report_source_feature_names,  # noqa: F401
)
from glassbox.reporting.feature_eligibility import (
    failure_analysis_eligibility as _shared_failure_analysis_eligibility,
)


class FailureAnalysisControls(BaseModel):
    """User-adjustable analysis bounds; resource ceilings remain server-owned."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    min_cohort_rows: int = Field(default=30, ge=2, le=20_000)
    max_findings: int = Field(default=20, ge=1, le=20)
    max_examples: int = Field(default=30, ge=1, le=30)
    max_numeric_bins: int = Field(default=5, ge=2, le=10)
    max_categorical_values: int = Field(default=8, ge=1, le=20)
    max_pairwise_intersections: int = Field(default=0, ge=0, le=100)
    confidence_threshold: float = Field(default=0.9, gt=0.0, le=1.0)
    significance_alpha: float = Field(default=0.05, gt=0.0, le=0.2)


class FailureAnalysisSubmission(BaseModel):
    """Only bounded controls and feature selections cross the browser boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    selected_features: list[str] = Field(default_factory=list, max_length=30)
    controls: FailureAnalysisControls = Field(default_factory=FailureAnalysisControls)

    @field_validator("selected_features")
    @classmethod
    def unique_nonempty_features(cls, values: list[str]) -> list[str]:
        if any(not item.strip() for item in values):
            raise ValueError("feature names must be non-empty")
        if len(values) != len(set(values)):
            raise ValueError("selected_features must not contain duplicates")
        return values


def failure_analysis_eligibility(
    package_root: Path,
    *,
    expected_package_manifest_sha256: str,
    server_blocked_features: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Compatibility wrapper retaining the API module's verifier seam."""
    return _shared_failure_analysis_eligibility(
        package_root,
        expected_package_manifest_sha256=expected_package_manifest_sha256,
        server_blocked_features=server_blocked_features,
        evidence_verifier=verify_evaluation_evidence,
    )


def build_server_analysis_config(
    eligibility: dict[str, Any], submission: FailureAnalysisSubmission
) -> FailureAnalysisConfig:
    eligible = eligibility.get("eligible_features")
    if not isinstance(eligible, list) or any(
        not isinstance(item, str) for item in eligible
    ):
        raise ValueError("server feature eligibility is invalid")
    requested = submission.selected_features
    if not set(requested).issubset(set(eligible)):
        raise ValueError(
            "selected_features contains an unavailable or ineligible feature"
        )
    selected = set(requested)
    plan_features = eligibility.get("_analysis_exclusions", [])
    if not isinstance(plan_features, list) or any(
        not isinstance(item, str) for item in plan_features
    ):
        raise ValueError("server feature exclusions are invalid")
    # The engine receives a strict exclusion union. Ineligible plan fields are
    # blocked above by policy; omitted eligible fields are only a narrower view.
    controls = submission.controls.model_dump(mode="python")
    return FailureAnalysisConfig(
        **controls,
        max_features=max(1, min(30, len(requested))),
        excluded_features=sorted(set(plan_features) | (set(eligible) - selected)),
        memory_bytes=512 * 1024 * 1024,
        max_runtime_seconds=300,
        batch_rows=8192,
    )
