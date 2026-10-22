"""Durable training-job anchors for execution provenance."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from sqlalchemy.orm import Session

from glassbox.core.settings import Settings
from glassbox.orchestration.artifact_trust import (
    build_trust_event,
)
from glassbox.orchestration.jobs import Job, JobQueue, JobStatus
from glassbox.orchestration.metadata.models import ProjectPlanHead
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.runner import RunnerResult
from glassbox.orchestration.worker import WorkerRuntime


def _worker(home: Path) -> WorkerRuntime:
    return WorkerRuntime(
        cast(JobQueue, object()),
        Settings(home=home),
    )


def _training_job(job_id: str) -> Job:
    now = datetime.now(UTC)
    return Job(
        id=job_id,
        kind="training",
        payload={},
        status=JobStatus.SUCCEEDED,
        created_at=now,
        updated_at=now,
        attempts=1,
        worker_id="worker-1",
        heartbeat_at=None,
        progress=None,
        result=None,
        failure_reason=None,
        error_message=None,
        cancel_requested=False,
    )


def _package(directory: Path) -> str:
    package = directory / "package"
    package.mkdir(parents=True)
    payload = b"generated training evidence"
    (package / "training.py").write_bytes(payload)
    manifest = {
        "manifest_schema_version": 1,
        "files": {
            "training.py": {
                "sha256": hashlib.sha256(payload).hexdigest(),
                "size_bytes": len(payload),
            }
        },
    }
    (package / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return str(package)


def test_training_result_binds_job_to_verified_package_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package_path = _package(tmp_path)
    job = _training_job("training-job-1")
    verified: dict[str, object] = {}

    def record_verification(package_root: Path, **bindings: object) -> tuple[()]:
        verified.update(bindings)
        return ()

    monkeypatch.setattr(
        "glassbox.provenance.artifacts.verify_execution_provenance",
        record_verification,
    )
    result = _worker(tmp_path / "home")._structured_result(
        job,
        RunnerResult(0, 1.25, 80.0, "", "", ()),
        {
            "package_path": package_path,
            "plan_identity": "a" * 64,
            "dataset_fingerprint": "b" * 64,
            "schema_fingerprint": "c" * 64,
        },
    )

    expected = hashlib.sha256(
        (Path(package_path) / "manifest.json").read_bytes()
    ).hexdigest()
    assert result["training_job_id"] == job.id
    assert result["package_manifest_sha256"] == expected
    assert verified["trusted_training_job_id"] == job.id
    assert verified["trusted_package_manifest_sha256"] == expected


def test_training_result_rejects_tampered_package(tmp_path: Path) -> None:
    package_path = Path(_package(tmp_path))
    (package_path / "training.py").write_text("changed", encoding="utf-8")

    with pytest.raises(ValueError, match="package verification failed"):
        _worker(tmp_path / "home")._structured_result(
            _training_job("training-job-2"),
            RunnerResult(0, 1.25, 80.0, "", "", ()),
            {
                "package_path": str(package_path),
                "plan_identity": "a" * 64,
                "dataset_fingerprint": "b" * 64,
                "schema_fingerprint": "c" * 64,
            },
        )


def test_new_training_job_rejects_integrity_valid_package_without_provenance(
    tmp_path: Path,
) -> None:
    package = tmp_path / "legacy-package"
    source = package / "source"
    metadata = package / "metadata"
    source.mkdir(parents=True)
    metadata.mkdir()
    training_source = source / "training.py"
    training_source.write_bytes(b"historical generated training source\n")
    dataset_document = {
        "dataset_hash": "b" * 64,
        "schema_hash": "c" * 64,
    }
    dataset_path = metadata / "dataset.json"
    dataset_path.write_text(json.dumps(dataset_document), encoding="utf-8")
    package_manifest = {
        "manifest_schema_version": 1,
        "files": {
            "source/training.py": {
                "sha256": hashlib.sha256(training_source.read_bytes()).hexdigest(),
                "size_bytes": training_source.stat().st_size,
            },
            "metadata/dataset.json": {
                "sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
                "size_bytes": dataset_path.stat().st_size,
            },
        },
    }
    (package / "manifest.json").write_text(
        json.dumps(package_manifest), encoding="utf-8"
    )
    job = _training_job("training-job-legacy")

    with pytest.raises(ValueError, match="provenance JSON artifact is unavailable"):
        _worker(tmp_path / "home")._structured_result(
            job,
            RunnerResult(0, 1.25, 80.0, "", "", ()),
            {
                "package_path": str(package),
                "plan_identity": "a" * 64,
                "dataset_fingerprint": "b" * 64,
                "schema_fingerprint": "c" * 64,
            },
        )


def test_verified_training_event_is_persisted_for_the_selected_project(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    _, version_id, _ = metadata.register_dataset(
        name="trust dataset",
        dataset_hash="b" * 64,
        schema_hash="c" * 64,
        source_sha256="d" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="registered://trust",
    )
    project = metadata.create_project(
        name="trust project", dataset_version_id=version_id
    )
    with Session(metadata.engine) as session, session.begin():
        session.add(
            ProjectPlanHead(
                project_id=str(project["id"]),
                source_plan_id="e" * 32,
                plan_identity="f" * 64,
                revision_id=None,
            )
        )
    metadata.close()
    job = _training_job("a" * 32)
    worker = _worker(home)

    worker._persist_artifact_trust(
        job,
        {
            "dataset_fingerprint": "b" * 64,
            "schema_fingerprint": "c" * 64,
            "plan_identity": "f" * 64,
            "package_manifest_sha256": "9" * 64,
        },
    )
    worker._persist_artifact_trust(
        job,
        {
            "dataset_fingerprint": "b" * 64,
            "schema_fingerprint": "c" * 64,
            "plan_identity": "f" * 64,
            "package_manifest_sha256": "9" * 64,
        },
    )

    reopened = SQLiteMetadataStore(home / "glassbox.db")
    events = reopened.list_artifact_trust_events(training_job_id=job.id)
    reopened.close()
    assert len(events) == 1
    assert events[0]["status"] == "Verified"
    assert events[0]["project_id"] == project["id"]
    assert events[0]["evidence"]["execution_provenance_verified"] is True


def test_approved_selected_plan_supersedes_verified_artifact(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    _, version_id, _ = metadata.register_dataset(
        name="trust dataset",
        dataset_hash="b" * 64,
        schema_hash="c" * 64,
        source_sha256="d" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="registered://trust",
    )
    project = metadata.create_project(
        name="trust project", dataset_version_id=version_id
    )
    project_id = str(project["id"])
    with Session(metadata.engine) as session, session.begin():
        session.add(
            ProjectPlanHead(
                project_id=project_id,
                source_plan_id="e" * 32,
                plan_identity="f" * 64,
                revision_id=None,
            )
        )
    verified = build_trust_event(
        training_job_id="a" * 32,
        status="Verified",
        reason_code="execution_provenance_verified",
        dataset_fingerprint="b" * 64,
        plan_identity="8" * 64,
        package_manifest_sha256="9" * 64,
        project_id=project_id,
        evidence={"execution_provenance_verified": True},
    )
    metadata.append_artifact_trust_event(verified)
    metadata.close()
    (home / "plans").mkdir()
    approved = replace(_training_job("7" * 32), kind="plan_approval")

    _worker(home)._persist_artifact_trust(
        approved,
        {
            "plan_path": str(home / "plans" / ("e" * 32 + ".yaml")),
            "plan_identity": "f" * 64,
        },
    )

    reopened = SQLiteMetadataStore(home / "glassbox.db")
    events = reopened.list_artifact_trust_events(training_job_id="a" * 32)
    reopened.close()
    assert [event["status"] for event in events] == ["Verified", "Superseded"]
    assert events[-1]["evidence"]["superseded_by_approval_job_id"] == approved.id


def test_bound_confirmed_leakage_scan_invalidates_included_predictor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    package = home / "artifacts" / "package"
    metadata_dir = package / "metadata"
    metadata_dir.mkdir(parents=True)
    dataset = "b" * 64
    schema = "c" * 64
    plan = "d" * 64
    split = "e" * 64
    training_id = "a" * 32
    scan_id = "f" * 32
    project_id: str

    metadata = SQLiteMetadataStore(home / "glassbox.db")
    _, version_id, _ = metadata.register_dataset(
        name="leakage trust dataset",
        dataset_hash=dataset,
        schema_hash=schema,
        source_sha256="1" * 64,
        rows=8,
        columns=2,
        size_bytes=128,
        storage_uri="registered://leakage-trust",
    )
    project = metadata.create_project(
        name="leakage trust project", dataset_version_id=version_id
    )
    project_id = str(project["id"])

    package_files = {
        "metadata/plan.json": json.dumps(
            {
                "plan_identity": plan,
                "resolved_configurations": {
                    "candidate": {
                        "preprocessing": {"included_columns": ["target_proxy"]}
                    }
                },
            }
        ).encode(),
        "metadata/experiment.json": json.dumps({"winner": "candidate"}).encode(),
        "metadata/split-provenance.json": json.dumps(
            {"split_identity": split}
        ).encode(),
    }
    for relative_path, content in package_files.items():
        path = package / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    manifest = {
        "manifest_schema_version": 1,
        "files": {
            relative_path: {
                "sha256": hashlib.sha256(content).hexdigest(),
                "size_bytes": len(content),
            }
            for relative_path, content in package_files.items()
        },
    }
    manifest_path = package / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    package_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    metadata.close()

    training_result: dict[str, object] = {
        "package_path": str(package),
        "package_manifest_sha256": package_sha,
        "dataset_fingerprint": dataset,
        "schema_fingerprint": schema,
        "plan_identity": plan,
    }
    training = replace(
        _training_job(training_id),
        result=training_result,
    )

    class _Queue:
        @staticmethod
        def get(job_id: str) -> Job | None:
            return training if job_id == training_id else None

    worker = _worker(home)
    worker.jobs = cast(JobQueue, _Queue())
    finding = {
        "finding_id": "2" * 64,
        "status": "confirmed",
        "columns": ["target_proxy"],
        "detector": "target_proxy",
    }
    scan = SimpleNamespace(
        schema_fingerprint=schema,
        target="target",
        task="binary_classification",
        split_identity=split,
        findings=[SimpleNamespace(model_dump=lambda mode: finding)],
    )
    provenance = {
        "plan_identity": plan,
        "dataset_fingerprint": dataset,
        "split_identity": split,
        "execution_evidence": {
            "status": "verified_execution",
            "training_job_id": training_id,
            "package_manifest_sha256": package_sha,
        },
    }
    monkeypatch.setattr(
        "glassbox.orchestration.leakage_artifacts.verify_scan_artifact",
        lambda *args, **kwargs: (scan, provenance),
    )
    scan_job = replace(
        _training_job(scan_id),
        kind="leakage_scan",
        payload={
            "schema_version": 1,
            "project_id": project_id,
            "dataset_fingerprint": dataset,
            "schema_fingerprint": schema,
            "target": "target",
            "task": "binary_classification",
            "plan_job_id": "3" * 32,
            "plan_identity": plan,
            "training_job_id": training_id,
        },
    )

    worker._persist_artifact_trust(
        scan_job,
        {"artifact_manifest_sha256": "4" * 64},
    )

    reopened = SQLiteMetadataStore(home / "glassbox.db")
    events = reopened.list_artifact_trust_events(training_job_id=training_id)
    reopened.close()
    assert len(events) == 1
    assert events[0]["status"] == "Invalidated"
    assert events[0]["evidence"]["confirmed_finding_ids"] == ["2" * 64]
    assert events[0]["evidence"]["included_columns"] == ["target_proxy"]
