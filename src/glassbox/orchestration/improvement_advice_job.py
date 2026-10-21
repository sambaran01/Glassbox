"""Isolated worker entry point for evidence-grounded improvement advice."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.settings import Settings
from glassbox.core.staging import publish_file_no_replace
from glassbox.plans import load_plan, validate_approved_plan
from glassbox.provenance.evaluation import (
    EVALUATION_MANIFEST_NAME,
    EvaluationEvidenceError,
    verify_evaluation_evidence,
)
from glassbox.reporting.failure_analysis import FailureAnalysisReport
from glassbox.reporting.feature_eligibility import (
    FAILURE_FEATURE_POLICY_VERSION,
    ensure_report_features_eligible,
    failure_analysis_eligibility,
    report_source_feature_names,
)
from glassbox.reporting.improvement_advice import (
    AdvisorConfig,
    generate_improvement_advice,
    registered_capabilities,
)
from glassbox.reporting.model_comparison import ModelComparisonReport


class ImprovementAdviceJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    package_path: str
    plan_path: str
    expected_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    failure_report_path: str | None = None
    failure_report_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    comparison_report_path: str | None = None
    comparison_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    eligibility_policy_version: str = Field(min_length=1, max_length=100)
    blocked_features: list[str] = Field(default_factory=list, max_length=1000)
    analysis_config: AdvisorConfig = Field(default_factory=AdvisorConfig)
    report_path: str

    @model_validator(mode="after")
    def report_paths_have_digests(self) -> ImprovementAdviceJobRequest:
        if (self.failure_report_path is None) != (self.failure_report_sha256 is None):
            raise ValueError("F1-B path and digest must be paired")
        if (self.comparison_report_path is None) != (
            self.comparison_report_sha256 is None
        ):
            raise ValueError("F1-D path and digest must be paired")
        return self


def _owned_path(value: str, home: Path, label: str, *, file: bool) -> Path:
    candidate = Path(value)
    try:
        root = home.resolve(strict=True)
        absolute = candidate.absolute()
        relative = absolute.relative_to(root)
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"{label} cannot traverse a symlink")
        resolved = candidate.resolve(strict=True)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME") from exc
    if not resolved.is_relative_to(root):
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME")
    if file and not resolved.is_file() or not file and not resolved.is_dir():
        raise ValueError(f"{label} is unavailable under GLASSBOX_HOME")
    return resolved


def _load_report(
    path_value: str | None,
    expected_sha256: str | None,
    home: Path,
    label: str,
    report_type: type[FailureAnalysisReport] | type[ModelComparisonReport],
) -> FailureAnalysisReport | ModelComparisonReport | None:
    if path_value is None or expected_sha256 is None:
        return None
    path = _owned_path(path_value, home, label, file=True)
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError(f"{label} report exceeds the size limit")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError(f"{label} artifact digest mismatch")
    report = report_type.model_validate_json(content)
    if not report.verify_hash():
        raise ValueError(f"{label} content hash mismatch")
    return report


def run_request(request_path: Path) -> dict[str, Any]:
    settings = Settings()
    home = settings.home.expanduser().resolve(strict=True)
    request_file = _owned_path(str(request_path), home, "advice request", file=True)
    if request_file.stat().st_size > 1024 * 1024:
        raise ValueError("improvement-advice request exceeds the size limit")
    request = ImprovementAdviceJobRequest.model_validate_json(request_file.read_bytes())
    if request.eligibility_policy_version != FAILURE_FEATURE_POLICY_VERSION:
        raise ValueError("feature eligibility policy changed before advice generation")
    package = _owned_path(request.package_path, home, "training package", file=False)
    plan_path = _owned_path(request.plan_path, home, "approved plan", file=True)
    plan = load_plan(plan_path)
    plan_identity = validate_approved_plan(plan)
    evidence_result = verify_evaluation_evidence(
        package,
        expected_package_manifest_sha256=request.expected_package_manifest_sha256,
    )
    manifest = evidence_result.manifest
    if (
        evidence_result.status != "available"
        or manifest is None
        or manifest.experiment_id != request.experiment_id
        or manifest.training_job_id != request.training_job_id
        or manifest.approved_plan_identity != plan_identity
    ):
        raise EvaluationEvidenceError(
            "F1-A evidence does not match selected training job"
        )
    evaluation_manifest_path = package / "metadata" / EVALUATION_MANIFEST_NAME
    evaluation_manifest_sha256 = hashlib.sha256(
        evaluation_manifest_path.read_bytes()
    ).hexdigest()
    failure = _load_report(
        request.failure_report_path,
        request.failure_report_sha256,
        home,
        "F1-B",
        FailureAnalysisReport,
    )
    comparison = _load_report(
        request.comparison_report_path,
        request.comparison_report_sha256,
        home,
        "F1-D",
        ModelComparisonReport,
    )
    if failure is not None:
        if not isinstance(failure, FailureAnalysisReport):
            raise ValueError("F1-B report schema is unsupported")
        ensure_report_features_eligible(
            report_source_feature_names(
                (
                    (dimension.feature, dimension.kind)
                    for finding in failure.cohort_findings
                    for dimension in finding.dimensions
                ),
                task=failure.task,
            ),
            failure_analysis_eligibility(
                package,
                expected_package_manifest_sha256=(
                    request.expected_package_manifest_sha256
                ),
                server_blocked_features=request.blocked_features,
            )["eligible_features"],
        )
    if comparison is not None and not isinstance(comparison, ModelComparisonReport):
        raise ValueError("F1-D report schema is unsupported")
    eligibility = failure_analysis_eligibility(
        package,
        expected_package_manifest_sha256=request.expected_package_manifest_sha256,
        server_blocked_features=request.blocked_features,
    )
    eligible_features = eligibility.get("eligible_features")
    if not isinstance(eligible_features, list) or any(
        not isinstance(item, str) for item in eligible_features
    ):
        raise ValueError("server feature eligibility is unavailable")
    capabilities = registered_capabilities(manifest.task, manifest.training_mode)
    report = generate_improvement_advice(
        manifest,
        failure,
        comparison,
        plan,
        capabilities,
        request.analysis_config,
        package_manifest_sha256=request.expected_package_manifest_sha256,
        evaluation_manifest_sha256=evaluation_manifest_sha256,
        eligible_features=eligible_features,
    )
    if (
        report.evidence_identity.training_job_id != request.training_job_id
        or report.approved_plan_identity != plan_identity
    ):
        raise ValueError("advice report does not match selected evidence")
    output = Path(request.report_path).absolute()
    if output.parent.resolve(strict=True) != request_file.parent or output.exists():
        raise ValueError("improvement-advice output path is invalid or already exists")
    content = report.canonical_bytes() + b"\n"
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=request_file.parent,
            prefix=".improvement-advice-",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        publish_file_no_replace(temporary_name, output)
        Path(temporary_name).unlink(missing_ok=True)
        temporary_name = None
    finally:
        if temporary_name is not None:
            Path(temporary_name).unlink(missing_ok=True)
    return {
        "experiment_id": request.experiment_id,
        "training_job_id": request.training_job_id,
        "improvement_advice_report_sha256": hashlib.sha256(content).hexdigest(),
        "improvement_advice_report_hash": report.report_sha256,
        "status": report.status,
        "recommendation_count": len(report.recommendations),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        result = run_request(arguments.request)
    except Exception as exc:
        print(f"Improvement advice failed: {exc}", file=sys.stderr, flush=True)
        return 2
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
