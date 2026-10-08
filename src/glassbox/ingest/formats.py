"""Input format detection and boundary validation."""

import codecs
from pathlib import Path
from typing import Literal

from glassbox.core.errors import DataError, MissingFileError

InputFormat = Literal["csv", "parquet"]
_PARQUET_MAGIC = b"PAR1"
_HEADER_BYTES = 64 * 1024


def detect_format(path: str | Path, max_input_gb: float = 20.0) -> InputFormat:
    """Validate a local input file and detect CSV or Parquet by its contents."""
    source = Path(path)
    if not source.exists():
        raise MissingFileError(f"Input file does not exist: {source}")
    if source.is_dir():
        raise DataError("Input path is a directory")
    try:
        if source.is_symlink():
            target = (source.absolute().parent / source.readlink()).resolve(strict=True)
            if not target.is_relative_to(source.absolute().parent.resolve()):
                raise DataError("Input symlink escapes its containing directory")
        resolved = source.absolute()
        size = resolved.stat().st_size
    except OSError as exc:
        raise DataError(f"Could not inspect input file: {exc}") from exc
    if size == 0:
        raise DataError("Input file is empty")
    maximum = int(max_input_gb * 1024**3)
    if size > maximum:
        raise DataError(f"Input file exceeds max_input_gb ({size} > {maximum} bytes)")
    try:
        with resolved.open("rb") as stream:
            head = stream.read(_HEADER_BYTES)
            if len(head) >= len(_PARQUET_MAGIC) and head.startswith(_PARQUET_MAGIC):
                stream.seek(-len(_PARQUET_MAGIC), 2)
                if stream.read() == _PARQUET_MAGIC:
                    return "parquet"
                raise DataError("Parquet file has an invalid footer magic value")
    except OSError as exc:
        raise DataError(f"Could not read input file: {exc}") from exc
    if b"\x00" in head:
        raise DataError("Input appears to be a binary file (NUL byte in first 64 KB)")
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with resolved.open("rb") as stream:
            while block := stream.read(_HEADER_BYTES):
                decoder.decode(block)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError as exc:
        raise DataError("CSV input is not valid UTF-8") from exc
    except OSError as exc:
        raise DataError(f"Could not read input file: {exc}") from exc
    return "csv"
