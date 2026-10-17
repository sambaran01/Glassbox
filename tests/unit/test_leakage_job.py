"""L3-A durable scan, immutable publication, and tamper rejection."""

from __future__ import annotations

import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.core.settings import Settings
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.leakage_artifacts import (
    publish_scan_artifact,
    scan_artifact_path,
    verify_scan_artifact,
)
from glassbox.orchestration.leakage_job import (
    LeakageScanPayload,
    run_leakage_job,
    validate_registered_scan,
)
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import WorkerRuntime, validate_job_payload


def _registered(tmp_path: Path) -> tuple[Path, LeakageScanPayload, SQLiteMetadataStore]:
    home = tmp_path / "home"
    home.mkdir()
    raw = tmp_path / "input.parquet"
    pq.write_table(
        pa.table(
            {
                "left": list(range(40)),
                "right": [index % 5 + 1 for index in range(40)],
                "target": [index + index % 5 + 1 for index in range(40)],
            }
        ),
        raw,
    )
    fingerprint = dataset_hash(raw)
    schema_identity = schema_hash(parquet_schema(raw))
    stored = home / "datasets" / fingerprint
    stored.mkdir(parents=True)
    shutil.copyfile(raw, stored / "data.parquet")
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    _, version_id, _ = metadata.register_dataset(
        name="synthetic",
        dataset_hash=fingerprint,
        schema_hash=schema_identity,
        source_sha256="a" * 64,
        rows=40,
        columns=3,
        size_bytes=raw.stat().st_size,
        storage_uri=str(stored),
    )
    project = metadata.create_project(
        name="Leakage test", dataset_version_id=version_id, target="target"
    )
    payload = LeakageScanPayload(
        project_id=str(project["id"]),
        dataset_fingerprint=fingerprint,
        schema_fingerprint=schema_identity,
        target="target",
        task="regression",
    )
    return home, payload, metadata


def test_worker_publishes_verified_registered_scan(tmp_path: Path) -> None:
    home, payload, metadata = _registered(tmp_path)
    queue = SQLiteJobQueue(metadata.engine)
    submitted = queue.submit(
        "leakage_scan",
        validate_job_payload("leakage_scan", payload.model_dump(mode="json")),
        idempotency_key="scan-one",
        max_attempts=2,
        retry_safe=True,
    )
    worker = WorkerRuntime(
        queue,
        Settings(home=home, memory_gb=2, threads=1, time_minutes=2, _env_file=None),
    )
    outcome = worker.once()
    assert outcome["status"] == JobStatus.SUCCEEDED.value, outcome
    finished = queue.get(submitted.id)
    assert finished is not None and finished.result is not None
    assert finished.result["artifact_manifest_sha256"]
    scan, provenance = verify_scan_artifact(
        home,
        submitted.id,
        expected_project_id=payload.project_id,
        expected_dataset_fingerprint=payload.dataset_fingerprint,
        expected_manifest_sha256=str(finished.result["artifact_manifest_sha256"]),
    )
    assert provenance["request_identity"] == payload.request_identity()
    assert any(
        finding.evidence.get("rows_matching") == 40
        for finding in scan.findings
        if finding.detector == "target_arithmetic_identity"
    )
    assert (
        next(
            item
            for item in scan.coverage
            if item.detector == "cross_partition_contamination"
        ).status
        == "unsupported"
    )
    metadata.close()


def test_retry_reuses_immutable_result_and_tampering_fails(tmp_path: Path) -> None:
    home, payload, metadata = _registered(tmp_path)
    job_id = "b" * 32
    first = run_leakage_job(home, job_id, payload)
    original = (first / "scan.json").read_bytes()
    second = run_leakage_job(home, job_id, payload)
    assert first == second
    assert (second / "scan.json").read_bytes() == original
    scan, _ = verify_scan_artifact(home, job_id)
    with pytest.raises(ValueError, match="manifest checksum"):
        verify_scan_artifact(home, job_id, expected_manifest_sha256="0" * 64)
    with pytest.raises(ValueError, match="conflicts"):
        publish_scan_artifact(
            home,
            job_id,
            project_id=payload.project_id,
            scan=scan,
            request_identity="different",
            plan_identity=None,
        )
    (scan_artifact_path(home, job_id) / "scan.json").write_bytes(original + b" ")
    with pytest.raises(ValueError, match="checksum"):
        verify_scan_artifact(home, job_id)
    metadata.close()


def test_stale_project_target_rejected_before_scan(tmp_path: Path) -> None:
    home, payload, metadata = _registered(tmp_path)
    metadata.update_project(payload.project_id, name="Leakage test", target="left")
    with pytest.raises(ValueError, match="identity changed"):
        validate_registered_scan(home, payload)
    assert not (home / "leakage").exists()
    metadata.close()
