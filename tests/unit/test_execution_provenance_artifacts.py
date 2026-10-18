"""Integrity checks for run-bound split and pipeline evidence."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, cast

import pytest

from glassbox.provenance.artifacts import (
    verify_execution_event_file,
    verify_execution_provenance,
)
from glassbox.provenance.models import (
    ExecutionProvenanceManifest,
    SplitArtifactReference,
)
from glassbox.provenance.runtime import (
    ExecutionEventWriter,
    sha256_file,
    verify_split_assignment_file,
    write_runtime_manifest,
    write_split_assignments,
)

_DATASET = "a" * 64
_SCHEMA = "b" * 64
_PLAN = "c" * 64


def _package(
    root: Path,
    *,
    job_id: str = "training-job-1",
    dataset_fingerprint: str = _DATASET,
    schema_fingerprint: str = _SCHEMA,
    plan_identity: str = _PLAN,
) -> str:
    metadata = root / "metadata"
    source = root / "source"
    metadata.mkdir(parents=True)
    source.mkdir(parents=True)
    script = source / "training.py"
    script.write_bytes(b"actual generated training script\n")
    script_hash = sha256_file(script)
    (metadata / "dataset.json").write_text(
        json.dumps(
            {
                "dataset_hash": dataset_fingerprint,
                "schema_hash": schema_fingerprint,
            }
        ),
        encoding="utf-8",
    )
    split_path = metadata / "split-assignments.bin"
    counts = write_split_assignments(split_path, bytes([1, 2, 3]))
    split = SplitArtifactReference(
        format="glassbox-row-partitions-v1",
        path="metadata/split-assignments.bin",
        sha256=sha256_file(split_path),
        size_bytes=split_path.stat().st_size,
        dataset_fingerprint=dataset_fingerprint,
        schema_fingerprint=schema_fingerprint,
        training_run_id=job_id,
        training_job_id=job_id,
        plan_identity=plan_identity,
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
        dataset_fingerprint=dataset_fingerprint,
        plan_identity=plan_identity,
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
        dataset_fingerprint=dataset_fingerprint,
        schema_fingerprint=schema_fingerprint,
        plan_identity=plan_identity,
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


def _execution_manifest(package: Path) -> ExecutionProvenanceManifest:
    return ExecutionProvenanceManifest.model_validate_json(
        (package / "metadata" / "execution-provenance.json").read_bytes()
    )


def _refresh_package_manifest(package: Path) -> str:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(item for item in package.rglob("*") if item.is_file()):
        if path.name == "manifest.json":
            continue
        name = path.relative_to(package).as_posix()
        files[name] = {"sha256": sha256_file(path), "size_bytes": path.stat().st_size}
    manifest = {"manifest_schema_version": 1, "files": files}
    path = package / "manifest.json"
    path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return sha256_file(path)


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


def test_pipeline_event_record_size_is_bounded(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    events_path = package / "metadata" / "pipeline-events.jsonl"
    lines = events_path.read_bytes().splitlines(keepends=True)
    first_record = lines[0].rstrip(b"\r\n")
    lines[0] = first_record + b" " * (64 * 1024 + 1 - len(first_record)) + b"\n"
    events_path.write_bytes(b"".join(lines))
    manifest = ExecutionProvenanceManifest.model_validate_json(
        (package / "metadata" / "execution-provenance.json").read_bytes()
    ).model_copy(
        update={
            "events_sha256": sha256_file(events_path),
            "events_size_bytes": events_path.stat().st_size,
        }
    )

    with pytest.raises(ValueError, match="per-record size limit"):
        verify_execution_event_file(events_path, manifest)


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


def test_split_assignment_publish_is_atomic_and_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "split-assignments.bin"
    original_counts = write_split_assignments(path, bytes([1, 2]))
    original_bytes = path.read_bytes()
    real_replace = os.replace

    def fail_replace(
        source: str | bytes | Path, destination: str | bytes | Path
    ) -> None:
        raise OSError("injected interruption before atomic replace")

    monkeypatch.setattr("glassbox.provenance.runtime.os.replace", fail_replace)
    with pytest.raises(OSError, match="injected interruption"):
        write_split_assignments(path, bytes([3, 3]))

    assert path.read_bytes() == original_bytes
    assert verify_split_assignment_file(path, expected_rows=2) == original_counts
    assert (tmp_path / "split-assignments.bin.tmp").is_file()

    monkeypatch.setattr("glassbox.provenance.runtime.os.replace", real_replace)
    new_counts = write_split_assignments(path, bytes([3, 3]))
    assert verify_split_assignment_file(path, expected_rows=2) == new_counts
    assert new_counts["test"] == 2
    assert not (tmp_path / "split-assignments.bin.tmp").exists()


def test_tampered_split_assignment_bytes_are_rejected(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    package_hash = _package(package)
    split_path = package / "metadata" / "split-assignments.bin"
    content = bytearray(split_path.read_bytes())
    content[-1] = 9
    split_path.write_bytes(content)

    with pytest.raises(ValueError, match="package verification failed"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="training-job-1",
            trusted_package_manifest_sha256=package_hash,
            expected_dataset_fingerprint=_DATASET,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity=_PLAN,
        )


def test_executed_script_hash_mismatch_is_rejected_after_manifest_refresh(
    tmp_path: Path,
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    execution_path = package / "metadata" / "execution-provenance.json"
    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    execution["executed_script_sha256"] = "f" * 64
    execution_path.write_text(json.dumps(execution), encoding="utf-8")
    package_hash = _refresh_package_manifest(package)

    with pytest.raises(ValueError, match="training script identity differs"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="training-job-1",
            trusted_package_manifest_sha256=package_hash,
            expected_dataset_fingerprint=_DATASET,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity=_PLAN,
        )


def test_historical_package_without_provenance_remains_integrity_valid(
    tmp_path: Path,
) -> None:
    from glassbox.artifacts.package import verify_manifest

    package = tmp_path / "historical-package"
    package.mkdir()
    source = package / "training.py"
    source.write_bytes(b"legacy generated training source\n")
    dataset_metadata = package / "metadata" / "dataset.json"
    dataset_metadata.parent.mkdir()
    dataset_metadata.write_text(
        json.dumps({"dataset_hash": _DATASET, "schema_hash": _SCHEMA}),
        encoding="utf-8",
    )
    package_hash = _refresh_package_manifest(package)

    assert verify_manifest(package) == []
    with pytest.raises(ValueError, match="provenance JSON artifact is unavailable"):
        verify_execution_provenance(
            package,
            trusted_training_job_id="historical-run",
            trusted_package_manifest_sha256=package_hash,
            expected_dataset_fingerprint=_DATASET,
            expected_schema_fingerprint=_SCHEMA,
            expected_plan_identity=None,
        )


@pytest.mark.parametrize(
    ("tampered_field", "tampered_value"),
    (
        ("training_run_id", "other-run"),
        ("dataset_fingerprint", "f" * 64),
        ("plan_identity", "f" * 64),
        ("executed_script_sha256", "f" * 64),
    ),
)
def test_event_binding_mismatch_is_rejected_after_checksum_refresh(
    tmp_path: Path, tampered_field: str, tampered_value: str
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    events_path = package / "metadata" / "pipeline-events.jsonl"
    records = [json.loads(line) for line in events_path.read_text().splitlines()]
    records[0][tampered_field] = tampered_value
    events_path.write_text(
        "".join(
            json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
            for record in records
        ),
        encoding="utf-8",
    )
    manifest = _execution_manifest(package).model_copy(
        update={
            "events_sha256": sha256_file(events_path),
            "events_size_bytes": events_path.stat().st_size,
        }
    )

    with pytest.raises(ValueError, match="binding or sequence is invalid"):
        verify_execution_event_file(events_path, manifest)


@pytest.mark.parametrize("mutation", ("duplicate", "out_of_order"))
def test_duplicate_or_out_of_order_events_are_rejected(
    tmp_path: Path, mutation: str
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    events_path = package / "metadata" / "pipeline-events.jsonl"
    lines = events_path.read_bytes().splitlines(keepends=True)
    if mutation == "duplicate":
        lines.insert(1, lines[0])
    else:
        lines[0], lines[1] = lines[1], lines[0]
    events_path.write_bytes(b"".join(lines))
    manifest = _execution_manifest(package).model_copy(
        update={
            "events_sha256": sha256_file(events_path),
            "events_size_bytes": events_path.stat().st_size,
            "event_count": len(lines),
        }
    )

    with pytest.raises(ValueError, match="binding or sequence is invalid"):
        verify_execution_event_file(events_path, manifest)


def test_missing_pipeline_event_artifact_is_unsupported(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    events_path = package / "metadata" / "pipeline-events.jsonl"
    manifest = _execution_manifest(package)
    events_path.unlink()

    with pytest.raises(ValueError, match="pipeline event artifact is unavailable"):
        verify_execution_event_file(events_path, manifest)


def test_interrupted_event_append_is_rejected_and_fresh_attempt_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    _package(package)
    base_manifest = _execution_manifest(package)
    interrupted_path = tmp_path / "interrupted-events.jsonl"
    retry_path = tmp_path / "retry-events.jsonl"
    real_open = cast(Any, Path.open)

    class PartialWrite:
        def __init__(self, stream: Any) -> None:
            self.stream = stream

        def __enter__(self) -> PartialWrite:
            return self

        def __exit__(self, *_: object) -> None:
            self.stream.close()

        def write(self, content: bytes) -> None:
            self.stream.write(content[:12])
            self.stream.flush()
            raise OSError("injected event write interruption")

        def flush(self) -> None:
            self.stream.flush()

    def make_writer(path: Path) -> ExecutionEventWriter:
        return ExecutionEventWriter(
            path,
            training_run_id=base_manifest.training_run_id,
            training_job_id=base_manifest.training_job_id,
            dataset_fingerprint=base_manifest.dataset_fingerprint,
            plan_identity=base_manifest.plan_identity,
            canonical_ir_identity=base_manifest.canonical_ir_identity,
            generated_script_sha256=base_manifest.generated_script_sha256,
            executed_script_sha256=base_manifest.executed_script_sha256,
        )

    def interrupted_open(
        path: Path, mode: str = "r", *args: object, **kwargs: object
    ) -> Any:
        stream = real_open(path, mode, *args, **kwargs)
        if path == interrupted_path and mode == "ab":
            return PartialWrite(stream)
        return stream

    interrupted_writer = make_writer(interrupted_path)
    monkeypatch.setattr(Path, "open", interrupted_open)
    with pytest.raises(OSError, match="event write interruption"):
        interrupted_writer.record("split_established", "glassbox.split_indices/1")
    assert interrupted_writer.count == 0
    assert interrupted_path.read_bytes()

    monkeypatch.setattr(Path, "open", real_open)
    partial_manifest = base_manifest.model_copy(
        update={
            "events_sha256": sha256_file(interrupted_path),
            "events_size_bytes": interrupted_path.stat().st_size,
            "event_count": 1,
        }
    )
    with pytest.raises(ValueError, match="pipeline event record is invalid"):
        verify_execution_event_file(interrupted_path, partial_manifest)

    retry_writer = make_writer(retry_path)
    retry_writer.record("split_established", "glassbox.split_indices/1")
    retry_manifest = base_manifest.model_copy(
        update={
            "events_sha256": sha256_file(retry_path),
            "events_size_bytes": retry_path.stat().st_size,
            "event_count": retry_writer.count,
        }
    )
    assert len(verify_execution_event_file(retry_path, retry_manifest)) == 1
