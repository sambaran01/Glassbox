"""Small portable helpers embedded in generated training packages.

The generated executable calls these functions at the point where assignments
and fitting operations are actually performed. The helpers write bounded-format
artifacts; authenticity is established later by the controlled runner, not by
the self-reported files alone.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any

_SPLIT_MAGIC = b"GBXSPLT1"
_SPLIT_HEADER = struct.Struct(">8sQ")
_SPLIT_CODES = {
    "excluded": 0,
    "train": 1,
    "validation": 2,
    "test": 3,
    "omitted": 4,
    "train_not_fitted": 5,
}


class ExecutionEventWriter:
    """Append deterministic, sequence-numbered events for one runtime process."""

    def __init__(
        self,
        path: Path,
        *,
        training_run_id: str,
        training_job_id: str | None,
        dataset_fingerprint: str,
        plan_identity: str | None,
        canonical_ir_identity: str | None,
        generated_script_sha256: str,
        executed_script_sha256: str,
    ) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(b"")
        self._sequence = 0
        self._bindings = {
            "schema_version": 1,
            "training_run_id": training_run_id,
            "training_job_id": training_job_id,
            "dataset_fingerprint": dataset_fingerprint,
            "plan_identity": plan_identity,
            "canonical_ir_identity": canonical_ir_identity,
            "generated_script_sha256": generated_script_sha256,
            "executed_script_sha256": executed_script_sha256,
        }

    def record(
        self,
        event_type: str,
        operation_id: str,
        *,
        operation_version: str = "1",
        input_partition: str | None = None,
        fit_partition: str | None = None,
        output_partition: str | None = None,
        rows: int | None = None,
    ) -> None:
        event = {
            **self._bindings,
            "sequence": self._sequence,
            "event_type": event_type,
            "operation_id": operation_id,
            "operation_version": operation_version,
            "input_partition": input_partition,
            "fit_partition": fit_partition,
            "output_partition": output_partition,
            "rows": rows,
        }
        encoded = json.dumps(
            event,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        with self.path.open("ab") as stream:
            stream.write(encoded + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        self._sequence += 1

    @property
    def count(self) -> int:
        return self._sequence


def write_split_assignments(
    path: Path, assignments: bytes | bytearray | memoryview
) -> dict[str, int]:
    """Write one compact assignment code per physical Parquet row.

    Codes encode target-filtered rows, the actual partition, and whether a
    training row was selected for fitting. Physical row ordinal is implicit in
    byte offset and is bound to the registered dataset fingerprint.
    """
    values = memoryview(assignments).cast("B")
    invalid = set(values) - set(_SPLIT_CODES.values())
    if invalid:
        raise ValueError(f"invalid split assignment code(s): {sorted(invalid)}")
    counts = {name: 0 for name in _SPLIT_CODES}
    for value in values:
        counts[next(name for name, code in _SPLIT_CODES.items() if code == value)] += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(_SPLIT_HEADER.pack(_SPLIT_MAGIC, len(values)))
        stream.write(values)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return counts


def verify_split_assignment_file(
    path: Path, *, expected_rows: int | None = None
) -> dict[str, int]:
    """Validate a compact assignment artifact and return its code counts."""
    with path.open("rb") as stream:
        header = stream.read(_SPLIT_HEADER.size)
        if len(header) != _SPLIT_HEADER.size:
            raise ValueError("split assignment header is truncated")
        magic, row_count = _SPLIT_HEADER.unpack(header)
        if magic != _SPLIT_MAGIC or (
            expected_rows is not None and row_count != expected_rows
        ):
            raise ValueError("split assignment identity or row count is invalid")
        counts = {name: 0 for name in _SPLIT_CODES}
        remaining = row_count
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError("split assignment artifact is truncated")
            for value in block:
                name = next(
                    (key for key, code in _SPLIT_CODES.items() if code == value), None
                )
                if name is None:
                    raise ValueError(
                        "split assignment artifact contains an invalid code"
                    )
                counts[name] += 1
            remaining -= len(block)
        if stream.read(1):
            raise ValueError("split assignment artifact contains trailing bytes")
    return counts


def sha256_file(path: Path) -> str:
    """Return SHA-256 of a file using bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def write_runtime_manifest(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write canonical, finite JSON for the execution manifest."""
    encoded = (
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        ).encode("utf-8")
        + b"\n"
    )
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
