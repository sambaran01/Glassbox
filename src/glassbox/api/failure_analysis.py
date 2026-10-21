"""Server-owned admission and controls for the Failure Lab API."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from glassbox.provenance.evaluation import (
    EvaluationEvidenceError,
    verify_evaluation_evidence,
)
from glassbox.reporting.failure_analysis import FailureAnalysisConfig

FAILURE_FEATURE_POLICY_VERSION = "glassbox.failure-feature-eligibility/1"
_MAX_OPTIONS = 200
_SENSITIVE_TOKENS = {
    "age",
    "address",
    "accountnumber",
    "birthday",
    "birthdate",
    "cardnumber",
    "citizenship",
    "creditcard",
    "disability",
    "dob",
    "email",
    "ethnicity",
    "firstname",
    "fullname",
    "gender",
    "genetic",
    "health",
    "ipaddress",
    "lastname",
    "license",
    "mail",
    "maritalstatus",
    "medical",
    "mobile",
    "nationalid",
    "nationality",
    "name",
    "passport",
    "pregnancy",
    "race",
    "religion",
    "phone",
    "politicalaffiliation",
    "sex",
    "sin",
    "sexualorientation",
    "socialsecuritynumber",
    "ssn",
    "taxid",
    "telephone",
    "veteranstatus",
    "biometric",
}
_IDENTIFIER_TOKENS = {"guid", "id", "index", "pk", "uuid"}
_REPORT_DERIVED_DIMENSIONS = {"actual_class"}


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


def _is_server_blocked_feature(name: str, configured: set[str]) -> bool:
    camel_case_split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    normalized = camel_case_split.casefold().strip()
    if normalized in configured:
        return True
    tokens = {token for token in re.split(r"[^a-z0-9]+", normalized) if token}
    compact = re.sub(r"[^a-z0-9]+", "", normalized)
    if tokens & _SENSITIVE_TOKENS or compact in _SENSITIVE_TOKENS:
        return True
    if tokens & _IDENTIFIER_TOKENS or compact in _IDENTIFIER_TOKENS:
        return True
    return False


def failure_analysis_eligibility(
    package_root: Path,
    *,
    expected_package_manifest_sha256: str,
    server_blocked_features: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Verify F1-A package evidence and derive eligible features on the server.

    The browser cannot make an excluded column eligible. It receives only this
    result and may further narrow the set when submitting an analysis.
    """

    try:
        evidence = verify_evaluation_evidence(
            package_root,
            expected_package_manifest_sha256=expected_package_manifest_sha256,
        )
    except (EvaluationEvidenceError, OSError, ValueError) as exc:
        raise ValueError(f"evaluation evidence is unavailable: {exc}") from exc
    manifest = evidence.manifest
    if evidence.status != "available" or manifest is None:
        reason = evidence.reason or "F1-A prediction evidence is unsupported"
        raise ValueError(reason)
    predictions = manifest.predictions
    if predictions is None:
        raise ValueError("F1-A prediction evidence is unavailable")

    plan_path = package_root / "metadata" / "plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError("the verified approved-plan artifact is unavailable") from exc
    configurations = plan.get("resolved_configurations")
    configuration = (
        configurations.get(manifest.model_name)
        if isinstance(configurations, dict)
        else None
    )
    if not isinstance(configuration, dict):
        raise ValueError("the winning approved-plan configuration is unavailable")
    preprocessing = configuration.get("preprocessing")
    problem = configuration.get("problem")
    if not isinstance(preprocessing, dict) or not isinstance(problem, dict):
        raise ValueError("the approved-plan feature contract is unavailable")
    included = preprocessing.get("included_columns")
    excluded = preprocessing.get("excluded_columns")
    target = problem.get("target")
    plan_dataset_fingerprint = plan.get("dataset_fingerprint")
    plan_schema_fingerprint = plan.get("schema_fingerprint")
    if (
        not isinstance(included, list)
        or not isinstance(target, str)
        or any(not isinstance(name, str) for name in included)
        or plan_dataset_fingerprint != manifest.dataset_fingerprint
        or plan_schema_fingerprint != manifest.schema_fingerprint
    ):
        raise ValueError("the approved plan does not match verified evidence schema")
    excluded_names = {
        item.get("name")
        for item in (excluded if isinstance(excluded, list) else [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    configured = {item.casefold().strip() for item in server_blocked_features}
    eligible = [
        name
        for name in included
        if name != target
        and name not in excluded_names
        and not _is_server_blocked_feature(name, configured)
    ]
    if len(eligible) > _MAX_OPTIONS:
        eligible = eligible[:_MAX_OPTIONS]
    return {
        "schema_version": 1,
        "policy_version": FAILURE_FEATURE_POLICY_VERSION,
        "experiment_id": manifest.experiment_id,
        "training_job_id": manifest.training_job_id,
        "package_manifest_sha256": expected_package_manifest_sha256,
        "model_name": manifest.model_name,
        "estimator_class": manifest.estimator_class,
        "task": manifest.task,
        "target_name": target,
        "dataset_fingerprint": manifest.dataset_fingerprint,
        "schema_fingerprint": manifest.schema_fingerprint,
        "approved_plan_sha256": manifest.approved_plan_sha256,
        "model_sha256": manifest.model_sha256,
        "split_identity": manifest.split_identity,
        "split_assignments_sha256": manifest.split_assignments_sha256,
        "evaluation_partition": manifest.evaluation_partition,
        "prediction_rows": predictions.rows,
        "validation_partition_rows": predictions.source_partition_rows,
        "eligible_features": eligible,
        "eligible_feature_count": len(eligible),
        "excluded_feature_count": len(set(included) - set(eligible)),
        "feature_selection_limit": 30,
        "supported": True,
        "_analysis_exclusions": sorted(set(included) - set(eligible)),
    }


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


def ensure_report_features_eligible(
    cohort_features: Iterable[str], eligible_features: Collection[str]
) -> None:
    """Prevent reports created under an older policy from exposing blocked fields."""

    eligible = set(eligible_features)
    disallowed = sorted(set(cohort_features) - eligible - _REPORT_DERIVED_DIMENSIONS)
    if disallowed:
        raise ValueError(
            "stored analysis contains fields no longer allowed by server policy"
        )


def report_source_feature_names(
    dimensions: Iterable[tuple[str, str]],
    *,
    task: str,
) -> set[str]:
    """Return source features referenced by a report, excluding verified target views.

    ``actual_class`` and regression ``target_value`` ranges are derived from
    verified held-out labels. F1-B uses that fixed report-only name rather than
    the source target column. Neither dimension makes a target selectable for
    cohort search.
    """

    source_features: set[str] = set()
    for feature, kind in dimensions:
        if feature == "actual_class" and kind == "class_label":
            continue
        if kind == "target_range":
            if task == "regression" and feature == "target_value":
                continue
            raise ValueError("stored target-range dimension is not supported")
        source_features.add(feature)
    return source_features
