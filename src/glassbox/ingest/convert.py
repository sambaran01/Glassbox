"""Streaming CSV normalization and bounded, column-specific type retries."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from glassbox.core.errors import DataError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.ingest.formats import TrailingSummaryRow

_COLUMN_ERROR = re.compile(r'Error when converting column "([^"]+)"')
_VALUE_ERROR = re.compile(r'Could not convert string "((?:[^"]|"")*)"')
_LINE_ERROR = re.compile(r"CSV Error on Line: (\d+)")


@dataclass
class ConversionResult:
    """Explicit conversion decisions and rejected-record evidence."""

    fallback_columns: list[dict[str, object]] = field(default_factory=list)
    all_varchar: bool = False
    malformed_rows: int = 0
    malformed_examples: list[dict[str, object]] = field(default_factory=list)
    footer_rows: list[TrailingSummaryRow] = field(default_factory=list)
    expected_rows: int = 0
    last_error: str | None = None


def _escaped(value: str, limit: int) -> str:
    return json.dumps(value[:limit], ensure_ascii=True)[1:-1]


def _write_filtered_csv(
    source: Path,
    destination: Path,
    footer_count: int,
    *,
    lenient: bool,
) -> tuple[int, list[dict[str, object]], list[TrailingSummaryRow], int]:
    """Stream records through csv.reader, omitting footer and malformed rows."""
    malformed = 0
    examples: list[dict[str, object]] = []
    removed: list[TrailingSummaryRow] = []
    accepted_count = 0
    with source.open("r", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.reader(input_stream, strict=not lenient)
        try:
            header = next(reader)
        except (StopIteration, csv.Error) as exc:
            raise DataError("CSV header is malformed or missing") from exc
        width = len(header)
        with destination.open("w", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            writer.writerow(header)
            records: list[tuple[int, list[str], str]] = []
            while True:
                start_line = reader.line_num + 1
                try:
                    row = next(reader)
                except StopIteration:
                    break
                except csv.Error as exc:
                    malformed += 1
                    if len(examples) < 20:
                        examples.append(
                            {
                                "line_number": reader.line_num,
                                "text": _escaped(str(exc), 120),
                            }
                        )
                    if not lenient:
                        raise DataError(
                            f"Malformed CSV at line {reader.line_num}: {exc}"
                        ) from exc
                    continue
                raw = ",".join(row)
                if len(row) != width:
                    malformed += 1
                    if len(examples) < 20:
                        examples.append(
                            {
                                "line_number": start_line,
                                "text": _escaped(raw, 120),
                            }
                        )
                    if not lenient:
                        raise DataError(
                            f"Malformed CSV row at line {start_line}: expected "
                            f"{width} fields, found {len(row)}"
                        )
                    continue
                records.append((start_line, row, raw))
                # Keep only the last footer_count rows pending. The writer is
                # streamed and its memory use is bounded by the footer size.
                if len(records) > footer_count:
                    _, accepted, _ = records.pop(0)
                    writer.writerow(accepted)
                    accepted_count += 1
            if footer_count:
                if len(records) != footer_count:
                    raise DataError(
                        "CSV footer changed between detection and conversion"
                    )
                for line, row, raw in records:
                    removed.append(
                        TrailingSummaryRow(
                            line_number=line,
                            escaped_text=_escaped(raw, 120),
                            non_empty_fields=sum(bool(value.strip()) for value in row),
                            fill_ratio=sum(bool(value.strip()) for value in row)
                            / width,
                        )
                    )
            return malformed, examples, removed, accepted_count


def _copy(
    engine: DuckDBEngine,
    src: Path,
    dst: Path,
    *,
    null_tokens: list[str],
    types: dict[str, str] | None = None,
    all_varchar: bool = False,
) -> None:
    destination = "'" + str(dst.absolute()).replace("'", "''") + "'"
    source = str(src.absolute())
    tokens = list(dict.fromkeys(null_tokens))
    options = [
        "auto_detect=true",
        "header=true",
        "delim=','",
        "sample_size=4096",
        "strict_mode=true",
        "ignore_errors=false",
        "nullstr=?",
    ]
    parameters: list[object] = [source, tokens]
    if all_varchar:
        options.append("all_varchar=true")
    elif types:
        options.append("types=?")
        parameters.append(types)
    sql = (
        "COPY (SELECT * FROM read_csv(?, "
        + ", ".join(options)
        + ")) TO "
        + destination
        + " (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 131072)"
    )
    try:
        engine.connection.execute(sql, parameters)
    except duckdb.Error as exc:
        raise DataError(str(exc)) from exc


def convert_csv_to_parquet(
    source: Path,
    destination: Path,
    engine: DuckDBEngine,
    *,
    null_tokens: list[str],
    lenient: bool = False,
    footer_rows: list[TrailingSummaryRow] | None = None,
    staging_dir: Path | None = None,
) -> ConversionResult:
    """Convert CSV with one streamed preparation pass and at most ten retries."""
    result = ConversionResult(footer_rows=list(footer_rows or []))
    input_path = source
    prepared: Path | None = None
    if result.footer_rows or lenient:
        if staging_dir is None:
            raise DataError("CSV filtering requires a staging directory")
        prepared = staging_dir / "filtered.csv"
        (
            result.malformed_rows,
            result.malformed_examples,
            result.footer_rows,
            result.expected_rows,
        ) = _write_filtered_csv(
            source,
            prepared,
            len(result.footer_rows),
            lenient=lenient,
        )
        input_path = prepared

    overrides: dict[str, str] = {}
    for _ in range(10):
        destination.unlink(missing_ok=True)
        try:
            _copy(
                engine,
                input_path,
                destination,
                null_tokens=null_tokens,
                types=overrides,
            )
            return result
        except DataError as exc:
            message = str(exc)
            result.last_error = message
            match = _COLUMN_ERROR.search(message)
            if not match:
                break
            column = match.group(1)
            if column in overrides:
                break
            value_match = _VALUE_ERROR.search(message)
            line_match = _LINE_ERROR.search(message)
            overrides[column] = "VARCHAR"
            result.fallback_columns.append(
                {
                    "column": column,
                    "value": _escaped(value_match.group(1).replace('""', '"'), 100)
                    if value_match
                    else None,
                    "inferred_type": _type_from_error(message, column),
                    "line_number": int(line_match.group(1)) if line_match else None,
                    "reason": message.splitlines()[0],
                    "raw_error": message[:2000],
                }
            )
    # Global VARCHAR is deliberately the last-resort path and is recorded.
    destination.unlink(missing_ok=True)
    result.all_varchar = True
    _copy(
        engine,
        input_path,
        destination,
        null_tokens=null_tokens,
        all_varchar=True,
    )
    return result


def _type_from_error(message: str, column: str) -> str | None:
    match = re.search(
        rf"Column {re.escape(column)} is being converted as type ([^\r\n]+)",
        message,
    )
    return match.group(1).strip() if match else None
