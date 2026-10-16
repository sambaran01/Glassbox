"""Input format detection and boundary validation."""

import codecs
import csv
import io
import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from glassbox.core.errors import DataError, MissingFileError

InputFormat = Literal["csv", "parquet"]
_PARQUET_MAGIC = b"PAR1"
_HEADER_BYTES = 64 * 1024
_CSV_DELIMITERS = (",", ";", "\t", "|")


@dataclass(frozen=True)
class TrailingSummaryRow:
    """Evidence for one low-fill row at the physical end of a CSV."""

    line_number: int | None
    escaped_text: str
    non_empty_fields: int
    fill_ratio: float
    byte_offset: int | None = None


@dataclass(frozen=True)
class CsvDelimiterEvidence:
    """Bounded evidence used to select a conventional CSV delimiter."""

    delimiter: str
    sample_records: int
    field_count: int
    consistency: float


def _sample_csv_dialect(path: str | Path) -> tuple[str, int, int, float]:
    """Return a delimiter and bounded evidence from consistent record widths."""
    import csv as standard_csv
    from collections import Counter

    source = Path(path)
    delimiters = (",", ";", "\t", "|")
    maximum_records = 256
    candidates: list[tuple[float, int, int, str, int]] = []
    for priority, delimiter in enumerate(delimiters):
        widths: list[int] = []
        try:
            with source.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = standard_csv.reader(stream, delimiter=delimiter, strict=True)
                for row in reader:
                    if row:
                        widths.append(len(row))
                    if len(widths) >= maximum_records:
                        break
        except (OSError, UnicodeDecodeError, standard_csv.Error):
            continue
        if not widths:
            continue
        counts = Counter(widths)
        field_count, consistent_records = counts.most_common(1)[0]
        consistency = consistent_records / len(widths)
        if field_count >= 2 and consistency >= 0.95:
            candidates.append(
                (consistency, field_count, -priority, delimiter, len(widths))
            )
    if candidates:
        consistency, field_count, _, delimiter, sample_records = max(
            candidates, key=lambda candidate: candidate[:3]
        )
        return delimiter, sample_records, field_count, consistency
    return ",", 0, 1, 0.0


def detect_csv_delimiter(path: str | Path) -> CsvDelimiterEvidence:
    """Select a conventional delimiter from consistent bounded record widths.

    Comma remains the compatibility default when no candidate yields at least
    two consistently parsed fields. Each candidate reads at most 256 logical
    records, so dialect detection does not scale with file size.
    """
    delimiter, sample_records, field_count, consistency = _sample_csv_dialect(path)
    return CsvDelimiterEvidence(
        delimiter=delimiter,
        sample_records=sample_records,
        field_count=field_count,
        consistency=consistency,
    )


def normalize_csv_delimiter(
    source: str | Path, destination: str | Path, delimiter: str
) -> None:
    """Stream a non-comma CSV into the comma-delimited ingestion pipeline."""
    if delimiter not in _CSV_DELIMITERS:
        raise DataError("Unsupported CSV delimiter")
    try:
        with Path(source).open("r", encoding="utf-8-sig", newline="") as input_stream:
            reader = csv.reader(input_stream, delimiter=delimiter, strict=True)
            with Path(destination).open(
                "w", encoding="utf-8", newline=""
            ) as output_stream:
                writer = csv.writer(output_stream, delimiter=",", lineterminator="\n")
                writer.writerows(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise DataError(f"Could not normalize CSV delimiter: {exc}") from exc


def detect_trailing_summary_rows(
    path: str | Path,
    *,
    maximum_non_empty_fields: int = 2,
    minimum_data_fill_ratio: float = 0.3,
    physical_line_count: int | None = None,
) -> list[TrailingSummaryRow]:
    """Inspect a bounded tail and flag only contiguous low-fill CSV records.

    The 64 KB tail is parsed conservatively. If it begins inside a quoted or
    otherwise incomplete record, that first fragment is discarded. A 2,000
    record head sample supplies the data fill-rate guard; no middle record is
    ever removed by this detector.
    """
    source = Path(path)
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader)
            width = max(len(header), 1)
            fills: list[float] = []
            for _, row in zip(range(2_000), reader, strict=False):
                fills.append(sum(bool(value.strip()) for value in row) / width)
        median_fill = statistics.median(fills) if fills else 0.0
        if median_fill < minimum_data_fill_ratio:
            return []
        with source.open("rb") as stream:
            file_size = source.stat().st_size
            tail_start = max(0, file_size - _HEADER_BYTES)
            stream.seek(tail_start)
            tail = stream.read(_HEADER_BYTES)
        # A partial physical line at the beginning can invalidate CSV quoting.
        if source.stat().st_size > _HEADER_BYTES and b"\n" in tail:
            skipped = tail.index(b"\n") + 1
            tail_start += skipped
            tail = tail[skipped:]
        text = tail.decode("utf-8")
        physical_lines = text.splitlines(keepends=True)
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        candidates: list[TrailingSummaryRow] = []
        previous_end = 0
        byte_cursor = tail_start
        ends_in_newline = tail.endswith(b"\n")
        for row in reader:
            physical_end = reader.line_num
            physical_record = "".join(physical_lines[previous_end:physical_end])
            raw_line = physical_record.rstrip("\r\n")
            previous_end = physical_end
            byte_offset = byte_cursor
            byte_cursor += len(physical_record.encode("utf-8"))
            non_empty = sum(bool(value.strip()) for value in row)
            ratio = non_empty / width
            line_number = None
            if physical_line_count is not None:
                suffix_start = max(0, byte_offset - tail_start)
                newlines_after = tail[suffix_start:].count(b"\n")
                line_number = (
                    physical_line_count - newlines_after + (1 if ends_in_newline else 0)
                )
            candidates.append(
                TrailingSummaryRow(
                    line_number=line_number,
                    escaped_text=json.dumps(raw_line[:120], ensure_ascii=True)[1:-1],
                    non_empty_fields=non_empty,
                    fill_ratio=ratio,
                    byte_offset=byte_offset,
                )
            )
        selected: list[TrailingSummaryRow] = []
        for item in reversed(candidates):
            if (
                item.non_empty_fields > maximum_non_empty_fields
                or item.fill_ratio >= median_fill
            ):
                break
            selected.append(item)
        return list(reversed(selected))
    except (OSError, UnicodeDecodeError, csv.Error, StopIteration):
        return []


def detect_format(
    path: str | Path,
    max_input_gb: float = 20.0,
    *,
    validate_utf8: bool = True,
) -> InputFormat:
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
    if validate_utf8:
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
