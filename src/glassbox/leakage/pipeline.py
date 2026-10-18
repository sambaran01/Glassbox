"""Audit pipeline claims and verified execution events without altering training."""

from __future__ import annotations

from dataclasses import dataclass

from glassbox.leakage.models import LeakageFinding
from glassbox.leakage.scan_models import CheckStatus, DetectorCoverage, PipelineEvidence
from glassbox.provenance.models import ExecutionEvent


@dataclass(frozen=True)
class VerifiedPipelineEvidence:
    """Events produced only after the package is bound to a successful job.

    This adapter is constructed by the orchestration boundary after package,
    script, dataset, plan, assignment, and event checksums have been verified.
    It is not accepted from HTTP input.
    """

    backend: str
    execution_identity: str
    predictor_columns: tuple[str, ...]
    events: tuple[ExecutionEvent, ...]
    predictor_binding_verified: bool


def audit_pipeline(
    evidence: PipelineEvidence | VerifiedPipelineEvidence | None,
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
    if isinstance(evidence, VerifiedPipelineEvidence):
        return _audit_verified_events(
            evidence,
            target=target,
            task=task,
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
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


def _audit_verified_events(
    evidence: VerifiedPipelineEvidence,
    *,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
) -> tuple[list[LeakageFinding], DetectorCoverage]:
    events = evidence.events
    split_events = [item for item in events if item.event_type == "split_established"]
    model_started = [item for item in events if item.event_type == "model_fit_started"]
    model_completed = [
        item for item in events if item.event_type == "model_fit_completed"
    ]
    evaluations = [item for item in events if item.event_type == "evaluation_completed"]
    fits_started = [
        item for item in events if item.event_type == "preprocessing_fit_started"
    ]
    fits_completed = [
        item for item in events if item.event_type == "preprocessing_fit_completed"
    ]
    reasons: list[str] = []
    if not evidence.predictor_binding_verified:
        reasons.append(
            "executed model could not be matched to its approved plan configuration"
        )
    if len(split_events) != 1:
        reasons.append("execution must contain exactly one split-established event")
    split_sequence = split_events[0].sequence if len(split_events) == 1 else None
    if (
        not model_started
        or not model_completed
        or len(model_started) != len(model_completed)
    ):
        reasons.append("model fit start/completion events are missing or unpaired")
    if not evaluations:
        reasons.append("no completed evaluation event was recorded")
    if not fits_started or len(fits_started) != len(fits_completed):
        reasons.append(
            "preprocessing fit start/completion events are missing or unpaired"
        )

    for event in (*fits_started, *model_started):
        if split_sequence is None or event.sequence <= split_sequence:
            reasons.append("a fit event is missing a preceding split event")
            break

    active_fits: dict[str, ExecutionEvent] = {}
    active_models: dict[str, ExecutionEvent] = {}
    paired_fits = 0
    paired_models = 0
    violations: list[tuple[str, str, int]] = []

    def record_fit_partition(
        event: ExecutionEvent, start: ExecutionEvent | None
    ) -> None:
        partition = event.fit_partition
        if partition is None:
            reasons.append("fit partition is missing")
            return
        if start is not None and start.fit_partition != partition:
            reasons.append(
                "fit partition changed between operation start and completion"
            )
            return
        partitions = tuple(part.strip() for part in partition.split(","))
        known_partitions = {"train", "validation", "test"}
        if (
            not partitions
            or len(set(partitions)) != len(partitions)
            or any(part not in known_partitions for part in partitions)
        ):
            reasons.append("fit partition uses an unrecognized partition label")
            return
        if set(partitions) == {"train"}:
            return
        # Any recorded fit including a held-out partition violates the boundary.
        # Composite values (for example train,validation) preserve what the
        # runtime actually fitted on rather than collapsing that fact to one
        # partition. Unknown labels are never promoted to proof.
        violations.append((event.operation_id, partition, event.sequence))

    for event in events:
        if event.event_type == "preprocessing_fit_started":
            if event.operation_id in active_fits:
                reasons.append("preprocessing fit operation was started twice")
                continue
            active_fits[event.operation_id] = event
        elif event.event_type == "preprocessing_fit_completed":
            start = active_fits.pop(event.operation_id, None)
            if start is None:
                reasons.append("preprocessing fit completion has no matching start")
            else:
                paired_fits += 1
                record_fit_partition(event, start)
        elif event.event_type == "model_fit_started":
            if event.operation_id in active_models:
                reasons.append("model fit operation was started twice")
                continue
            active_models[event.operation_id] = event
        elif event.event_type == "model_fit_completed":
            start = active_models.pop(event.operation_id, None)
            if start is None:
                reasons.append("model fit completion has no matching start")
            else:
                paired_models += 1
                record_fit_partition(event, start)
    if active_fits:
        reasons.append("one or more preprocessing fits did not complete")
    if active_models:
        reasons.append("one or more model fits did not complete")
    if model_completed:
        last_model_fit = max(item.sequence for item in model_completed)
        if any(item.sequence < last_model_fit for item in evaluations):
            reasons.append("evaluation was recorded before model fitting completed")

    findings: list[LeakageFinding] = []
    if target in evidence.predictor_columns:
        findings.append(
            LeakageFinding.create(
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                target=target,
                task=task,
                detector="pipeline_audit",
                detector_version="2",
                status="confirmed",
                severity="critical",
                columns=(target,),
                evidence={
                    "violation": "target_in_executed_plan_predictors",
                    "backend": evidence.backend,
                    "training_run_id": evidence.execution_identity,
                    "source": "verified_plan_and_successful_training_job",
                },
                sampling_strategy="none_verified_execution_record",
                sample_size=0,
                verification_scope="execution_record",
                rows_checked=0,
                limitations=(
                    "The executed plan included the target; deployment-time "
                    "availability still requires domain review.",
                ),
                explanation=(
                    "The verified plan included the target among its predictors."
                ),
                suggested_actions=("review_executed_predictors",),
            )
        )
    violation_pairs = sorted(
        {(operation_id, partition) for operation_id, partition, _ in violations}
    )
    for operation_id, fit_partition in violation_pairs:
        sequence = min(
            item_sequence
            for item_operation, item_partition, item_sequence in violations
            if item_operation == operation_id and item_partition == fit_partition
        )
        findings.append(
            LeakageFinding.create(
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                target=target,
                task=task,
                detector="pipeline_audit",
                detector_version="2",
                status="confirmed",
                severity="critical",
                columns=evidence.predictor_columns or (target,),
                evidence={
                    "violation": "fit_outside_training_partition",
                    "operation_id": operation_id,
                    "fit_partition": fit_partition,
                    "event_sequence": sequence,
                    "backend": evidence.backend,
                    "training_run_id": evidence.execution_identity,
                    "source": "verified_runtime_execution_event",
                },
                sampling_strategy="none_verified_execution_record",
                sample_size=0,
                verification_scope="execution_record",
                rows_checked=0,
                limitations=(
                    "The event proves the recorded fit boundary; it does not inspect "
                    "third-party estimator internals.",
                ),
                explanation=(
                    f"Verified runtime evidence shows {operation_id} fitted on the "
                    f"{fit_partition} partition."
                ),
                suggested_actions=("review_preprocessing_fit_boundary",),
            )
        )

    # Keep proven findings even if other event pairs are incomplete, while
    # ensuring detector coverage never implies a complete audit in that case.
    status = (
        CheckStatus.INCOMPLETE
        if reasons
        else CheckStatus.FINDINGS
        if findings
        else CheckStatus.PASSED
    )
    return findings, DetectorCoverage(
        detector="pipeline_audit",
        detector_version="2",
        status=status,
        rows_examined=0,
        columns_examined=len(evidence.predictor_columns),
        reason="; ".join(dict.fromkeys(reasons)) or None,
        measurements={
            "authenticated": 1,
            "event_count": len(events),
            "fit_operations_started": len(fits_started),
            "fit_operations_completed": paired_fits,
            "model_fit_events": paired_models,
            "evaluation_events": len(evaluations),
        },
    )
