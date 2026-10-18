"""Pipeline findings require verified, complete runtime execution events."""

from __future__ import annotations

from glassbox.leakage.pipeline import VerifiedPipelineEvidence, audit_pipeline
from glassbox.leakage.scan_models import CheckStatus
from glassbox.provenance.models import ExecutionEvent

_DATASET = "a" * 64
_SCHEMA = "b" * 64
_SCRIPT = "c" * 64


def _event(
    sequence: int,
    event_type: str,
    operation_id: str,
    *,
    fit_partition: str | None = None,
) -> ExecutionEvent:
    return ExecutionEvent(
        sequence=sequence,
        event_type=event_type,  # type: ignore[arg-type]
        operation_id=operation_id,
        operation_version="1",
        training_run_id="run-verified",
        training_job_id="job-verified",
        dataset_fingerprint=_DATASET,
        plan_identity="d" * 64,
        canonical_ir_identity=None,
        generated_script_sha256=_SCRIPT,
        executed_script_sha256=_SCRIPT,
        fit_partition=fit_partition,
    )


def _events(*, fit_partition: str = "train") -> tuple[ExecutionEvent, ...]:
    return (
        _event(0, "split_established", "glassbox.split_indices/1"),
        _event(
            1,
            "preprocessing_fit_started",
            "glassbox.column_transformer",
            fit_partition=fit_partition,
        ),
        _event(
            2,
            "preprocessing_fit_completed",
            "glassbox.column_transformer",
            fit_partition=fit_partition,
        ),
        _event(3, "model_fit_started", "model:random_forest", fit_partition="train"),
        _event(4, "model_fit_completed", "model:random_forest", fit_partition="train"),
        _event(5, "evaluation_completed", "validation_evaluation"),
    )


def _evidence(events: tuple[ExecutionEvent, ...]) -> VerifiedPipelineEvidence:
    return VerifiedPipelineEvidence(
        backend="plan-aware-v2",
        execution_identity="run-verified",
        predictor_columns=("feature",),
        events=events,
        predictor_binding_verified=True,
    )


def _audit(evidence: VerifiedPipelineEvidence):
    return audit_pipeline(
        evidence,
        target="target",
        task="regression",
        dataset_fingerprint=_DATASET,
        schema_fingerprint=_SCHEMA,
    )


def test_verified_train_only_fit_events_pass_scoped_audit() -> None:
    findings, coverage = _audit(_evidence(_events()))

    assert findings == []
    assert coverage.status == CheckStatus.PASSED
    assert coverage.measurements["authenticated"] == 1
    assert coverage.measurements["fit_operations_completed"] == 1


def test_verified_holdout_fit_event_is_confirmed() -> None:
    findings, coverage = _audit(_evidence(_events(fit_partition="test")))

    assert coverage.status == CheckStatus.FINDINGS
    assert len(findings) == 1
    assert findings[0].status == "confirmed"
    assert findings[0].evidence["fit_partition"] == "test"
    assert findings[0].evidence["source"] == "verified_runtime_execution_event"


def test_verified_fit_including_holdout_and_training_is_confirmed() -> None:
    findings, coverage = _audit(_evidence(_events(fit_partition="train,validation")))

    assert coverage.status == CheckStatus.FINDINGS
    assert len(findings) == 1
    assert findings[0].status == "confirmed"
    assert findings[0].evidence["fit_partition"] == "train,validation"


def test_unpaired_holdout_fit_is_incomplete_not_confirmed() -> None:
    events = tuple(item for item in _events(fit_partition="test") if item.sequence != 2)

    findings, coverage = _audit(_evidence(events))

    assert findings == []
    assert coverage.status == CheckStatus.INCOMPLETE
    assert "unpaired" in str(coverage.reason)


def test_unrecognized_fit_partition_is_incomplete_not_confirmed() -> None:
    findings, coverage = _audit(_evidence(_events(fit_partition="unknown")))

    assert findings == []
    assert coverage.status == CheckStatus.INCOMPLETE
    assert "unrecognized" in str(coverage.reason)


def test_confirmed_violation_survives_other_incomplete_coverage() -> None:
    events = tuple(
        item
        for item in _events(fit_partition="test")
        if item.event_type != "evaluation_completed"
    )

    findings, coverage = _audit(_evidence(events))

    assert len(findings) == 1
    assert findings[0].evidence["fit_partition"] == "test"
    assert coverage.status == CheckStatus.INCOMPLETE
    assert "evaluation" in str(coverage.reason)


def test_missing_fit_completion_never_passes() -> None:
    events = tuple(item for item in _events() if item.sequence != 2)

    findings, coverage = _audit(_evidence(events))

    assert findings == []
    assert coverage.status == CheckStatus.INCOMPLETE
    assert "unpaired" in str(coverage.reason)


def test_unmatched_approved_predictor_configuration_is_incomplete() -> None:
    evidence = _evidence(_events())
    evidence = VerifiedPipelineEvidence(
        backend=evidence.backend,
        execution_identity=evidence.execution_identity,
        predictor_columns=(),
        events=evidence.events,
        predictor_binding_verified=False,
    )

    _, coverage = _audit(evidence)

    assert coverage.status == CheckStatus.INCOMPLETE
    assert "could not be matched" in str(coverage.reason)
