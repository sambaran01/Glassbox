"""Streaming content and schema identities for Parquet and source files."""

from __future__ import annotations

import codecs
import hashlib
from pathlib import Path

from glassbox.engine.fingerprints import (
    dataset_hash as dataset_hash,
)
from glassbox.engine.fingerprints import (
    parquet_schema as parquet_schema,
)
from glassbox.engine.fingerprints import (
    schema_hash as schema_hash,
)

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
