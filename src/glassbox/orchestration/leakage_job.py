"""Watched worker subprocess for registered, project-scoped leakage scans."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from glassbox.core.settings import Settings
from glassbox.leakage.models import ScanLimits, canonical_bytes
from glassbox.leakage.pipeline import VerifiedPipelineEvidence
from glassbox.leakage.scan import scan_leakage
from glassbox.leakage.scan_models import PartitionAssignment
from glassbox.orchestration.jobs import Job, JobQueue, JobStatus
from glassbox.orchestration.leakage_artifacts import (
    publish_scan_artifact,
    verify_scan_artifact,
)
from glassbox.orchestration.metadata.factory import open_metadata_store_for_home
from glassbox.orchestration.metadata.models import ProjectPlanHead
from glassbox.orchestration.queue_factory import open_job_queue
from glassbox.plans.schema import PlanDocument, load_plan, plan_identity
from glassbox.provenance.artifacts import (
    MappedPartitionLabels,
    verify_execution_provenance,
)
from glassbox.provenance.models import ExecutionEvent, ExecutionProvenanceManifest
from glassbox.storage.local import LocalDatasetStorage

_HEX32 = re.compile(r"^[0-9a-f]{32}$")


class LeakageScanPayload(BaseModel):
    """Immutable job input; never contains a caller-supplied filesystem path."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    project_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: str = Field(min_length=1, max_length=256)
    task: Literal["regression", "binary_classification", "multiclass_classification"]
    excluded_predictors: tuple[str, ...] = Field(default=(), max_length=128)
    plan_job_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    plan_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    training_job_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    limits: ScanLimits = Field(default_factory=ScanLimits)

    @model_validator(mode="after")
    def consistent_plan_binding(self) -> LeakageScanPayload:
        if (self.plan_job_id is None) != (self.plan_identity is None):
            raise ValueError("plan job ID and identity must be supplied together")
        if self.training_job_id is not None and self.plan_job_id is None:
            raise ValueError("authenticated training evidence requires a bound plan")
        if len(self.excluded_predictors) != len(set(self.excluded_predictors)):
            raise ValueError("excluded predictors must be unique")
        if self.target in self.excluded_predictors:
            raise ValueError("target cannot be excluded")
        return self

    def request_identity(self) -> str:
        return hashlib.sha256(
            canonical_bytes(self.model_dump(mode="json", exclude_none=True))
        ).hexdigest()


def validate_registered_scan(
    home: Path, payload: LeakageScanPayload
) -> tuple[Path, str | None]:
    """Recheck project, dataset, and optional plan against durable metadata."""
    with open_metadata_store_for_home(home) as metadata:
        project = metadata.get_project(payload.project_id)
        version = metadata.get_dataset_version(payload.dataset_fingerprint)
    if project is None or version is None:
        raise ValueError("project or registered dataset is unavailable")
    if (
        project.get("dataset_hash") != payload.dataset_fingerprint
        or project.get("target") != payload.target
        or version.get("schema_hash") != payload.schema_fingerprint
        or project.get("dataset_version_id") != version.get("id")
    ):
        raise ValueError("project, target, or dataset identity changed")
    dataset_directory = LocalDatasetStorage(home).dataset_path(
        payload.dataset_fingerprint
    )
    path = dataset_directory / "data.parquet"
    if dataset_directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("registered dataset file is unavailable")
    if payload.plan_job_id is None:
        return path, None
    plan_path = home / "plans" / f"{payload.plan_job_id}.yaml"
    if plan_path.is_symlink() or not plan_path.is_file():
        raise ValueError("bound plan is unavailable")
    plan = load_plan(plan_path)
    identity = plan_identity(plan)
    if (
        identity != payload.plan_identity
        or plan.dataset.fingerprint != payload.dataset_fingerprint
        or plan.dataset.schema_fingerprint != payload.schema_fingerprint
        or any(
            config.problem.target != payload.target
            or config.problem.task != payload.task
            for config in plan.configurations.values()
        )
    ):
        raise ValueError("bound plan identity or configuration changed")
    with open_metadata_store_for_home(home) as metadata:
        with Session(metadata.engine) as session:
            selected = session.get(ProjectPlanHead, payload.project_id)
            if selected is not None and (
                selected.source_plan_id != payload.plan_job_id
                or selected.plan_identity != identity
            ):
                raise ValueError("project selected plan changed before scan execution")
    return path, identity


@dataclass(frozen=True)
class VerifiedTrainingExecution:
    manifest: ExecutionProvenanceManifest
    events: tuple[ExecutionEvent, ...]
    package_manifest_sha256: str
    package_root: Path


def _trusted_package_path(value: object, home: Path) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("training result does not reference a package")
    root = home.absolute()
    candidate = Path(value).expanduser().absolute()
    if not candidate.is_relative_to(root):
        raise ValueError("training package is outside GLASSBOX_HOME")
    current = candidate
    while current != root:
        if current.is_symlink():
            raise ValueError("training package path traverses a symlink")
        current = current.parent
    if root.is_symlink() or candidate.is_symlink() or not candidate.is_dir():
        raise ValueError("training package directory is unavailable")
    resolved_root = root.resolve(strict=True)
    resolved_candidate = candidate.resolve(strict=True)
    if not resolved_candidate.is_relative_to(resolved_root):
        raise ValueError("training package resolved outside GLASSBOX_HOME")
    return resolved_candidate


def verify_selected_training_execution(
    home: Path, payload: LeakageScanPayload, queue: JobQueue | None = None
) -> VerifiedTrainingExecution:
    """Resolve a successful run by durable job ID and verify its package evidence."""
    if payload.training_job_id is None or payload.plan_job_id is None:
        raise ValueError("training run and selected plan are required")
    if queue is None:
        with open_job_queue(Settings(home=home)) as handle:
            job = handle.queue.get(payload.training_job_id)
    else:
        job = queue.get(payload.training_job_id)
    return verify_training_job_execution(home, payload, job)


def verify_training_job_execution(
    home: Path, payload: LeakageScanPayload, job: Job | None
) -> VerifiedTrainingExecution:
    """Verify an already-resolved durable job without trusting caller paths."""
    if payload.training_job_id is None or payload.plan_job_id is None:
        raise ValueError("training run and selected plan are required")
    if (
        job is None
        or job.id != payload.training_job_id
        or job.kind != "training"
        or job.status is not JobStatus.SUCCEEDED
        or job.result is None
    ):
        raise ValueError("selected training job is not a successful run")
    raw_plan_path = job.payload.get("plan_path")
    if not isinstance(raw_plan_path, str):
        raise ValueError("training job has no plan binding")
    expected_plan_path = home / "plans" / f"{payload.plan_job_id}.yaml"
    if expected_plan_path.is_symlink() or not expected_plan_path.is_file():
        raise ValueError("selected plan is unavailable")
    expected_plan_path = expected_plan_path.resolve(strict=True)
    source_plan_path = Path(raw_plan_path).expanduser()
    if source_plan_path.is_symlink() or not source_plan_path.is_file():
        raise ValueError("training job plan binding is unavailable")
    if source_plan_path.resolve(strict=True) != expected_plan_path:
        raise ValueError("training job belongs to another plan revision")
    package_hash = job.result.get("package_manifest_sha256")
    if (
        not isinstance(package_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", package_hash) is None
    ):
        raise ValueError("training job has no trusted package manifest identity")
    if job.result.get("training_job_id") != job.id:
        raise ValueError("training job result identity is invalid")
    package_root = _trusted_package_path(job.result.get("package_path"), home)
    manifest, events = verify_execution_provenance(
        package_root,
        trusted_training_job_id=job.id,
        trusted_package_manifest_sha256=package_hash,
        expected_dataset_fingerprint=payload.dataset_fingerprint,
        expected_schema_fingerprint=payload.schema_fingerprint,
        expected_plan_identity=payload.plan_identity,
    )
    return VerifiedTrainingExecution(
        manifest=manifest,
        events=events,
        package_manifest_sha256=package_hash,
        package_root=package_root,
    )


def _plan_split_context(
    plan: PlanDocument, execution: VerifiedTrainingExecution
) -> tuple[str | None, str | None, str | None]:
    reference = execution.manifest.split
    configs = tuple(plan.configurations.values())
    split_signatures = {
        canonical_bytes(config.split.model_dump(mode="json")) for config in configs
    }
    if len(split_signatures) != 1:
        return None, None, None
    split = configs[0].split
    if split.strategy != reference.split_strategy:
        raise ValueError("authenticated split strategy differs from the bound plan")
    return split.strategy, split.timestamp_column, split.group_column


def _verified_pipeline_evidence(
    plan: PlanDocument, execution: VerifiedTrainingExecution
) -> VerifiedPipelineEvidence:
    model_names = {
        event.operation_id.removeprefix("model:")
        for event in execution.events
        if event.event_type == "model_fit_started"
        and event.operation_id.startswith("model:")
    }
    if len(model_names) != 1:
        predictors: tuple[str, ...] = ()
        predictor_binding_verified = False
    else:
        selected = plan.configurations.get(next(iter(model_names)))
        predictors = (
            tuple(selected.preprocessing.included_columns)
            if selected is not None
            else ()
        )
        predictor_binding_verified = selected is not None
    return VerifiedPipelineEvidence(
        backend=execution.manifest.generator_backend,
        execution_identity=execution.manifest.training_run_id,
        predictor_columns=predictors,
        events=execution.events,
        predictor_binding_verified=predictor_binding_verified,
    )


def run_leakage_job(home: Path, job_id: str, payload: LeakageScanPayload) -> Path:
    if _HEX32.fullmatch(job_id) is None:
        raise ValueError("invalid job identity")
    path, bound_plan_identity = validate_registered_scan(home, payload)
    request_identity = payload.request_identity()
    try:
        _, provenance = verify_scan_artifact(
            home,
            job_id,
            expected_project_id=payload.project_id,
            expected_dataset_fingerprint=payload.dataset_fingerprint,
        )
    except ValueError:
        pass
    else:
        if provenance.get("request_identity") != request_identity:
            raise ValueError("published scan does not match this job request")
        return home / "leakage" / job_id
    print(
        json.dumps(
            {
                "stage": "scanning_registered_dataset",
                "message": "Scanning the registered Parquet version",
            }
        ),
        flush=True,
    )
    split: PartitionAssignment | None = None
    pipeline_evidence: VerifiedPipelineEvidence | None = None
    execution_provenance: dict[str, object] = {
        "status": "unsupported",
        "training_job_id": None,
        "reason": "no training execution was selected for this scan",
    }
    if payload.training_job_id is not None:
        if payload.plan_job_id is None:
            raise ValueError("training execution requires the selected plan")
        bound_plan_path = home / "plans" / f"{payload.plan_job_id}.yaml"
        plan = load_plan(bound_plan_path)
        if plan_identity(plan) != payload.plan_identity:
            raise ValueError("selected plan changed before provenance verification")
        execution = verify_selected_training_execution(home, payload)
        strategy, timestamp_column, entity_column = _plan_split_context(plan, execution)
        assignments_path = execution.package_root / execution.manifest.split.path
        with MappedPartitionLabels(
            assignments_path, expected_rows=execution.manifest.split.row_count
        ) as labels:
            split = PartitionAssignment(
                split_identity=execution.manifest.split.split_identity,
                labels=labels,
                strategy=strategy,
                timestamp_column=timestamp_column,
                entity_column=entity_column,
            )
            pipeline_evidence = _verified_pipeline_evidence(plan, execution)
            print(
                json.dumps(
                    {
                        "stage": "using_verified_training_provenance",
                        "message": "Verified training split and execution events",
                    }
                ),
                flush=True,
            )
            scan = scan_leakage(
                path,
                target=payload.target,
                task=payload.task,
                dataset_fingerprint=payload.dataset_fingerprint,
                schema_fingerprint=payload.schema_fingerprint,
                excluded_predictors=payload.excluded_predictors,
                limits=payload.limits,
                split=split,
                pipeline_evidence=pipeline_evidence,
            )
        execution_provenance = {
            "status": "verified_execution",
            "training_job_id": payload.training_job_id,
            "training_run_id": execution.manifest.training_run_id,
            "package_manifest_sha256": execution.package_manifest_sha256,
            "generator_backend": execution.manifest.generator_backend,
            "split_identity": execution.manifest.split.split_identity,
            "split_artifact_sha256": execution.manifest.split.sha256,
            "pipeline_events_sha256": execution.manifest.events_sha256,
            "pipeline_event_count": execution.manifest.event_count,
        }
    else:
        scan = scan_leakage(
            path,
            target=payload.target,
            task=payload.task,
            dataset_fingerprint=payload.dataset_fingerprint,
            schema_fingerprint=payload.schema_fingerprint,
            excluded_predictors=payload.excluded_predictors,
            limits=payload.limits,
            split=None,
            pipeline_evidence=None,
        )
    print(
        json.dumps(
            {
                "stage": "publishing_verified_evidence",
                "message": "Publishing checked scan evidence",
            }
        ),
        flush=True,
    )
    return publish_scan_artifact(
        home,
        job_id,
        project_id=payload.project_id,
        scan=scan,
        request_identity=request_identity,
        plan_identity=bound_plan_identity,
        execution_provenance=execution_provenance,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--payload", type=Path, required=True)
    args = parser.parse_args()
    payload = LeakageScanPayload.model_validate_json(args.payload.read_bytes())
    print(
        json.dumps(
            {
                "stage": "validating_registered_dataset",
                "message": "Checking project and dataset identities",
            }
        ),
        flush=True,
    )
    run_leakage_job(args.home, args.job_id, payload)


if __name__ == "__main__":
    main()
