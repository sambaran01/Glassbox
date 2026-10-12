"""Streaming CSV normalization and bounded, column-specific type retries."""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from glassbox.core.errors import DataError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.identifiers import quote_identifier
from glassbox.engine.types import DatasetRef
from glassbox.ingest.formats import TrailingSummaryRow

_COLUMN_ERROR = re.compile(r'Error when converting column "([^"]+)"')
_VALUE_ERROR = re.compile(r'Could not convert string "((?:[^"]|"")*)"')
_LINE_ERROR = re.compile(r"CSV Error on Line: (\d+)")
_STRICT_NUMERIC_PATTERN = (
    r"^(?:[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"
    r"|[+-]?\.[0-9]+(?:[eE][+-]?[0-9]+)?)$"
)
_STRICT_NUMERIC = re.compile(_STRICT_NUMERIC_PATTERN)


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
    interior_rows: list[TrailingSummaryRow] = field(default_factory=list)
    promoted_columns: list[dict[str, object]] = field(default_factory=list)
    promotion_scan_complete: bool = False


def _escaped(value: str, limit: int) -> str:
    return json.dumps(value[:limit], ensure_ascii=True)[1:-1]


def _write_filtered_csv(
    source: Path,
    destination: Path,
    footer_count: int,
    *,
    lenient: bool,
    sample_types: dict[str, str],
    null_tokens: list[str],
) -> tuple[
    int,
    list[dict[str, object]],
    list[TrailingSummaryRow],
    int,
    list[dict[str, object]],
]:
    """Stream records through csv.reader, omitting footer and malformed rows."""
    malformed = 0
    examples: list[dict[str, object]] = []
    removed: list[TrailingSummaryRow] = []
    accepted_count = 0
    fallback_columns: dict[str, dict[str, object]] = {}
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
                    line_number, accepted, _ = records.pop(0)
                    non_empty: list[tuple[int, str, str]] = []
                    for index, (column, value) in enumerate(
                        zip(header, accepted, strict=False)
                    ):
                        if value.strip():
                            non_empty.append((index, column, value))
                            if len(non_empty) > 2:
                                break
                    # Summary-like rows are the likely source of a conflict
                    # that would otherwise force a failed full COPY. Dense
                    # rows remain covered by DuckDB's bounded targeted retry.
                    for index, column, value in non_empty:
                        inferred_type = sample_types.get(column, "").upper()
                        if (
                            column in fallback_columns
                            or value in null_tokens
                            or not _is_numeric_type(inferred_type)
                            or _matches_sampled_numeric_type(value, inferred_type)
                        ):
                            continue
                        fallback_columns[column] = {
                            "column": column,
                            "value": _escaped(value, 100),
                            "inferred_type": inferred_type,
                            "line_number": line_number,
                            "reason": (
                                "A streamed value conflicts with the sampled "
                                f"{inferred_type} type in column {index}"
                            ),
                            "raw_error": None,
                        }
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
            return (
                malformed,
                examples,
                removed,
                accepted_count,
                list(fallback_columns.values()),
            )


def _is_numeric_type(dtype: str) -> bool:
    return any(
        token in dtype
        for token in ("INT", "FLOAT", "DOUBLE", "REAL", "DECIMAL", "HUGEINT")
    )


def _matches_sampled_numeric_type(value: str, dtype: str) -> bool:
    try:
        if "INT" in dtype and "POINT" not in dtype and "DECIMAL" not in dtype:
            int(value)
        else:
            float(value)
        return True
    except ValueError:
        return False


def _sample_types(
    engine: DuckDBEngine, source: Path, null_tokens: list[str]
) -> dict[str, str]:
    sql = (
        "DESCRIBE SELECT * FROM read_csv(?, auto_detect=true, header=true, "
        "delim=',', sample_size=4096, nullstr=?)"
    )
    try:
        rows = engine.connection.execute(
            sql, [str(source.absolute()), list(dict.fromkeys(null_tokens))]
        ).fetchall()
    except duckdb.Error:
        # The bounded CSV pass remains authoritative for malformed records;
        # let lenient cleanup or COPY provide the typed conversion diagnostic.
        return {}
    return {str(row[0]): str(row[1]) for row in rows}


def _median_fill_ratio(source: Path, sample_rows: int = 2_000) -> tuple[int, float]:
    """Measure median fill over a bounded head sample for sparse-row checks."""
    import statistics

    with source.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader)
        width = max(1, len(header))
        ratios = [
            sum(bool(value.strip()) for value in row) / width
            for _, row in zip(range(sample_rows), reader, strict=False)
        ]
    return width, statistics.median(ratios) if ratios else 0.0


def _copy_prefix(source: Path, destination: Path, byte_count: int) -> None:
    """Copy the unchanged CSV prefix, omitting a parsed contiguous tail."""
    copied = 0
    with source.open("rb") as input_stream, destination.open("wb") as output_stream:
        while copied < byte_count:
            block = input_stream.read(min(1024 * 1024, byte_count - copied))
            if not block:
                raise DataError("CSV source changed while removing its footer")
            output_stream.write(block)
            copied += len(block)
    if copied != byte_count:
        raise DataError("CSV footer boundary was not copied exactly")


def _sparse_rejected_records(
    source: Path,
    line_number: int,
    column: str,
    inferred_type: str,
    *,
    width: int,
    median_fill: float,
    null_tokens: list[str],
) -> list[TrailingSummaryRow]:
    """Resolve a typed-read rejection into all sparse conflicts for its column.

    DuckDB supplies the rejected column and inferred type. One streaming CSV
    pass then identifies every record whose value in that column conflicts
    with that type and satisfies the sparse-row thresholds. Batching these
    rejected rows prevents a full-file conversion retry per summary record.
    The DuckDB-reported line must match a detected conflict (allowing its
    documented diagnostic offset) before any row is removed.
    """
    if median_fill < 0.3:
        return []
    with source.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader)
        try:
            column_index = header.index(column)
        except ValueError:
            return []
        sparse: list[TrailingSummaryRow] = []
        rejection_matches = False
        null_values = set(null_tokens)
        while True:
            start = reader.line_num + 1
            try:
                row = next(reader)
            except StopIteration:
                break
            end = reader.line_num
            count = sum(bool(value.strip()) for value in row)
            ratio = count / max(width, 1)
            conflicting = (
                len(row) == width
                and column_index < len(row)
                and bool(row[column_index].strip())
                and row[column_index].strip() not in null_values
                and not _matches_sampled_numeric_type(row[column_index], inferred_type)
            )
            if count <= 2 and ratio < 0.05 and conflicting:
                if start - 2 <= line_number <= end + 2:
                    rejection_matches = True
                sparse.append(
                    TrailingSummaryRow(
                        line_number=start,
                        escaped_text=_escaped(",".join(row), 120),
                        non_empty_fields=count,
                        fill_ratio=ratio,
                    )
                )
                if len(sparse) > 1000:
                    return sparse
        return sparse if rejection_matches else []


def _filter_line_numbers(
    source: Path,
    destination: Path,
    line_numbers: set[int],
) -> int:
    """Stream-copy a CSV while omitting the exact rejected logical records."""
    removed = 0
    with source.open("r", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.reader(input_stream, strict=True)
        with destination.open("w", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            header = next(reader)
            writer.writerow(header)
            while True:
                start = reader.line_num + 1
                try:
                    row = next(reader)
                except StopIteration:
                    break
                if start not in line_numbers:
                    writer.writerow(row)
                else:
                    removed += 1
    return removed


def _filter_sparse_rejected_records(
    source: Path,
    destination: Path,
    line_number: int,
    column: str,
    inferred_type: str,
    *,
    width: int,
    median_fill: float,
    null_tokens: list[str],
    sample_types: dict[str, str],
) -> tuple[list[TrailingSummaryRow], int, list[dict[str, object]]]:
    """Filter sparse typed conflicts and inspect sampled VARCHARs in one pass."""
    if median_fill < 0.3:
        return [], 0, []
    removed: list[TrailingSummaryRow] = []
    removed_count = 0
    rejection_matches = False
    too_many = False
    null_values = set(null_tokens)
    with source.open("r", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.reader(input_stream, strict=True)
        header = next(reader)
        try:
            column_index = header.index(column)
        except ValueError:
            return [], 0, []
        promotion_indices = {
            index: name
            for index, name in enumerate(header)
            if sample_types.get(name, "").upper() == "VARCHAR"
        }
        typed_columns = {
            index: (name, dtype)
            for index, name in enumerate(header)
            if _is_numeric_type(dtype := sample_types.get(name, ""))
        }
        non_null_values = dict.fromkeys(promotion_indices.values(), 0)
        non_numeric_values = dict.fromkeys(promotion_indices.values(), False)
        with destination.open("w", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            writer.writerow(header)
            while True:
                start = reader.line_num + 1
                try:
                    row = next(reader)
                except StopIteration:
                    break
                end = reader.line_num
                count = 0
                non_empty: list[tuple[int, str]] = []
                promotion_values: list[tuple[str, str]] = []
                for index, value in enumerate(row):
                    if not value.strip():
                        continue
                    count += 1
                    if count <= 2:
                        non_empty.append((index, value))
                    candidate = promotion_indices.get(index)
                    if candidate is not None and value not in null_values:
                        promotion_values.append((candidate, value))
                ratio = count / max(width, 1)
                sparse_shape = len(row) == width and count <= 2 and ratio < 0.05
                conflicts: set[str] = set()
                if sparse_shape:
                    for index, value in non_empty:
                        typed_column = typed_columns.get(index)
                        if (
                            typed_column is not None
                            and value.strip() not in null_values
                            and not _matches_sampled_numeric_type(
                                value, typed_column[1]
                            )
                        ):
                            conflicts.add(typed_column[0])
                rejected_value = row[column_index] if column_index < len(row) else ""
                rejection_conflict = (
                    bool(rejected_value.strip())
                    and rejected_value.strip() not in null_values
                    and not _matches_sampled_numeric_type(rejected_value, inferred_type)
                )
                sparse = bool(conflicts)
                if sparse:
                    if (
                        start - 2 <= line_number <= end + 2
                        and column in conflicts
                        and rejection_conflict
                    ):
                        rejection_matches = True
                    removed.append(
                        TrailingSummaryRow(
                            line_number=start,
                            escaped_text=_escaped(",".join(row), 120),
                            non_empty_fields=count,
                            fill_ratio=ratio,
                        )
                    )
                    removed_count += 1
                    if len(removed) > 1000:
                        too_many = True
                        break
                else:
                    writer.writerow(row)
                    for name, value in promotion_values:
                        non_null_values[name] += 1
                        if not _STRICT_NUMERIC.fullmatch(value.strip()):
                            non_numeric_values[name] = True
    if too_many:
        destination.unlink(missing_ok=True)
        return removed, removed_count, []
    if not rejection_matches:
        destination.unlink(missing_ok=True)
        return [], 0, []
    promotions = [
        {
            "column": name,
            "inferred_type": "DOUBLE",
            "non_null_values": count,
            "numeric_values": count,
            "coverage": 1.0,
            "reason": "Every non-null value matched the strict numeric pattern",
        }
        for name, count in non_null_values.items()
        if count and not non_numeric_values[name]
    ]
    return removed, removed_count, promotions


def promote_numeric_varchars(
    engine: DuckDBEngine, parquet_path: Path, temp_dir: Path
) -> list[dict[str, object]]:
    """Promote only fully numeric VARCHAR columns, preserving leading-zero codes."""
    schema = engine.schema(DatasetRef(path=parquet_path))
    candidates = [(name, dtype) for name, dtype in schema if dtype.upper() == "VARCHAR"]
    if not candidates:
        return []
    expressions = []
    parameters: list[object] = []
    for index, (name, _dtype) in enumerate(candidates):
        quoted = quote_identifier(name)
        expressions.extend(
            [
                f"COUNT({quoted}) AS c{index}",
                f"COUNT(*) FILTER (WHERE {quoted} IS NOT NULL AND NOT "
                f"regexp_full_match(trim(CAST({quoted} AS VARCHAR)), ?)) AS x{index}",
            ]
        )
        parameters.append(_STRICT_NUMERIC_PATTERN)
    sql = "SELECT " + ", ".join(expressions) + " FROM read_parquet(?)"
    # The path is a bound value; aliases are generated constants.
    parameters.append(str(parquet_path))
    try:
        row = engine.connection.execute(sql, parameters).fetchone()
    except duckdb.Error as error:
        raise DataError(f"Could not inspect sparse numeric columns: {error}") from error
    if row is None:
        raise DataError("Sparse numeric promotion query returned no coverage row")
    eligible: list[dict[str, object]] = []
    for index, (name, _dtype) in enumerate(candidates):
        non_null = int(row[index * 2] or 0)
        failures = int(row[index * 2 + 1] or 0)
        if non_null and failures == 0:
            eligible.append(
                {
                    "column": name,
                    "inferred_type": "DOUBLE",
                    "non_null_values": non_null,
                    "numeric_values": non_null,
                    "coverage": 1.0,
                    "reason": "Every non-null value matched the strict numeric pattern",
                }
            )
    if not eligible:
        return []
    promoted = {str(item["column"]) for item in eligible}
    projections = []
    for name, _dtype in schema:
        quoted = quote_identifier(name)
        projections.append(
            f"TRY_CAST({quoted} AS DOUBLE) AS {quoted}" if name in promoted else quoted
        )
    rewritten = temp_dir / "promoted.parquet"
    destination_sql = "'" + str(rewritten.absolute()).replace("'", "''") + "'"
    try:
        engine.connection.execute(
            "COPY (SELECT " + ", ".join(projections) + " FROM read_parquet(?)) "
            "TO "
            + destination_sql
            + " (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 131072)",
            [str(parquet_path)],
        )
    except duckdb.Error as error:
        raise DataError(f"Could not promote sparse numeric columns: {error}") from error
    shutil.move(rewritten, parquet_path)
    return eligible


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


def _copy_collecting_rejections(
    engine: DuckDBEngine,
    source: Path,
    destination: Path,
    *,
    null_tokens: list[str],
    width: int,
    median_fill: float,
) -> list[TrailingSummaryRow] | None:
    """Convert once while collecting typed rejects for sparse-row validation."""
    scan_table = "glassbox_ingest_reject_scans"
    errors_table = "glassbox_ingest_reject_errors"
    engine.connection.execute(f"DROP TABLE IF EXISTS {scan_table}")
    engine.connection.execute(f"DROP TABLE IF EXISTS {errors_table}")
    destination_literal = "'" + str(destination.absolute()).replace("'", "''") + "'"
    sql = (
        "COPY (SELECT * FROM read_csv(?, auto_detect=true, header=true, "
        "delim=',', sample_size=4096, strict_mode=true, nullstr=?, "
        f"store_rejects=true, rejects_scan='{scan_table}', "
        f"rejects_table='{errors_table}', rejects_limit=0)) TO "
        + destination_literal
        + " (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 131072)"
    )
    try:
        engine.connection.execute(sql, [str(source.absolute()), null_tokens])
        errors = engine.connection.execute(
            f"SELECT line, column_name, error_type, csv_line FROM {errors_table} "
            "ORDER BY line, column_name"
        ).fetchall()
    except duckdb.Error:
        destination.unlink(missing_ok=True)
        return None
    if not errors:
        return []
    if median_fill < 0.3:
        destination.unlink(missing_ok=True)
        return None
    rows: dict[int, TrailingSummaryRow] = {}
    for line, column, error_type, csv_line in errors:
        if error_type != "CAST" or not column or not csv_line:
            destination.unlink(missing_ok=True)
            return None
        try:
            parsed = next(csv.reader(io.StringIO(csv_line.lstrip("\r\n")), strict=True))
        except (StopIteration, csv.Error):
            destination.unlink(missing_ok=True)
            return None
        count = sum(bool(value.strip()) for value in parsed)
        ratio = count / max(width, 1)
        if len(parsed) != width or count > 2 or ratio >= 0.05:
            destination.unlink(missing_ok=True)
            return None
        line_number = int(line)
        rows[line_number] = TrailingSummaryRow(
            line_number=line_number,
            escaped_text=_escaped(",".join(parsed), 120),
            non_empty_fields=count,
            fill_ratio=ratio,
        )
        if len(rows) > 1000:
            destination.unlink(missing_ok=True)
            return None
    return list(rows.values())


def convert_csv_to_parquet(
    source: Path,
    destination: Path,
    engine: DuckDBEngine,
    *,
    null_tokens: list[str],
    lenient: bool = False,
    footer_rows: list[TrailingSummaryRow] | None = None,
    staging_dir: Path | None = None,
    detect_interior: bool = False,
) -> ConversionResult:
    """Convert CSV with one streamed preparation pass and at most ten retries."""
    result = ConversionResult(footer_rows=list(footer_rows or []))
    input_path = source
    prepared: Path | None = None
    overrides: dict[str, str] = {}
    promotion_overrides: dict[str, str] = {}
    if result.footer_rows and not lenient:
        if staging_dir is None:
            raise DataError("CSV footer removal requires a staging directory")
        first_offset = result.footer_rows[0].byte_offset
        if first_offset is None:
            raise DataError("CSV footer boundary could not be established")
        prepared = staging_dir / "filtered.csv"
        _copy_prefix(source, prepared, first_offset)
        input_path = prepared
    elif lenient:
        if staging_dir is None:
            raise DataError("CSV filtering requires a staging directory")
        prepared = staging_dir / "filtered.csv"
        (
            result.malformed_rows,
            result.malformed_examples,
            result.footer_rows,
            result.expected_rows,
            detected_fallbacks,
        ) = _write_filtered_csv(
            source,
            prepared,
            len(result.footer_rows),
            lenient=lenient,
            sample_types=_sample_types(engine, source, null_tokens),
            null_tokens=null_tokens,
        )
        result.fallback_columns.extend(detected_fallbacks)
        overrides = {str(item["column"]): "VARCHAR" for item in detected_fallbacks}
        input_path = prepared

    median_fill = 0.0
    width = 0
    if detect_interior and staging_dir is not None:
        width, median_fill = _median_fill_ratio(input_path)
        destination.unlink(missing_ok=True)
        captured = _copy_collecting_rejections(
            engine,
            input_path,
            destination,
            null_tokens=null_tokens,
            width=width,
            median_fill=median_fill,
        )
        if captured is not None:
            result.footer_rows.extend(captured)
            result.interior_rows.extend(captured)
            return result
    for attempt in range(10):
        destination.unlink(missing_ok=True)
        try:
            _copy(
                engine,
                input_path,
                destination,
                null_tokens=null_tokens,
                types={**promotion_overrides, **overrides},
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
            if detect_interior and staging_dir is not None and line_match:
                rejected_line = int(line_match.group(1))
                inferred_type = _type_from_error(message, column) or ""
                filtered = staging_dir / f"interior-filtered-{attempt}.csv"
                sample_types = _sample_types(engine, input_path, null_tokens)
                sparse, removed, promotions = _filter_sparse_rejected_records(
                    input_path,
                    filtered,
                    rejected_line,
                    column,
                    inferred_type,
                    width=width,
                    median_fill=median_fill,
                    null_tokens=null_tokens,
                    sample_types=sample_types,
                )
                if sparse:
                    if len(sparse) > 1000:
                        raise DataError(
                            "More than 1,000 rejected sparse records indicate a "
                            "type problem, not summary rows"
                        ) from exc
                    if removed <= 0 or removed != len(sparse):
                        raise DataError(
                            "Sparse summary-row removal count did not match "
                            "typed-read rejections"
                        ) from exc
                    result.footer_rows.extend(sparse)
                    result.interior_rows.extend(sparse)
                    result.promoted_columns.extend(promotions)
                    promotion_overrides.update(
                        {str(item["column"]): "DOUBLE" for item in promotions}
                    )
                    result.promotion_scan_complete = True
                    input_path = filtered
                    continue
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
