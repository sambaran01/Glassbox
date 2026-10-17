"""Project plan selection helpers for the leakage review workspace."""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from glassbox.orchestration.jobs import JobQueue, JobStatus
from glassbox.orchestration.metadata.models import (
    LeakageDecisionRecord,
    ProjectPlanHead,
)
from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.plans.schema import PlanDocument, load_plan, plan_identity

_PLAN_ID = re.compile(r"^[0-9a-f]{32}$")
_PLAN_IDENTITY = re.compile(r"^[0-9a-f]{64}$")


class StaleProjectPlanError(ValueError):
    """The selected plan changed since the caller last read the project."""


def current_project_plan(
    metadata: SQLAlchemyMetadataStore, project_id: str
) -> dict[str, str | None] | None:
    """Return the selected immutable plan identity, if one is selected."""
    with Session(metadata.engine) as session:
        head = session.get(ProjectPlanHead, project_id)
        if head is None:
            return None
        return {
            "plan_id": head.source_plan_id,
            "plan_identity": head.plan_identity,
            "revision_id": head.revision_id,
        }


def _registered_plan_owner(
    metadata: SQLAlchemyMetadataStore,
    jobs: JobQueue,
    *,
    project_id: str,
    plan_id: str,
    plan_path: Path,
    dataset_fingerprint: str,
) -> str | None:
    job = jobs.get(plan_id)
    if job is not None and job.kind == "plan" and job.status == JobStatus.SUCCEEDED:
        prefix = job.payload.get("dataset_prefix")
        if isinstance(prefix, str) and dataset_fingerprint.startswith(prefix.lower()):
            return None

    expected_path = str(plan_path.resolve())
    with Session(metadata.engine) as session:
        records = session.scalars(
            select(LeakageDecisionRecord).where(
                LeakageDecisionRecord.project_id == project_id,
                LeakageDecisionRecord.proposed_plan_path == expected_path,
            )
        ).all()
    for record in records:
        if record.proposed_plan_identity and plan_id == record.id[:32]:
            return record.id
    raise ValueError("plan is not a registered plan for this project dataset")


def validate_project_plan(
    *,
    home: Path,
    metadata: SQLAlchemyMetadataStore,
    jobs: JobQueue,
    project_id: str,
    plan_id: str,
    expected_identity: str | None = None,
) -> tuple[PlanDocument, str, str | None]:
    """Resolve a plan from trusted job/revision records and bind its identities."""
    if _PLAN_ID.fullmatch(plan_id) is None:
        raise ValueError("invalid plan identity")
    if (
        expected_identity is not None
        and _PLAN_IDENTITY.fullmatch(expected_identity) is None
    ):
        raise ValueError("invalid plan fingerprint")
    project = metadata.get_project(project_id)
    if project is None:
        raise KeyError("project not found")
    plan_path = home / "plans" / f"{plan_id}.yaml"
    if plan_path.is_symlink() or not plan_path.is_file():
        raise ValueError("plan artifact is unavailable")
    owner_revision = _registered_plan_owner(
        metadata,
        jobs,
        project_id=project_id,
        plan_id=plan_id,
        plan_path=plan_path,
        dataset_fingerprint=str(project["dataset_hash"]),
    )
    plan = load_plan(plan_path)
    identity = plan_identity(plan)
    if expected_identity is not None and identity != expected_identity:
        raise StaleProjectPlanError("plan identity changed; refresh the plan list")
    if (
        plan.dataset.fingerprint != project["dataset_hash"]
        or plan.dataset.schema_fingerprint != project["schema_hash"]
    ):
        raise ValueError("plan dataset identity does not match this project")
    configs = tuple(plan.configurations.values())
    if not configs or project.get("target") is None:
        raise ValueError("select a project target before selecting a plan")
    targets = {config.problem.target for config in configs}
    tasks = {config.problem.task for config in configs}
    if targets != {project["target"]} or len(tasks) != 1:
        raise ValueError("plan target or task does not match this project")
    return plan, identity, owner_revision


def select_project_plan(
    *,
    home: Path,
    metadata: SQLAlchemyMetadataStore,
    jobs: JobQueue,
    project_id: str,
    plan_id: str,
    plan_identity_value: str,
    expected_current_identity: str | None,
) -> dict[str, str | None]:
    """Select a validated project plan using a transactional compare-and-swap."""
    plan, identity, revision_id = validate_project_plan(
        home=home,
        metadata=metadata,
        jobs=jobs,
        project_id=project_id,
        plan_id=plan_id,
        expected_identity=plan_identity_value,
    )
    del plan
    if (
        expected_current_identity is not None
        and _PLAN_IDENTITY.fullmatch(expected_current_identity) is None
    ):
        raise ValueError("invalid expected current plan identity")

    with metadata.engine.connect() as connection:
        metadata.begin_write(connection)
        try:
            metadata.lock_project(connection, project_id)
            with Session(bind=connection) as session:
                head = session.get(ProjectPlanHead, project_id)
            if head is not None and (
                head.source_plan_id == plan_id and head.plan_identity == identity
            ):
                connection.commit()
                return {
                    "plan_id": plan_id,
                    "plan_identity": identity,
                    "revision_id": head.revision_id,
                }
            current_identity = head.plan_identity if head is not None else None
            if current_identity != expected_current_identity:
                raise StaleProjectPlanError(
                    "project plan selection changed; reload before selecting"
                )
            if head is None:
                connection.execute(
                    insert(ProjectPlanHead).values(
                        project_id=project_id,
                        source_plan_id=plan_id,
                        plan_identity=identity,
                        revision_id=revision_id,
                    )
                )
            else:
                result = connection.execute(
                    update(ProjectPlanHead)
                    .where(
                        ProjectPlanHead.project_id == project_id,
                        ProjectPlanHead.plan_identity == current_identity,
                    )
                    .values(
                        source_plan_id=plan_id,
                        plan_identity=identity,
                        revision_id=revision_id,
                    )
                )
                if result.rowcount != 1:
                    raise StaleProjectPlanError(
                        "project plan selection changed concurrently"
                    )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    return {
        "plan_id": plan_id,
        "plan_identity": identity,
        "revision_id": revision_id,
    }
