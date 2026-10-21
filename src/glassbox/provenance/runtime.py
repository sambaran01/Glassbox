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

import numpy as np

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
_SPLIT_NAMES = {code: name for name, code in _SPLIT_CODES.items()}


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
        counts[_SPLIT_NAMES[value]] += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(_SPLIT_HEADER.pack(_SPLIT_MAGIC, len(values)))
        stream.write(values)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    return counts


def write_parquet_atomic(table: Any, path: Path) -> None:
    """Publish a Parquet artifact without exposing a partial destination.

    The temporary file is kept beside the destination so replacement remains
    atomic on the same filesystem. If writing or replacement fails, remove
    only the temporary file and leave any existing destination untouched.
    """
    import pyarrow.parquet as pq

    temporary = path.with_name(path.name + ".tmp")
    try:
        pq.write_table(table, temporary)
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def assignment_codes(
    row_count: int,
    eligible_rows: np.ndarray[Any, Any],
    train_indices: np.ndarray[Any, Any],
    validation_indices: np.ndarray[Any, Any],
    test_indices: np.ndarray[Any, Any],
    fit_train_indices: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    """Map eligible-row split indices onto registered physical row ordinals."""
    if row_count < 0:
        raise ValueError("row_count must be non-negative")
    eligible = np.asarray(eligible_rows, dtype=np.int64)
    if eligible.ndim != 1 or (
        eligible.size and (eligible.min() < 0 or eligible.max() >= row_count)
    ):
        raise ValueError("eligible row ordinals are outside the source dataset")
    codes = np.zeros(row_count, dtype=np.uint8)
    codes[eligible] = 4
    codes[eligible[np.asarray(train_indices, dtype=np.int64)]] = 5
    codes[eligible[np.asarray(validation_indices, dtype=np.int64)]] = 2
    codes[eligible[np.asarray(test_indices, dtype=np.int64)]] = 3
    codes[eligible[np.asarray(fit_train_indices, dtype=np.int64)]] = 1
    return codes


def filtering_identity(
    dataset_fingerprint: str, target: str, eligible_rows: np.ndarray[Any, Any]
) -> str:
    """Identify the ordered set of physical rows retained by target filtering."""
    digest = hashlib.sha256()
    digest.update(dataset_fingerprint.encode("ascii"))
    digest.update(target.encode("utf-8"))
    digest.update(np.asarray(eligible_rows, dtype=np.int64).tobytes())
    return digest.hexdigest()


def evaluation_row_identity(
    dataset_fingerprint: str,
    split_identity: str,
    partition: str,
    source_row_id: int,
) -> str:
    """Bind one evaluation identity to a dataset row and authenticated split."""
    if len(dataset_fingerprint) != 64 or len(split_identity) != 64:
        raise ValueError("evaluation row identity requires SHA-256 bindings")
    if not partition or source_row_id < 0:
        raise ValueError("evaluation partition and source row identity are invalid")
    payload = json.dumps(
        [dataset_fingerprint, split_identity, partition, int(source_row_id)],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compute_partition_identity(
    dataset_fingerprint: str,
    split_config: dict[str, Any],
    train_indices: np.ndarray[Any, Any],
    validation_indices: np.ndarray[Any, Any],
    test_indices: np.ndarray[Any, Any],
) -> str:
    """Canonical in-memory split identity shared by coordinator and runtime."""
    digest = hashlib.sha256()
    digest.update(dataset_fingerprint.encode("utf-8"))
    digest.update(
        json.dumps(split_config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    for name, indices in (
        ("train", train_indices),
        ("validation", validation_indices),
        ("test", test_indices),
    ):
        digest.update(name.encode("utf-8"))
        digest.update(np.asarray(indices, dtype=np.int64).tobytes())
    return digest.hexdigest()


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
                name = _SPLIT_NAMES.get(value)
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
