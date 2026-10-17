"""Verified leakage review and transactionally indexed plan corrections."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from glassbox.leakage.models import LeakageFinding, canonical_bytes
from glassbox.leakage.scan_models import CheckStatus
from glassbox.orchestration.jobs import JobQueue, JobStatus
from glassbox.orchestration.leakage_artifacts import verify_scan_artifact
from glassbox.orchestration.leakage_job import LeakageScanPayload
from glassbox.orchestration.metadata.models import (
    DatasetVersion,
    LeakageDecisionRecord,
    LedgerRecord,
    Project,
    ProjectPlanHead,
    Run,
)
from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.plans.schema import (
    PlanDecision,
    PlanDocument,
    executable_plan_diff,
    load_plan,
    plan_identity,
    propose_feature_exclusions,
    save_plan,
    validate_approved_plan,
)

DecisionType = Literal["exclude_features", "dismiss", "acknowledge", "expected"]


class LeakageDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    project_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    scan_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    finding_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    base_plan_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    base_plan_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: DecisionType
    selected_columns: tuple[str, ...] = Field(default=(), max_length=128)
    reason: str | None = Field(default=None, max_length=4000)
    idempotency_key: str = Field(min_length=1, max_length=160)

    @model_validator(mode="after")
    def validate_selection(self) -> LeakageDecisionRequest:
        if self.decision == "exclude_features":
            if not self.selected_columns or len(self.selected_columns) != len(
                set(self.selected_columns)
            ):
                raise ValueError("feature exclusions must be nonempty and unique")
        elif self.selected_columns:
            raise ValueError("only an exclusion decision may select features")
        if self.reason is not None and not self.reason.strip():
            raise ValueError("reason cannot be blank")
        return self


class LeakageDecisionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    decision_id: str
    project_id: str
    dataset_fingerprint: str
    scan_id: str
    finding_id: str
    artifact_manifest_sha256: str
    decision: DecisionType
    selected_columns: tuple[str, ...]
    reason: str | None
    base_plan_identity: str
    proposed_plan_identity: str | None
    proposed_plan_path: str | None
    added_exclusions: tuple[str, ...]
    removed_predictors: tuple[str, ...]
    plan_changes: tuple[dict[str, Any], ...]
    ledger_run_id: str
    ledger_sequence: int
    requires_approval: bool
    created_at: datetime


class LeakageRevisionState(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: str
    plan_identity: str
    approval_status: Literal["pending", "approved"]
    approval_identity: str | None
    approval_ledger_run_id: str | None
    approval_ledger_sequence: int | None


class LeakagePlanPreview(BaseModel):
    """Validated, non-persisted preview of an explicit feature exclusion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    project_id: str
    scan_id: str
    finding_id: str
    base_plan_identity: str
    proposed_plan_identity: str
    selected_columns: tuple[str, ...]
    changes: tuple[dict[str, Any], ...]
    requires_approval: Literal[True] = True


class StaleLeakageScanError(ValueError):
    """The project, scan, or plan head changed since evidence was recorded."""


def _request_hash(request: LeakageDecisionRequest) -> str:
    content = request.model_dump(mode="json", exclude={"idempotency_key"})
    return hashlib.sha256(canonical_bytes(content)).hexdigest()


def _result(row: LeakageDecisionRecord) -> LeakageDecisionResult:
    columns = tuple(json.loads(row.selected_columns_json))
    return LeakageDecisionResult(
        schema_version=cast(Literal[1], row.schema_version),
        decision_id=row.id,
        project_id=row.project_id,
        dataset_fingerprint=row.dataset_fingerprint,
        scan_id=row.scan_id,
        finding_id=row.finding_id,
        artifact_manifest_sha256=row.artifact_manifest_sha256,
        decision=cast(DecisionType, row.decision_type),
        selected_columns=columns,
        reason=row.reason,
        base_plan_identity=row.base_plan_identity,
        proposed_plan_identity=row.proposed_plan_identity,
        proposed_plan_path=row.proposed_plan_path,
        added_exclusions=columns if row.decision_type == "exclude_features" else (),
        removed_predictors=columns if row.decision_type == "exclude_features" else (),
        plan_changes=tuple(json.loads(row.plan_diff_json or "[]")),
        ledger_run_id=row.ledger_run_id,
        ledger_sequence=row.ledger_sequence,
        requires_approval=row.proposed_plan_identity is not None,
        created_at=row.created_at.replace(tzinfo=UTC)
        if row.created_at.tzinfo is None
        else row.created_at,
    )


def list_leakage_decisions(
    metadata: SQLAlchemyMetadataStore, project_id: str, *, limit: int = 100
) -> list[LeakageDecisionResult]:
    """Read bounded append-only decision history for one project."""
    if re.fullmatch(r"[0-9a-f]{32}", project_id) is None or not 1 <= limit <= 1000:
        raise ValueError("invalid project identity or decision limit")
    with Session(metadata.engine) as session:
        rows = session.scalars(
            select(LeakageDecisionRecord)
            .where(LeakageDecisionRecord.project_id == project_id)
            .order_by(LeakageDecisionRecord.created_at, LeakageDecisionRecord.id)
            .limit(limit)
        ).all()
        return [_result(row) for row in rows]


def preview_leakage_plan_revision(
    *,
    home: Path,
    jobs: JobQueue,
    metadata: SQLAlchemyMetadataStore,
    request: LeakageDecisionRequest,
) -> LeakagePlanPreview:
    """Verify evidence and current project state, then compute a pure plan diff."""
    if request.decision != "exclude_features":
        raise ValueError("a plan preview requires an exclusion decision")
    payload, finding, base, _, base_file_hash = _verified_context(home, jobs, request)
    proposed = propose_feature_exclusions(
        base,
        request.selected_columns,
        reason=request.reason or f"Reviewed leakage finding {finding.finding_id}",
    )
    proposed_identity = plan_identity(proposed)
    with metadata.engine.connect() as connection:
        with Session(bind=connection) as session:
            head = session.get(ProjectPlanHead, request.project_id)
        if head is not None and (
            head.source_plan_id != request.base_plan_id
            or head.plan_identity != request.base_plan_identity
        ):
            raise StaleLeakageScanError(
                "a newer plan revision exists; refresh the scan"
            )
        _check_project(connection, request, payload)
    base_path = home / "plans" / f"{request.base_plan_id}.yaml"
    if hashlib.sha256(base_path.read_bytes()).hexdigest() != base_file_hash:
        raise StaleLeakageScanError("bound plan changed during preview")
    return LeakagePlanPreview(
        project_id=request.project_id,
        scan_id=request.scan_id,
        finding_id=finding.finding_id,
        base_plan_identity=request.base_plan_identity,
        proposed_plan_identity=proposed_identity,
        selected_columns=request.selected_columns,
        changes=tuple(executable_plan_diff(base, proposed)),
    )


def leakage_revision_state(
    home: Path, decision: LeakageDecisionResult
) -> LeakageRevisionState:
    """Read later approval from the existing plan artifact, without editing history."""
    if decision.proposed_plan_identity is None:
        raise ValueError("decision did not propose a plan revision")
    expected = home.resolve() / "plans" / f"{decision.decision_id[:32]}.yaml"
    if decision.proposed_plan_path != str(expected) or expected.is_symlink():
        raise ValueError("proposed plan path is invalid")
    plan = load_plan(expected)
    if plan_identity(plan) != decision.proposed_plan_identity:
        raise ValueError("proposed plan identity changed")
    if plan.approval.status == "approved":
        validate_approved_plan(plan)
    return LeakageRevisionState(
        decision_id=decision.decision_id,
        plan_identity=decision.proposed_plan_identity,
        approval_status=plan.approval.status,
        approval_identity=plan.approval.approval_identity,
        approval_ledger_run_id=plan.approval.ledger_run_id,
        approval_ledger_sequence=plan.approval.ledger_sequence,
    )


def _verified_context(
    home: Path, jobs: JobQueue, request: LeakageDecisionRequest
) -> tuple[LeakageScanPayload, LeakageFinding, PlanDocument, str, str]:
    job = jobs.get(request.scan_id)
    if job is None or job.kind != "leakage_scan" or job.status != JobStatus.SUCCEEDED:
        raise ValueError("completed leakage scan job is required")
    payload = LeakageScanPayload.model_validate(job.payload)
    if payload.project_id != request.project_id:
        raise ValueError("scan belongs to another project")
    if (
        payload.plan_job_id != request.base_plan_id
        or payload.plan_identity != request.base_plan_identity
    ):
        raise StaleLeakageScanError("scan was not bound to the reviewed plan")
    manifest_hash = (job.result or {}).get("artifact_manifest_sha256")
    if not isinstance(manifest_hash, str) or len(manifest_hash) != 64:
        raise ValueError("completed scan lacks a verified manifest identity")
    scan, provenance = verify_scan_artifact(
        home,
        request.scan_id,
        expected_project_id=request.project_id,
        expected_dataset_fingerprint=payload.dataset_fingerprint,
        expected_manifest_sha256=manifest_hash,
    )
    if (
        provenance.get("request_identity") != payload.request_identity()
        or provenance.get("plan_identity") != request.base_plan_identity
        or scan.schema_fingerprint != payload.schema_fingerprint
        or scan.target != payload.target
        or scan.task != payload.task
    ):
        raise ValueError("scan provenance does not match its completed job")
    finding = next(
        (item for item in scan.findings if item.finding_id == request.finding_id), None
    )
    if finding is None:
        raise ValueError("finding does not exist in verified scan artifact")
    if (
        finding.dataset_fingerprint != scan.dataset_fingerprint
        or finding.schema_fingerprint != scan.schema_fingerprint
        or finding.target != scan.target
        or finding.task != scan.task
    ):
        raise ValueError("finding provenance does not match scan")
    if not any(
        item.detector == finding.detector
        and item.detector_version == finding.detector_version
        and item.status in {CheckStatus.FINDINGS, CheckStatus.INCOMPLETE}
        for item in scan.coverage
    ):
        raise ValueError("finding lacks matching detector coverage")
    plan_path = home / "plans" / f"{request.base_plan_id}.yaml"
    if plan_path.is_symlink() or not plan_path.is_file():
        raise ValueError("bound plan file is unavailable")
    plan = load_plan(plan_path)
    if plan_identity(plan) != request.base_plan_identity:
        raise StaleLeakageScanError("bound plan identity changed")
    if (
        plan.dataset.fingerprint != scan.dataset_fingerprint
        or plan.dataset.schema_fingerprint != scan.schema_fingerprint
        or any(
            config.problem.target != scan.target or config.problem.task != scan.task
            for config in plan.configurations.values()
        )
    ):
        raise StaleLeakageScanError("plan dataset, target, or task changed")
    active = {
        column
        for config in plan.configurations.values()
        for column in config.preprocessing.included_columns
    }
    expected_excluded = set(plan.dataset.columns) - active - {scan.target}
    if set(payload.excluded_predictors) != expected_excluded:
        raise StaleLeakageScanError("scan predictor set does not match bound plan")
    if request.decision == "exclude_features":
        selected = set(request.selected_columns)
        if scan.target in selected or selected - active:
            raise ValueError("selected columns must be active predictors, not target")
        if selected - set(finding.columns):
            raise ValueError("selected columns are not involved in the finding")
    return (
        payload,
        finding,
        plan,
        manifest_hash,
        hashlib.sha256(plan_path.read_bytes()).hexdigest(),
    )


def _check_project(
    connection: Connection, request: LeakageDecisionRequest, payload: LeakageScanPayload
) -> str:
    record = connection.execute(
        select(Project.dataset_version_id, Project.target, DatasetVersion.dataset_hash)
        .join(DatasetVersion, Project.dataset_version_id == DatasetVersion.id)
        .where(Project.id == request.project_id)
    ).one_or_none()
    if record is None or record.target != payload.target:
        raise StaleLeakageScanError("project target changed or project is unavailable")
    if record.dataset_hash != payload.dataset_fingerprint:
        raise StaleLeakageScanError("project dataset changed")
    return str(record.dataset_version_id)


def _append_review_ledger(
    connection: Connection,
    *,
    request: LeakageDecisionRequest,
    finding: LeakageFinding,
    decision_id: str,
    dataset_version_id: str,
    manifest_hash: str,
    proposed_identity: str | None,
) -> int:
    existing_run = connection.execute(
        select(Run.kind, Run.dataset_version_id).where(Run.id == request.scan_id)
    ).one_or_none()
    if existing_run is not None and (
        existing_run.kind != "leakage_review"
        or existing_run.dataset_version_id != dataset_version_id
    ):
        raise ValueError("ledger run identity conflicts with existing run")
    if existing_run is None:
        connection.execute(
            insert(Run).values(
                id=request.scan_id,
                kind="leakage_review",
                dataset_version_id=dataset_version_id,
                status="succeeded",
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
                code_version="leakage-decision-v1",
            )
        )
    elif connection.dialect.name == "postgresql":
        connection.execute(
            select(Run.id).where(Run.id == request.scan_id).with_for_update()
        ).scalar_one()
    sequence = (
        int(
            connection.execute(
                select(func.max(LedgerRecord.seq)).where(
                    LedgerRecord.run_id == request.scan_id
                )
            ).scalar_one()
            or 0
        )
        + 1
    )
    evidence = {
        "decision_id": decision_id,
        "finding_id": finding.finding_id,
        "detector": finding.detector,
        "detector_version": finding.detector_version,
        "evidence_status": finding.status.value,
        "severity": finding.severity.value,
        "columns": list(finding.columns),
        "rows_checked": finding.rows_checked,
        "verification_scope": finding.verification_scope.value,
        "finding_evidence": finding.evidence,
        "explanation": finding.explanation,
        "limitations": list(finding.limitations),
        "recommended_actions": list(finding.suggested_actions),
        "scan_id": request.scan_id,
        "artifact_manifest_sha256": manifest_hash,
        "base_plan_identity": request.base_plan_identity,
        "proposed_plan_identity": proposed_identity,
        "selected_columns": list(request.selected_columns),
        "reason": request.reason,
    }
    connection.execute(
        insert(LedgerRecord).values(
            run_id=request.scan_id,
            seq=sequence,
            stage="leakage_review",
            subject=finding.finding_id,
            decision=request.decision,
            reasons_json=json.dumps([request.reason or request.decision]),
            evidence_json=json.dumps(evidence, ensure_ascii=False),
            confidence=1.0,
            alternatives_json=json.dumps(list(finding.suggested_actions)),
            overridable=True,
            overrides_seq=None,
            actor="user",
            reason_for_override=request.reason,
            timestamp=datetime.now(UTC),
        )
    )
    return sequence


def _publish_proposed_plan(
    plan: PlanDocument,
    path: Path,
    *,
    request: LeakageDecisionRequest,
    finding: LeakageFinding,
    decision_id: str,
    sequence: int,
) -> bool:
    decision = PlanDecision(
        decision_id=decision_id,
        ledger_run_id=request.scan_id,
        ledger_sequence=sequence,
        evidence_reference=f"leakage:{request.scan_id}:{finding.finding_id}",
        action="exclude_features",
        explanation=request.reason or "Reviewed leakage finding",
        evidence_summary={"finding_id": finding.finding_id},
        confidence=1.0,
        alternatives=list(finding.suggested_actions),
    )
    proposed = plan.model_copy(update={"decisions": [*plan.decisions, decision]})
    if path.exists():
        if load_plan(path).model_dump(mode="json") != proposed.model_dump(mode="json"):
            raise ValueError("orphaned revision file conflicts with request")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{decision_id}-", suffix=".yaml", dir=path.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary)
    temporary_path.unlink()
    try:
        save_plan(proposed, temporary_path)
        os.rename(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return True


def record_leakage_decision(
    *,
    home: Path,
    jobs: JobQueue,
    metadata: SQLAlchemyMetadataStore,
    request: LeakageDecisionRequest,
) -> LeakageDecisionResult:
    """Append a verified decision; exclusion also indexes a new pending plan."""
    payload, finding, base, manifest_hash, base_file_hash = _verified_context(
        home, jobs, request
    )
    request_hash = _request_hash(request)
    decision_id = hashlib.sha256(
        f"glassbox-leakage-decision-v1:{request.project_id}:{request.idempotency_key}".encode()
    ).hexdigest()
    proposed = (
        propose_feature_exclusions(
            base,
            request.selected_columns,
            reason=request.reason or f"Reviewed leakage finding {finding.finding_id}",
        )
        if request.decision == "exclude_features"
        else None
    )
    proposed_identity = plan_identity(proposed) if proposed is not None else None
    plan_changes = executable_plan_diff(base, proposed) if proposed is not None else []
    plan_path = (
        home / "plans" / f"{decision_id[:32]}.yaml" if proposed is not None else None
    )
    created_path = False
    with metadata.engine.connect() as connection:
        metadata.begin_write(connection)
        try:
            metadata.lock_project(connection, request.project_id)
            with Session(bind=connection) as session:
                existing = session.scalar(
                    select(LeakageDecisionRecord).where(
                        LeakageDecisionRecord.project_id == request.project_id,
                        LeakageDecisionRecord.idempotency_key
                        == request.idempotency_key,
                    )
                )
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ValueError("idempotency key belongs to a different request")
                connection.commit()
                return _result(existing)
            base_path = home / "plans" / f"{request.base_plan_id}.yaml"
            if hashlib.sha256(base_path.read_bytes()).hexdigest() != base_file_hash:
                raise StaleLeakageScanError("bound plan changed during review")
            dataset_version_id = _check_project(connection, request, payload)
            with Session(bind=connection) as session:
                head = session.scalar(
                    select(ProjectPlanHead).where(
                        ProjectPlanHead.project_id == request.project_id
                    )
                )
            if head is not None and (
                head.source_plan_id != request.base_plan_id
                or head.plan_identity != request.base_plan_identity
            ):
                raise StaleLeakageScanError("a newer plan revision exists; scan again")
            if head is None:
                connection.execute(
                    insert(ProjectPlanHead).values(
                        project_id=request.project_id,
                        source_plan_id=request.base_plan_id,
                        plan_identity=request.base_plan_identity,
                        revision_id=None,
                    )
                )
            sequence = _append_review_ledger(
                connection,
                request=request,
                finding=finding,
                decision_id=decision_id,
                dataset_version_id=dataset_version_id,
                manifest_hash=manifest_hash,
                proposed_identity=proposed_identity,
            )
            if proposed is not None and plan_path is not None:
                created_path = _publish_proposed_plan(
                    proposed,
                    plan_path,
                    request=request,
                    finding=finding,
                    decision_id=decision_id,
                    sequence=sequence,
                )
                connection.execute(
                    update(ProjectPlanHead)
                    .where(ProjectPlanHead.project_id == request.project_id)
                    .values(
                        source_plan_id=decision_id[:32],
                        plan_identity=proposed_identity,
                        revision_id=decision_id,
                    )
                )
            connection.execute(
                insert(LeakageDecisionRecord).values(
                    id=decision_id,
                    schema_version=1,
                    project_id=request.project_id,
                    idempotency_key=request.idempotency_key,
                    request_hash=request_hash,
                    scan_id=request.scan_id,
                    finding_id=finding.finding_id,
                    decision_type=request.decision,
                    dataset_fingerprint=payload.dataset_fingerprint,
                    artifact_manifest_sha256=manifest_hash,
                    base_plan_identity=request.base_plan_identity,
                    proposed_plan_identity=proposed_identity,
                    proposed_plan_path=str(plan_path) if plan_path else None,
                    plan_diff_json=json.dumps(plan_changes, ensure_ascii=False),
                    selected_columns_json=json.dumps(list(request.selected_columns)),
                    reason=request.reason,
                    ledger_run_id=request.scan_id,
                    ledger_sequence=sequence,
                    created_at=datetime.now(UTC),
                )
            )
            connection.commit()
        except Exception:
            connection.rollback()
            if created_path and plan_path is not None:
                plan_path.unlink(missing_ok=True)
            raise
    with Session(metadata.engine) as session:
        row = session.scalar(
            select(LeakageDecisionRecord).where(LeakageDecisionRecord.id == decision_id)
        )
        if row is None:
            raise RuntimeError("committed leakage decision is unavailable")
        return _result(row)
