"""Durable training-job anchors for execution provenance."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import Job, JobQueue, JobStatus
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
