"""Streaming content and schema identities for Parquet and source files."""

from __future__ import annotations

import codecs
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

LOGICAL_BATCH_ROWS = 65_536
HASH_BLOCK_BYTES = 1024 * 1024


def source_sha256(path: Path, *, validate_utf8: bool = False) -> str:
    """Hash a source file in bounded blocks, optionally validating CSV UTF-8."""
    return _source_hash(path, validate_utf8=validate_utf8)[0]


def source_sha256_with_line_count(
    path: Path, *, validate_utf8: bool = False
) -> tuple[str, int]:
    """Return the source digest and physical line count in the same pass."""
    return _source_hash(path, validate_utf8=validate_utf8)


def _source_hash(path: Path, *, validate_utf8: bool) -> tuple[str, int]:
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")() if validate_utf8 else None
    newline_count = 0
    last_byte = b""
    with path.open("rb") as stream:
        while block := stream.read(HASH_BLOCK_BYTES):
            digest.update(block)
            newline_count += block.count(b"\n")
            last_byte = block[-1:]
            if decoder is not None:
                try:
                    decoder.decode(block)
                except UnicodeDecodeError as exc:
                    raise ValueError("CSV input is not valid UTF-8") from exc
    if decoder is not None:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise ValueError("CSV input is not valid UTF-8") from exc
    return digest.hexdigest(), newline_count + int(last_byte not in (b"", b"\n"))


def parquet_schema(path: Path) -> list[dict[str, object]]:
    """Return ordered names, Arrow logical types, and nullability."""
    schema = pq.read_schema(path)
    return [
        {
            "name": field.name,
            "logical_type": str(field.type),
            "nullable": field.nullable,
        }
        for field in schema
    ]


def schema_hash(schema: list[dict[str, object]]) -> str:
    """Hash the ordered list of column names, logical types, and nullability."""
    canonical = [
        (str(column["name"]), str(column["logical_type"]), bool(column["nullable"]))
        for column in schema
    ]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _array_bytes(name: str, array: pa.Array) -> bytes:
    if pa.types.is_dictionary(array.type):
        array = array.cast(array.type.value_type)
    field = pa.field(name, array.type, nullable=True)
    batch = pa.RecordBatch.from_arrays([array], schema=pa.schema([field]))
    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, batch.schema) as writer:
        writer.write_batch(batch)
    return cast(bytes, sink.getvalue().to_pybytes())


def _logical_batches(
    path: Path, batch_rows: int, reader_batch_rows: int | None = None
) -> Iterator[list[pa.Array]]:
    # pre_buffer=True retains column chunks for the whole file; disabling it is
    # essential for bounded-memory hashing on large Parquet inputs.
    parquet = pq.ParquetFile(path, pre_buffer=False)
    columns = len(parquet.schema_arrow)
    pending: list[list[pa.Array]] = [[] for _ in range(columns)]
    buffered = 0
    for record in parquet.iter_batches(
        batch_size=reader_batch_rows or batch_rows, use_threads=False
    ):
        offset = 0
        while offset < record.num_rows:
            take = min(batch_rows - buffered, record.num_rows - offset)
            for index in range(columns):
                pending[index].append(record.column(index).slice(offset, take))
            buffered += take
            offset += take
            if buffered == batch_rows:
                yield [pa.concat_arrays(items) for items in pending]
                pending = [[] for _ in range(columns)]
                buffered = 0
    if buffered:
        yield [pa.concat_arrays(items) for items in pending]


def dataset_hash(path: Path, *, batch_rows: int = LOGICAL_BATCH_ROWS) -> str:
    """Hash logical Parquet contents independent of row-group boundaries."""
    if batch_rows < 1:
        raise ValueError("batch_rows must be positive")
    schema = parquet_schema(path)
    schema_digest = schema_hash(schema)
    digest = hashlib.sha256()
    digest.update(bytes.fromhex(schema_digest))
    names = [str(column["name"]) for column in schema]
    for arrays in _logical_batches(path, LOGICAL_BATCH_ROWS, batch_rows):
        digest.update(len(arrays[0]).to_bytes(8, "big"))
        for name, array in zip(names, arrays, strict=True):
            encoded = _array_bytes(name, array)
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
    return digest.hexdigest()
