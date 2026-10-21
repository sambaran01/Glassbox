"""Deterministic Arrow batch reads over verified Parquet shard collections."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.budget import ResourceBudget
from glassbox.engine.fingerprints import schema_hash

_MANIFEST = "manifest.json"
_SHARD_NAME = re.compile(r"part-[0-9]{6}\.parquet\Z")
_MAX_MANIFEST_BYTES = 8 * 1024**2


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


class ShardEntry(BaseModel):
    """One ordered, content-identified Parquet shard."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    name: str = Field(pattern=r"^part-[0-9]{6}\.parquet$")
    rows: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ShardResourceConfig(BaseModel):
    """Resource envelope frozen into a shard manifest."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    memory_gb: float = Field(gt=0, allow_inf_nan=False)
    threads: int = Field(ge=1)
    time_minutes: float = Field(gt=0, allow_inf_nan=False)


class ShardManifest(BaseModel):
    """Strict manifest binding shards to a Glassbox dataset partition."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(ge=1, le=1)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    split_identity: str = Field(min_length=1, max_length=256)
    partition_role: str = Field(min_length=1, max_length=32)
    partition_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    selected_row_indices_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    row_count: int = Field(ge=0)
    columns: list[dict[str, object]]
    arrow_schema_ipc_base64: str
    row_order_contract: str = "ascending_source_row_number"
    max_batch_bytes: int = Field(gt=0)
    max_batch_rows: int = Field(gt=0)
    rows_per_shard: int = Field(gt=0)
    resource_budget: ShardResourceConfig
    creation_provenance: dict[str, str]
    writer_version: str = Field(min_length=1, max_length=32)
    shards: list[ShardEntry]
    integrity_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def from_payload(cls, payload: dict[str, object]) -> ShardManifest:
        """Validate integrity before returning the strict schema model."""
        integrity = payload.get("integrity_sha256")
        unsigned = {
            key: value for key, value in payload.items() if key != "integrity_sha256"
        }
        if (
            not isinstance(integrity, str)
            or hashlib.sha256(_canonical(unsigned)).hexdigest() != integrity
        ):
            raise ValueError("shard manifest integrity check failed")
        return cls.model_validate(payload)


@runtime_checkable
class BatchSource(Protocol):
    """Immutable partition data readable in bounded Arrow RecordBatches."""

    @property
    def schema(self) -> pa.Schema: ...

    @property
    def row_count(self) -> int: ...

    @property
    def partition_identity(self) -> str: ...

    def iter_batches(
        self, batch_size: int, columns: Sequence[str] | None = None
    ) -> Iterator[pa.RecordBatch]: ...


def _schema_from_manifest(manifest: ShardManifest) -> pa.Schema:
    import base64

    encoded = base64.b64decode(manifest.arrow_schema_ipc_base64, validate=True)
    return pa.ipc.read_schema(pa.BufferReader(encoded))


class ParquetShardBatchSource:
    """Manifest-verified, independently reopenable shard reader."""

    def __init__(
        self,
        root: Path,
        *,
        budget: ResourceBudget | None = None,
        expected_dataset_fingerprint: str | None = None,
        expected_split_identity: str | None = None,
    ) -> None:
        self.root = root.resolve(strict=True)
        if not self.root.is_dir() or self.root.is_symlink():
            raise ValueError("shard source must be a real directory")
        manifest_path = self.root / _MANIFEST
        if (
            manifest_path.is_symlink()
            or manifest_path.stat().st_size > _MAX_MANIFEST_BYTES
        ):
            raise ValueError("invalid or oversized shard manifest")
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("shard manifest must be a JSON object")
        self.manifest = ShardManifest.from_payload(payload)
        if expected_dataset_fingerprint is not None and (
            expected_dataset_fingerprint != self.manifest.dataset_fingerprint
        ):
            raise ValueError("shard dataset identity mismatch")
        if expected_split_identity is not None and (
            expected_split_identity != self.manifest.split_identity
        ):
            raise ValueError("shard split identity mismatch")
        self._budget = budget
        self._schema = _schema_from_manifest(self.manifest)
        declared_schema = [
            {
                "name": field.name,
                "logical_type": str(field.type),
                "nullable": field.nullable,
            }
            for field in self._schema
        ]
        if declared_schema != self.manifest.columns:
            raise ValueError("shard schema metadata does not match its Arrow schema")
        if schema_hash(self.manifest.columns) != self.manifest.schema_fingerprint:
            raise ValueError("shard schema fingerprint mismatch")
        self._verify_files()

    @property
    def schema(self) -> pa.Schema:
        return self._schema

    @property
    def row_count(self) -> int:
        return self.manifest.row_count

    @property
    def partition_identity(self) -> str:
        return self.manifest.partition_identity

    def _verify_files(self) -> None:
        ordered_names = [entry.name for entry in self.manifest.shards]
        canonical_names = [
            f"part-{index:06d}.parquet" for index in range(len(ordered_names))
        ]
        if ordered_names != canonical_names:
            raise ValueError("shard manifest entries are missing or out of order")
        expected_names = {_MANIFEST, *(entry.name for entry in self.manifest.shards)}
        actual_names = {item.name for item in self.root.iterdir()}
        if actual_names != expected_names:
            raise ValueError("shard collection contains missing or unexpected files")
        total_rows = 0
        for entry in self.manifest.shards:
            if entry.rows > self.manifest.rows_per_shard:
                raise ValueError(f"shard exceeds row limit: {entry.name}")
            path = self.root / entry.name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"invalid shard file: {entry.name}")
            if (
                path.stat().st_size != entry.size_bytes
                or _sha256_file(path) != entry.sha256
            ):
                raise ValueError(f"shard integrity check failed: {entry.name}")
            parquet = pq.ParquetFile(path, pre_buffer=False)
            if not parquet.schema_arrow.equals(self._schema, check_metadata=False):
                raise ValueError(f"shard schema mismatch: {entry.name}")
            if parquet.metadata.num_rows != entry.rows:
                raise ValueError(f"shard row count mismatch: {entry.name}")
            total_rows += entry.rows
        if total_rows != self.manifest.row_count:
            raise ValueError("shard total row count mismatch")
        if bool(self.manifest.shards) != (self.manifest.row_count > 0):
            raise ValueError("empty partition manifest is inconsistent")

    def iter_batches(
        self, batch_size: int, columns: Sequence[str] | None = None
    ) -> Iterator[pa.RecordBatch]:
        self._verify_files()
        if batch_size < 1 or batch_size > self.manifest.max_batch_rows:
            raise ValueError(
                f"batch_size must be between 1 and {self.manifest.max_batch_rows}"
            )
        selected = list(columns) if columns is not None else self._schema.names
        if not selected:
            raise ValueError("at least one projected column is required")
        if len(selected) != len(set(selected)):
            raise ValueError("projection contains duplicate columns")
        missing = [name for name in selected if name not in self._schema.names]
        if missing:
            raise ValueError(f"projection contains unknown columns: {missing}")
        if self._budget is not None:
            cap = int(self._budget.memory_gb * 1024**3 * 0.7)
            if self.manifest.max_batch_bytes > cap:
                raise ValueError(
                    "source batch byte cap exceeds ResourceBudget admission"
                )
        for entry in self.manifest.shards:
            parquet = pq.ParquetFile(self.root / entry.name, pre_buffer=False)
            for batch in parquet.iter_batches(
                batch_size=batch_size,
                columns=selected,
                use_threads=False,
            ):
                if batch.nbytes > self.manifest.max_batch_bytes:
                    raise ValueError(
                        "decoded Arrow batch exceeded the shard manifest byte cap"
                    )
                yield batch


def verify_shard_collection(
    root: Path,
    *,
    budget: ResourceBudget | None = None,
    expected_dataset_fingerprint: str | None = None,
    expected_split_identity: str | None = None,
) -> ShardManifest:
    """Verify collection contents and return the validated manifest."""
    return ParquetShardBatchSource(
        root,
        budget=budget,
        expected_dataset_fingerprint=expected_dataset_fingerprint,
        expected_split_identity=expected_split_identity,
    ).manifest
