"""Integrity checks for run-bound split and pipeline evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from glassbox.provenance.artifacts import verify_execution_provenance
from glassbox.provenance.models import (
    ExecutionProvenanceManifest,
    SplitArtifactReference,
)
from glassbox.provenance.runtime import (
    ExecutionEventWriter,
    sha256_file,
    write_runtime_manifest,
    write_split_assignments,
)

_DATASET = "a" * 64
_SCHEMA = "b" * 64
_PLAN = "c" * 64


def _package(root: Path, *, job_id: str = "training-job-1") -> str:
    metadata = root / "metadata"
    source = root / "source"
    metadata.mkdir(parents=True)
    source.mkdir(parents=True)
    script = source / "training.py"
    script.write_bytes(b"actual generated training script\n")
    script_hash = sha256_file(script)
    (metadata / "dataset.json").write_text(
        json.dumps({"dataset_hash": _DATASET, "schema_hash": _SCHEMA}),
        encoding="utf-8",
    )
    split_path = metadata / "split-assignments.bin"
    counts = write_split_assignments(split_path, bytes([1, 2, 3]))
    split = SplitArtifactReference(
        format="glassbox-row-partitions-v1",
        path="metadata/split-assignments.bin",
        sha256=sha256_file(split_path),
        size_bytes=split_path.stat().st_size,
        dataset_fingerprint=_DATASET,
        schema_fingerprint=_SCHEMA,
        training_run_id=job_id,
        training_job_id=job_id,
        plan_identity=_PLAN,
        canonical_ir_identity=None,
        split_identity="d" * 64,
        split_strategy="random",
        split_implementation="glassbox.split_indices/1",
        filtering_identity="e" * 64,
        row_identity="registered_parquet_physical_ordinal",
        row_count=3,
        partition_counts=counts,
        fit_row_count=1,
    )
    events_path = metadata / "pipeline-events.jsonl"
    writer = ExecutionEventWriter(
        events_path,
        training_run_id=job_id,
        training_job_id=job_id,
        dataset_fingerprint=_DATASET,
        plan_identity=_PLAN,
        canonical_ir_identity=None,
        generated_script_sha256=script_hash,
        executed_script_sha256=script_hash,
    )
    writer.record("split_established", "glassbox.split_indices/1", rows=3)
    writer.record(
        "preprocessing_fit_started",
        "glassbox.column_transformer",
        fit_partition="train",
        input_partition="train",
        rows=1,
    )
    writer.record(
        "preprocessing_fit_completed",
        "glassbox.column_transformer",
        fit_partition="train",
        input_partition="train",
        rows=1,
    )
    writer.record("model_fit_started", "model:logistic", fit_partition="train", rows=1)
    writer.record(
        "model_fit_completed", "model:logistic", fit_partition="train", rows=1
    )
    writer.record(
        "evaluation_completed",
        "validation_evaluation",
        input_partition="validation",
        output_partition="validation",
        rows=1,
    )
    manifest = ExecutionProvenanceManifest(
        training_run_id=job_id,
        training_job_id=job_id,
        dataset_fingerprint=_DATASET,
        schema_fingerprint=_SCHEMA,
        plan_identity=_PLAN,
        generated_script_sha256=script_hash,
        executed_script_sha256=script_hash,
        generator_backend="legacy-v1",
        split=split,
        events_path="metadata/pipeline-events.jsonl",
        events_sha256=sha256_file(events_path),
        events_size_bytes=events_path.stat().st_size,
        event_count=writer.count,
    )
    write_runtime_manifest(
        metadata / "execution-provenance.json", manifest.model_dump(mode="json")
    )
    files = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        name = path.relative_to(root).as_posix()
        files[name] = {"sha256": sha256_file(path), "size_bytes": path.stat().st_size}
    (root / "manifest.json").write_text(
        json.dumps({"manifest_schema_version": 1, "files": files}),
        encoding="utf-8",
    )
    return hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest()


def test_verified_execution_provenance_binds_artifact_to_durable_job(
    tmp_path: Path,
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    package_manifest_hash = _package(package)

    manifest, events = verify_execution_provenance(
        package,
        trusted_training_job_id="training-job-1",
        trusted_package_manifest_sha256=package_manifest_hash,
        expected_dataset_fingerprint=_DATASET,
        expected_schema_fingerprint=_SCHEMA,
        expected_plan_identity=_PLAN,
    )

    assert manifest.training_job_id == "training-job-1"
    assert len(events) == manifest.event_count
    assert events[1].fit_partition == "train"


def test_tampered_pipeline_event_artifact_is_rejected(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    package_manifest_hash = _package(package)
    events_path = package / "metadata" / "pipeline-events.jsonl"
    events_path.write_bytes(events_path.read_bytes() + b" ")

    with pytest.raises(ValueError, match="package verification failed"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="training-job-1",
            trusted_package_manifest_sha256=package_manifest_hash,
            expected_dataset_fingerprint=_DATASET,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity=_PLAN,
        )


def test_execution_manifest_rejects_dataset_or_plan_mismatch(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    package_manifest_hash = _package(package)

    with pytest.raises(ValueError, match="dataset identity mismatch"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="training-job-1",
            trusted_package_manifest_sha256=package_manifest_hash,
            expected_dataset_fingerprint="f" * 64,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity=_PLAN,
        )

    with pytest.raises(ValueError, match="does not match its training job"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="training-job-1",
            trusted_package_manifest_sha256=package_manifest_hash,
            expected_dataset_fingerprint=_DATASET,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity="f" * 64,
        )
