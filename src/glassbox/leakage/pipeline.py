"""Audit supplied executed-pipeline facts without altering training."""

from __future__ import annotations

from glassbox.leakage.models import LeakageFinding
from glassbox.leakage.scan_models import CheckStatus, DetectorCoverage, PipelineEvidence


def audit_pipeline(
    evidence: PipelineEvidence | None,
    *,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
) -> tuple[list[LeakageFinding], DetectorCoverage]:
    if evidence is None:
        return [], DetectorCoverage(
            detector="pipeline_audit",
            detector_version="1",
            status=CheckStatus.UNSUPPORTED,
            rows_examined=0,
            columns_examined=0,
            reason="no executed pipeline evidence supplied",
        )
    violations: list[tuple[str, tuple[str, ...]]] = []
    if target in evidence.predictor_columns:
        violations.append(("target_in_predictors", (target,)))
    if evidence.fitted_partition != "train":
        violations.append(("fitted_outside_train", (target,)))
    if evidence.feature_selection_partition not in {None, "train"}:
        violations.append(("feature_selection_used_holdout", (target,)))
    if evidence.oversampling_before_split:
        violations.append(("oversampling_before_split", (target,)))
    findings = [
        LeakageFinding.create(
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
            target=target,
            task=task,
            detector="pipeline_audit",
            detector_version="1",
            status="strongly_suspected",
            severity="high",
            columns=columns,
            evidence={
                "violation": violation,
                "backend": evidence.backend,
                "execution_identity": evidence.execution_identity,
                "source": "caller_supplied_execution_record_unverified",
            },
            sampling_strategy="none_execution_record",
            sample_size=0,
            verification_scope="execution_record",
            rows_checked=0,
            limitations=(
                "The caller must authenticate the execution record against the run.",
            ),
            explanation=(
                "The supplied executed-pipeline record shows a fitting "
                "or predictor boundary violation."
            ),
            suggested_actions=("review_executed_pipeline",),
        )
        for violation, columns in violations
    ]
    return findings, DetectorCoverage(
        detector="pipeline_audit",
        detector_version="1",
        status=CheckStatus.FINDINGS if findings else CheckStatus.INCOMPLETE,
        rows_examined=0,
        columns_examined=len(evidence.predictor_columns),
        reason="caller-supplied execution facts were not independently authenticated",
        measurements={"executed_record_checks": 4, "authenticated": 0},
    )
