"""Verification and bounded access for training execution provenance."""

from __future__ import annotations

import hashlib
import json
import mmap
from collections.abc import Sequence
from pathlib import Path
from typing import Any, overload

from glassbox.artifacts.package import verify_manifest
from glassbox.provenance.models import (
    ExecutionEvent,
    ExecutionProvenanceManifest,
    SplitArtifactReference,
)
from glassbox.provenance.runtime import verify_split_assignment_file

_CODE_LABELS = {
    0: "omitted",  # target-filtered rows are not members of a model partition
    1: "train",
    2: "validation",
    3: "test",
    4: "omitted",
    5: "train",  # selected training partition, not selected for a sampled fit
}
_MAX_EVENT_RECORD_BYTES = 64 * 1024
_MAX_EVENT_FILE_BYTES = 64 * 1024 * 1024
_MAX_EVENT_COUNT = 100_000


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


class MappedPartitionLabels(Sequence[str]):
    """Memory-mapped lookup view over the compact physical-row assignment file."""

    def __init__(self, path: Path, *, expected_rows: int) -> None:
        self._stream = path.open("rb")
        header = self._stream.read(16)
        if len(header) != 16 or header[:8] != b"GBXSPLT1":
            self._stream.close()
            raise ValueError("invalid split assignment header")
        row_count = int.from_bytes(header[8:], "big")
        if row_count != expected_rows or path.stat().st_size != 16 + row_count:
            self._stream.close()
            raise ValueError("split assignment row coverage is invalid")
        self._map = mmap.mmap(self._stream.fileno(), 0, access=mmap.ACCESS_READ)
        self._length = row_count

    def __len__(self) -> int:
        return self._length

    @overload
    def __getitem__(self, index: int) -> str: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[str, ...]: ...

    def __getitem__(self, index: int | slice) -> str | tuple[str, ...]:
        if isinstance(index, slice):
            return tuple(self[item] for item in range(*index.indices(self._length)))
        normalized = index if index >= 0 else self._length + index
        if normalized < 0 or normalized >= self._length:
            raise IndexError(index)
        code = self._map[16 + normalized]
        try:
            return _CODE_LABELS[code]
        except KeyError as exc:
            raise ValueError("split assignment contains an invalid code") from exc

    def close(self) -> None:
        self._map.close()
        self._stream.close()

    def __enter__(self) -> MappedPartitionLabels:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def verify_execution_provenance(
    package_root: Path,
    *,
    trusted_training_job_id: str,
    trusted_package_manifest_sha256: str,
    expected_dataset_fingerprint: str,
    expected_schema_fingerprint: str,
    expected_plan_identity: str | None,
) -> tuple[ExecutionProvenanceManifest, tuple[ExecutionEvent, ...]]:
    """Validate package provenance against a successful durable-job reference.

    Checksums establish integrity against the trusted job result, not truth in
    isolation. The trusted job result is created by the controlled Glassbox
    worker only after the generated training subprocess and package verifier
    complete successfully.
    """
    root = package_root.resolve(strict=True)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("training package root is invalid")
    if sha256_file(root / "manifest.json") != trusted_package_manifest_sha256:
        raise ValueError("training package manifest differs from the durable job")
    failures = verify_manifest(root)
    if failures:
        raise ValueError("training package verification failed: " + ", ".join(failures))

    dataset_metadata = _read_json(root / "metadata" / "dataset.json")
    if (
        dataset_metadata.get("dataset_hash") != expected_dataset_fingerprint
        or dataset_metadata.get("schema_hash") != expected_schema_fingerprint
    ):
        raise ValueError("training package dataset identity mismatch")

    payload = _read_json(root / "metadata" / "execution-provenance.json")
    manifest = ExecutionProvenanceManifest.model_validate(payload)
    if (
        manifest.training_job_id != trusted_training_job_id
        or manifest.training_run_id != trusted_training_job_id
        or manifest.dataset_fingerprint != expected_dataset_fingerprint
        or manifest.schema_fingerprint != expected_schema_fingerprint
        or manifest.plan_identity != expected_plan_identity
    ):
        raise ValueError("execution provenance does not match its training job")
    split = manifest.split
    if (
        split.training_job_id != manifest.training_job_id
        or split.training_run_id != manifest.training_run_id
        or split.dataset_fingerprint != manifest.dataset_fingerprint
        or split.schema_fingerprint != manifest.schema_fingerprint
        or split.plan_identity != manifest.plan_identity
    ):
        raise ValueError("split artifact identity differs from execution manifest")
    script_path = root / "source" / "training.py"
    script_hash = sha256_file(script_path)
    if (
        script_hash != manifest.generated_script_sha256
        or script_hash != manifest.executed_script_sha256
    ):
        raise ValueError("training script identity differs from execution provenance")

    split_path = root / "metadata" / "split-assignments.bin"
    _verify_split_reference(split_path, manifest.split)
    event_path = root / "metadata" / "pipeline-events.jsonl"
    events = verify_execution_event_file(event_path, manifest)
    return manifest, events


def verify_execution_event_file(
    path: Path, manifest: ExecutionProvenanceManifest
) -> tuple[ExecutionEvent, ...]:
    """Verify event bytes, count, sequence, and all provenance bindings."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("pipeline event artifact is unavailable")
    if path.stat().st_size > _MAX_EVENT_FILE_BYTES:
        raise ValueError("pipeline event artifact exceeds the file size limit")
    if path.stat().st_size != manifest.events_size_bytes:
        raise ValueError("pipeline event artifact checksum mismatch")
    return _read_events(path, manifest)


def _verify_split_reference(path: Path, reference: SplitArtifactReference) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError("split assignment artifact is unavailable")
    if (
        path.stat().st_size != reference.size_bytes
        or sha256_file(path) != reference.sha256
    ):
        raise ValueError("split assignment artifact checksum mismatch")
    counts = verify_split_assignment_file(path, expected_rows=reference.row_count)
    if counts != reference.partition_counts:
        raise ValueError("split assignment counts differ from the provenance manifest")
    if counts["train"] < reference.fit_row_count:
        raise ValueError("fit row count exceeds the training partition")


def _read_events(
    path: Path, manifest: ExecutionProvenanceManifest
) -> tuple[ExecutionEvent, ...]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("pipeline event artifact is unavailable")
    if path.stat().st_size > _MAX_EVENT_FILE_BYTES:
        raise ValueError("pipeline event artifact exceeds the file size limit")
    events: list[ExecutionEvent] = []
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as stream:
        expected_sequence = 0
        while line := stream.readline(_MAX_EVENT_RECORD_BYTES + 1):
            if len(line) > _MAX_EVENT_RECORD_BYTES:
                raise ValueError("pipeline event exceeds the per-record size limit")
            size_bytes += len(line)
            digest.update(line)
            try:
                event = ExecutionEvent.model_validate_json(line)
            except ValueError as exc:
                raise ValueError("pipeline event record is invalid") from exc
            if event.sequence != expected_sequence or (
                event.training_run_id != manifest.training_run_id
                or event.training_job_id != manifest.training_job_id
                or event.dataset_fingerprint != manifest.dataset_fingerprint
                or event.plan_identity != manifest.plan_identity
                or event.canonical_ir_identity != manifest.canonical_ir_identity
                or event.generated_script_sha256 != manifest.generated_script_sha256
                or event.executed_script_sha256 != manifest.executed_script_sha256
            ):
                raise ValueError("pipeline event binding or sequence is invalid")
            events.append(event)
            expected_sequence += 1
            if len(events) > _MAX_EVENT_COUNT:
                raise ValueError("pipeline event count exceeds the safety limit")
    if (
        size_bytes != manifest.events_size_bytes
        or digest.hexdigest() != manifest.events_sha256
    ):
        raise ValueError("pipeline event artifact checksum mismatch")
    if len(events) != manifest.event_count:
        raise ValueError("pipeline event count differs from the provenance manifest")
    return tuple(events)


def _read_json(path: Path) -> dict[str, Any]:
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 32 * 1024 * 1024
    ):
        raise ValueError("provenance JSON artifact is unavailable or oversized")
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("provenance JSON artifact must be an object")
    return document
