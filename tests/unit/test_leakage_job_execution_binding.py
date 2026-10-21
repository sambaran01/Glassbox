"""Leakage jobs resolve execution evidence only through successful training jobs."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.scan import scan_leakage
from glassbox.leakage.scan_models import PartitionAssignment
from glassbox.orchestration.jobs import Job, JobStatus
from glassbox.orchestration.leakage_job import (
    LeakageScanPayload,
    verify_training_job_execution,
)
from glassbox.provenance.artifacts import MappedPartitionLabels
from tests.unit.test_execution_provenance_artifacts import _package

_DATASET = "a" * 64
_SCHEMA = "b" * 64
_PLAN = "c" * 64
_PLAN_ID = "d" * 32
_JOB_ID = "e" * 32


def _fixture(
    home: Path,
    *,
    dataset_fingerprint: str = _DATASET,
    schema_fingerprint: str = _SCHEMA,
) -> tuple[LeakageScanPayload, Job, Path]:
    plan_path = home / "plans" / f"{_PLAN_ID}.yaml"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text("registered immutable plan\n", encoding="utf-8")
    package_path = home / "jobs" / _JOB_ID / "attempt-1" / "package"
    package_path.mkdir(parents=True)
    package_hash = _package(
        package_path,
        job_id=_JOB_ID,
        dataset_fingerprint=dataset_fingerprint,
        schema_fingerprint=schema_fingerprint,
        plan_identity=_PLAN,
    )
    now = datetime.now(UTC)
    job = Job(
        id=_JOB_ID,
        kind="training",
        payload={"schema_version": 1, "plan_path": str(plan_path)},
        status=JobStatus.SUCCEEDED,
        created_at=now,
        updated_at=now,
        attempts=1,
        worker_id="test-worker",
        heartbeat_at=None,
        progress=None,
        result={
            "package_path": str(package_path),
            "training_job_id": _JOB_ID,
            "package_manifest_sha256": package_hash,
        },
        failure_reason=None,
        error_message=None,
        cancel_requested=False,
    )
    payload = LeakageScanPayload(
        project_id="f" * 32,
        dataset_fingerprint=dataset_fingerprint,
        schema_fingerprint=schema_fingerprint,
        target="target",
        task="regression",
        plan_job_id=_PLAN_ID,
        plan_identity=_PLAN,
        training_job_id=_JOB_ID,
    )
    return payload, job, package_path


def test_selected_job_returns_verified_assignments_without_materializing(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    payload, job, package = _fixture(home)

    execution = verify_training_job_execution(home, payload, job)
    labels = MappedPartitionLabels(
        package / "metadata" / "split-assignments.bin",
        expected_rows=execution.manifest.split.row_count,
    )
    try:
        assignment = PartitionAssignment(
            split_identity=execution.manifest.split.split_identity, labels=labels
        )
        assert assignment.labels is labels
        assert tuple(assignment.labels) == ("train", "validation", "test")
        assert execution.events[1].fit_partition == "train"
    finally:
        labels.close()


def test_job_bound_to_another_plan_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    payload, job, _ = _fixture(home)
    alternate_plan = home / "plans" / f"{'1' * 32}.yaml"
    alternate_plan.write_text("other plan\n", encoding="utf-8")
    payload = payload.model_copy(update={"plan_job_id": "1" * 32})

    with pytest.raises(ValueError, match="another plan revision"):
        verify_training_job_execution(home, payload, job)


def test_package_tampering_after_successful_job_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    payload, job, package = _fixture(home)
    event_path = package / "metadata" / "pipeline-events.jsonl"
    event_path.write_bytes(event_path.read_bytes() + b"\n")

    with pytest.raises(ValueError, match="package verification failed"):
        verify_training_job_execution(home, payload, job)


def test_package_path_outside_home_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    payload, job, _ = _fixture(home)
    assert job.result is not None
    job.result["package_path"] = str(tmp_path / "outside")

    with pytest.raises(ValueError, match="outside GLASSBOX_HOME"):
        verify_training_job_execution(home, payload, job)


def test_manifest_hash_mismatch_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    payload, job, _ = _fixture(home)
    assert job.result is not None
    job.result["package_manifest_sha256"] = "0" * 64

    with pytest.raises(ValueError, match="manifest differs from the durable job"):
        verify_training_job_execution(home, payload, job)


def test_scanner_consumes_verified_mmap_assignments(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    dataset = tmp_path / "duplicates.parquet"
    pq.write_table(pa.table({"feature": [7, 7, 9], "target": [0, 0, 1]}), dataset)
    payload, job, package = _fixture(
        home,
        dataset_fingerprint=dataset_hash(dataset),
        schema_fingerprint=schema_hash(parquet_schema(dataset)),
    )
    execution = verify_training_job_execution(home, payload, job)
    labels = MappedPartitionLabels(
        package / "metadata" / "split-assignments.bin", expected_rows=3
    )
    try:
        scan = scan_leakage(
            dataset,
            target="target",
            task="regression",
            dataset_fingerprint=dataset_hash(dataset),
            schema_fingerprint=schema_hash(parquet_schema(dataset)),
            split=PartitionAssignment(
                split_identity=execution.manifest.split.split_identity,
                labels=labels,
            ),
        )
    finally:
        labels.close()

    duplicate_findings = [
        finding
        for finding in scan.findings
        if finding.detector == "cross_partition_contamination"
    ]
    assert duplicate_findings
    assert any(
        finding.evidence["comparison"] == "feature_vector"
        for finding in duplicate_findings
    )
