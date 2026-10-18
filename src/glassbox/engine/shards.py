"""Bounded, atomic publication of registered Parquet dataset partitions."""

from __future__ import annotations

import base64
import hashlib
import shutil
import time
import uuid
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.core.budget import ResourceBudget
from glassbox.core.staging import (
    create_staging_directory,
    remove_staging_metadata,
    rename_staged_directory,
)
from glassbox.engine.batches import (
    ShardEntry,
    ShardManifest,
    _canonical,
    _sha256_file,
    verify_shard_collection,
)
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.engine.types import DatasetRef

_WRITER_VERSION = "1"


def _field_width(field: pa.Field) -> int:
    """Conservative working width per row for supported Arrow scalar fields."""
    data_type = field.type
    if pa.types.is_boolean(data_type):
        return 2
    if pa.types.is_integer(data_type) or pa.types.is_floating(data_type):
        return max(1, int(data_type.bit_width) // 8) + 1
    if pa.types.is_decimal(data_type):
        return max(16, int(data_type.bit_width) // 8) + 1
    if pa.types.is_timestamp(data_type) or pa.types.is_duration(data_type):
        return 9
    if pa.types.is_date(data_type) or pa.types.is_time(data_type):
        return 9
    if pa.types.is_string(data_type) or pa.types.is_large_string(data_type):
        # A conservative admission estimate, not a claim about a maximum value.
        return 1028
    if pa.types.is_binary(data_type) or pa.types.is_large_binary(data_type):
        return 1028
    if pa.types.is_dictionary(data_type):
        return _field_width(pa.field(field.name, data_type.value_type))
    raise ValueError(f"unsupported nested or extension column type: {data_type}")


def _requested_batch_rows(
    schema: pa.Schema,
    requested: int,
    max_batch_bytes: int,
    budget: ResourceBudget,
) -> int:
    if requested < 1:
        raise ValueError("batch_rows must be positive")
    if max_batch_bytes < 1024:
        raise ValueError("max_batch_bytes must be at least 1024")
    admission_cap = int(budget.memory_gb * 1024**3 * 0.7)
    if max_batch_bytes > admission_cap:
        raise ValueError("max_batch_bytes exceeds 70% of the configured memory budget")
    estimated_row_bytes = sum(_field_width(field) for field in schema) + 8
    safe_rows = max_batch_bytes // estimated_row_bytes
    if safe_rows < 1:
        raise ValueError(
            "one estimated row exceeds the configured Arrow batch byte budget"
        )
    return min(requested, safe_rows)


def write_parquet_shards(
    source: DatasetRef,
    output_dir: Path,
    *,
    dataset_fingerprint: str,
    split_identity: str,
    partition_role: str,
    partition_identity: str,
    budget: ResourceBudget,
    rows_per_shard: int = 100_000,
    batch_rows: int = 8_192,
    max_batch_bytes: int = 64 * 1024**2,
    row_indices: np.ndarray[tuple[int, ...], np.dtype[np.int64]] | None = None,
) -> ShardManifest:
    """Write an existing full dataset or explicit split partition to shards.

    Explicit partition indices are never generated here. Selected rows are
    emitted in ascending original Parquet row number, matching Glassbox's
    current indexed training reader.
    """
    started = time.monotonic()

    def check_time() -> None:
        if time.monotonic() - started > budget.time_minutes * 60:
            raise TimeoutError("shard writing exceeded the configured time budget")

    if not rows_per_shard > 0:
        raise ValueError("rows_per_shard must be positive")
    if not dataset_fingerprint or len(dataset_fingerprint) != 64:
        raise ValueError("dataset_fingerprint must be a SHA-256 identity")
    if not split_identity or not partition_identity:
        raise ValueError("existing split and partition identities are required")
    if not partition_role or len(partition_role) > 32:
        raise ValueError("partition_role must be a non-empty short label")
    source_path = source.path.resolve(strict=True)
    if dataset_hash(source_path) != dataset_fingerprint:
        raise ValueError("registered dataset fingerprint does not match source")
    check_time()
    schema_description = parquet_schema(source_path)
    source_schema_hash = schema_hash(schema_description)
    parquet = pq.ParquetFile(source_path, pre_buffer=False)
    schema = parquet.schema_arrow
    bounded_rows = _requested_batch_rows(schema, batch_rows, max_batch_bytes, budget)
    selected_sorted: np.ndarray[tuple[int, ...], np.dtype[np.int64]] | None = None
    indices_digest: str | None = None
    if row_indices is not None:
        indices = np.asarray(row_indices, dtype=np.int64)
        index_bytes = int(indices.nbytes)
        if index_bytes * 3 > int(budget.memory_gb * 1024**3 * 0.07):
            raise ValueError("partition row-index vector exceeds its resource budget")
        if len(indices) and (
            bool(np.any(indices < 0))
            or bool(np.any(indices >= parquet.metadata.num_rows))
        ):
            raise ValueError("partition row index is outside the registered dataset")
        if len(np.unique(indices)) != len(indices):
            raise ValueError("partition row indices must not contain duplicates")
        indices_digest = hashlib.sha256(indices.tobytes()).hexdigest()
        selected_sorted = np.sort(indices)
    expected_rows = (
        int(len(row_indices)) if row_indices is not None else parquet.metadata.num_rows
    )
    destination = output_dir.expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(
            f"refusing to replace existing shard collection: {destination}"
        )
    # Output is a second copy of the registered data. This preflight is a lower
    # bound because compression and metadata can change its exact size.
    free_bytes = shutil.disk_usage(destination.parent).free
    required_bytes = source_path.stat().st_size
    if free_bytes < required_bytes:
        raise OSError(
            f"insufficient free space for shard publication: need at least "
            f"{required_bytes} bytes, have {free_bytes}"
        )

    operation_id = uuid.uuid4().hex
    stage = create_staging_directory(
        destination.parent,
        kind="shards",
        destination=destination,
        operation_id=operation_id,
    )
    entries: list[ShardEntry] = []
    total_rows = 0
    source_offset = 0
    shard_number = 0
    shard_rows = 0
    writer: pq.ParquetWriter | None = None
    shard_path: Path | None = None

    def close_shard() -> None:
        nonlocal writer, shard_path, shard_rows, shard_number
        if writer is None or shard_path is None:
            return
        writer.close()
        entries.append(
            ShardEntry(
                name=shard_path.name,
                rows=shard_rows,
                size_bytes=shard_path.stat().st_size,
                sha256=_sha256_file(shard_path),
            )
        )
        writer = None
        shard_path = None
        shard_rows = 0
        shard_number += 1

    def write_batch(batch: pa.RecordBatch) -> None:
        nonlocal writer, shard_path, shard_rows, total_rows
        offset = 0
        while offset < batch.num_rows:
            if writer is None:
                shard_path = stage / f"part-{shard_number:06d}.parquet"
                writer = pq.ParquetWriter(
                    shard_path, schema, compression="zstd", use_dictionary=True
                )
            take = min(rows_per_shard - shard_rows, batch.num_rows - offset)
            piece = batch.slice(offset, take)
            writer.write_batch(piece, row_group_size=min(take, 131_072))
            shard_rows += take
            total_rows += take
            offset += take
            if shard_rows == rows_per_shard:
                close_shard()

    try:
        for batch in parquet.iter_batches(batch_size=bounded_rows, use_threads=False):
            check_time()
            if batch.nbytes > max_batch_bytes:
                raise ValueError(
                    "decoded source batch exceeded max_batch_bytes; reduce batch_rows "
                    "or increase the explicit byte cap within ResourceBudget"
                )
            if selected_sorted is None:
                write_batch(batch)
            else:
                end = source_offset + batch.num_rows
                start_pos = int(
                    np.searchsorted(selected_sorted, source_offset, side="left")
                )
                end_pos = int(np.searchsorted(selected_sorted, end, side="left"))
                if end_pos > start_pos:
                    offsets = selected_sorted[start_pos:end_pos] - source_offset
                    selected = batch.take(pa.array(offsets, type=pa.int64()))
                    write_batch(selected)
            source_offset += batch.num_rows
        close_shard()
        if total_rows != expected_rows:
            raise ValueError(
                "partition row count mismatch: "
                f"expected {expected_rows}, wrote {total_rows}"
            )
        if dataset_hash(source_path) != dataset_fingerprint:
            raise ValueError(
                "registered dataset changed while shards were being written"
            )
        check_time()
        manifest_payload: dict[str, object] = {
            "schema_version": 1,
            "dataset_fingerprint": dataset_fingerprint,
            "schema_fingerprint": source_schema_hash,
            "split_identity": split_identity,
            "partition_role": partition_role,
            "partition_identity": partition_identity,
            "selected_row_indices_sha256": indices_digest,
            "row_count": total_rows,
            "columns": schema_description,
            "arrow_schema_ipc_base64": base64.b64encode(
                schema.serialize().to_pybytes()
            ).decode("ascii"),
            "row_order_contract": "ascending_source_row_number",
            "max_batch_bytes": max_batch_bytes,
            "max_batch_rows": bounded_rows,
            "rows_per_shard": rows_per_shard,
            "resource_budget": {
                "memory_gb": budget.memory_gb,
                "threads": budget.threads,
                "time_minutes": budget.time_minutes,
            },
            "creation_provenance": {
                "component": "glassbox.engine.shards.write_parquet_shards",
                "writer_version": _WRITER_VERSION,
            },
            "writer_version": _WRITER_VERSION,
            "shards": [entry.model_dump(mode="json") for entry in entries],
        }
        manifest_payload["integrity_sha256"] = hashlib.sha256(
            _canonical(manifest_payload)
        ).hexdigest()
        manifest_path = stage / "manifest.json"
        manifest_path.write_bytes(_canonical(manifest_payload) + b"\n")
        verified = verify_shard_collection(
            stage,
            budget=budget,
            expected_dataset_fingerprint=dataset_fingerprint,
            expected_split_identity=split_identity,
        )
        # Same-volume rename; unlike replace, rename refuses to overwrite a
        # destination created by another process after our initial check.
        rename_staged_directory(stage, destination)
        remove_staging_metadata(stage)
        return verified
    except Exception:
        if writer is not None:
            writer.close()
        # The stage was created by this operation and is still unpublished.
        if stage.exists():
            shutil.rmtree(stage)
        remove_staging_metadata(stage)
        raise
