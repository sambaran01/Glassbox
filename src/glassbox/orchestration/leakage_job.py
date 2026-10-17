"""Watched worker subprocess for registered, project-scoped leakage scans."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from glassbox.leakage.models import ScanLimits, canonical_bytes
from glassbox.leakage.scan import scan_leakage
from glassbox.orchestration.leakage_artifacts import (
    publish_scan_artifact,
    verify_scan_artifact,
)
from glassbox.orchestration.metadata.models import ProjectPlanHead
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.plans.schema import load_plan, plan_identity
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
    limits: ScanLimits = Field(default_factory=ScanLimits)

    @model_validator(mode="after")
    def consistent_plan_binding(self) -> LeakageScanPayload:
        if (self.plan_job_id is None) != (self.plan_identity is None):
            raise ValueError("plan job ID and identity must be supplied together")
        if len(self.excluded_predictors) != len(set(self.excluded_predictors)):
            raise ValueError("excluded predictors must be unique")
        if self.target in self.excluded_predictors:
            raise ValueError("target cannot be excluded")
        return self

    def request_identity(self) -> str:
        return hashlib.sha256(canonical_bytes(self.model_dump(mode="json"))).hexdigest()


def validate_registered_scan(
    home: Path, payload: LeakageScanPayload
) -> tuple[Path, str | None]:
    """Recheck project, dataset, and optional plan against durable metadata."""
    with SQLiteMetadataStore(home / "glassbox.db") as metadata:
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
    with SQLiteMetadataStore(home / "glassbox.db") as metadata:
        with Session(metadata.engine) as session:
            selected = session.get(ProjectPlanHead, payload.project_id)
            if selected is not None and (
                selected.source_plan_id != payload.plan_job_id
                or selected.plan_identity != identity
            ):
                raise ValueError("project selected plan changed before scan execution")
    return path, identity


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
