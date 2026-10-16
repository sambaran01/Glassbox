"""Validate, normalize, identify, and register local tabular datasets."""

from __future__ import annotations

import hashlib
import html
import json
import shutil
import time
from pathlib import Path
from typing import Literal, Protocol

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, GlassboxError
from glassbox.core.settings import Settings
from glassbox.core.staging import create_staging_directory, remove_staging_metadata
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.convert import (
    ConversionResult,
    convert_csv_to_parquet,
    promote_numeric_varchars,
)
from glassbox.ingest.decisions import IngestDecision, IngestReport
from glassbox.ingest.formats import (
    detect_csv_delimiter,
    detect_format,
    detect_trailing_summary_rows,
    normalize_csv_delimiter,
)
from glassbox.ingest.hashing import (
    dataset_hash,
    parquet_schema,
    schema_hash,
    source_sha256,
    source_sha256_with_line_count,
)
from glassbox.ingest.preflight import check_disk_space
from glassbox.storage.protocol import DatasetStorage

DEFAULT_NULL_TOKENS = [
    "",
    "NA",
    "N/A",
    "n/a",
    "NULL",
    "null",
    "None",
    "NaN",
    "nan",
    "#N/A",
]
IngestFooterMode = Literal["auto", "trailing", "off"]
INGEST_VERSION = "m1-real-data-hardening-3"


class IngestSourceIndex(Protocol):
    """Optional metadata index for source/options fast re-ingest lookup."""

    def find_ingest_source(
        self, source_sha256: str, options_hash: str
    ) -> str | None: ...

    def remember_ingest_source(
        self, source_sha256: str, options_hash: str, dataset_hash: str
    ) -> None: ...


def _options_hash(
    footer: IngestFooterMode,
    null_tokens: list[str],
    lenient: bool,
    csv_delimiter: str,
) -> str:
    payload = json.dumps(
        {
            "footer": footer,
            "null_tokens": null_tokens,
            "lenient": lenient,
            "csv_delimiter": csv_delimiter,
            "ingest_version": INGEST_VERSION,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _decision_from_json(value: dict[str, object]) -> IngestDecision:
    return IngestDecision.model_validate(value)


def _fast_report(
    identity: str,
    storage: DatasetStorage,
    *,
    source_digest: str,
    source_size: int,
    started: float,
) -> IngestReport | None:
    dataset_dir = storage.dataset_path(identity)
    if not all(
        (dataset_dir / name).is_file()
        for name in ("data.parquet", "schema.json", "metadata.json")
    ):
        return None
    metadata_path = dataset_dir / "metadata.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        payload = metadata["ingest_report"]
        report = IngestReport.model_validate(payload)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    decision = IngestDecision(
        subject="dataset_registration",
        decision="already registered (source hash match)",
        reasons=["Source SHA-256 and normalized ingestion options match"],
        evidence={"source_sha256": source_digest, "dataset_hash": identity},
    )
    return report.model_copy(
        update={
            "source_size_bytes": source_size,
            "decisions": [*report.decisions, decision],
            "seconds": time.perf_counter() - started,
        }
    )


def _conversion_decisions(
    result: ConversionResult,
    null_tokens: list[str],
) -> list[IngestDecision]:
    decisions = [
        IngestDecision(
            subject="null_tokens",
            decision="configured",
            reasons=["CSV null strings were explicitly configured for conversion"],
            evidence={"effective": null_tokens},
        )
    ]
    for footer in result.footer_rows:
        decisions.append(
            IngestDecision(
                subject="trailing_summary_rows",
                decision="excluded",
                reasons=[
                    "Typed-read rejected sparse summary record was excluded "
                    "by the footer policy"
                ],
                confidence=0.9,
                alternatives=["keep as data"],
                overridable=True,
                evidence={
                    "line_number": footer.line_number,
                    "text": footer.escaped_text,
                    "non_empty_fields": footer.non_empty_fields,
                    "fill_ratio": footer.fill_ratio,
                },
            )
        )
    for fallback in result.fallback_columns:
        decisions.append(
            IngestDecision(
                subject=str(fallback["column"]),
                decision="type_fallback_varchar",
                reasons=[str(fallback["reason"])],
                evidence={
                    "offending_value": fallback["value"],
                    "inferred_type": fallback["inferred_type"],
                    "line_number": fallback["line_number"],
                },
            )
        )
    for promotion in result.promoted_columns:
        decisions.append(
            IngestDecision(
                subject=str(promotion["column"]),
                decision="type_promoted_double",
                reasons=[str(promotion["reason"])],
                evidence={
                    "non_null_values": promotion["non_null_values"],
                    "numeric_values": promotion["numeric_values"],
                    "coverage": promotion["coverage"],
                    "inferred_type": promotion["inferred_type"],
                },
            )
        )
    if result.all_varchar:
        decisions.append(
            IngestDecision(
                subject="csv_type_inference",
                decision="warning=all_varchar_fallback",
                reasons=["No column-specific retry resolved the conversion failure"],
                evidence={
                    "raw_error": result.last_error
                    or "unidentified DuckDB conversion failure"
                },
            )
        )
    if result.malformed_rows:
        decisions.append(
            IngestDecision(
                subject="malformed_rows",
                decision="warning=skipped",
                reasons=[
                    "Malformed CSV records were skipped because lenient mode is on"
                ],
                evidence={
                    "count": result.malformed_rows,
                    "examples": result.malformed_examples,
                },
            )
        )
    return decisions


def ingest_dataset(
    src: str | Path,
    storage: DatasetStorage,
    settings: Settings,
    budget: ResourceBudget,
    *,
    lenient: bool = False,
    footer: IngestFooterMode = "auto",
    null_tokens: list[str] | None = None,
    no_default_null_tokens: bool = False,
    source_index: IngestSourceIndex | None = None,
) -> IngestReport:
    """Register CSV or Parquet input under a content-derived dataset identity."""
    started = time.perf_counter()
    source = Path(src)
    effective_null_tokens = list(
        dict.fromkeys(
            ([] if no_default_null_tokens else DEFAULT_NULL_TOKENS)
            + (null_tokens or [])
        )
    )
    staging: Path | None = None
    try:
        input_format = detect_format(source, settings.max_input_gb, validate_utf8=False)
        source = source.absolute()
        source_size = source.stat().st_size
        physical_line_count: int | None = None
        if input_format == "csv":
            source_digest, physical_line_count = source_sha256_with_line_count(
                source, validate_utf8=True
            )
        else:
            source_digest = source_sha256(source)
        delimiter_evidence = (
            detect_csv_delimiter(source) if input_format == "csv" else None
        )
        options_hash = _options_hash(
            footer,
            effective_null_tokens,
            lenient,
            delimiter_evidence.delimiter if delimiter_evidence is not None else "",
        )
        if source_index is not None:
            cached_hash = source_index.find_ingest_source(source_digest, options_hash)
            if cached_hash is not None:
                cached = _fast_report(
                    cached_hash,
                    storage,
                    source_digest=source_digest,
                    source_size=source_size,
                    started=started,
                )
                if cached is not None:
                    return cached

        work_root = settings.home / "tmp"
        work_root.mkdir(parents=True, exist_ok=True)
        staging = create_staging_directory(
            work_root,
            kind="ingest",
            destination=settings.home / "datasets",
        )
        decisions = [
            IngestDecision(
                subject="source_format",
                decision=input_format,
                reasons=["Input format detected from magic bytes"],
                evidence={"filename_extension_ignored": True},
            )
        ]
        conversion_source = source
        if delimiter_evidence is not None:
            delimiter_name = {
                ",": "comma",
                ";": "semicolon",
                "\t": "tab",
                "|": "pipe",
            }[delimiter_evidence.delimiter]
            decisions.append(
                IngestDecision(
                    subject="csv_delimiter",
                    decision=delimiter_name,
                    reasons=(
                        [
                            "A bounded sample had consistent field counts "
                            "for this delimiter"
                        ]
                        if delimiter_evidence.sample_records
                        else [
                            "No alternative delimiter had a consistent "
                            "multi-field sample; "
                            "the legacy comma default was retained"
                        ]
                    ),
                    confidence=(
                        delimiter_evidence.consistency
                        if delimiter_evidence.sample_records
                        else 1.0
                    ),
                    alternatives=[
                        "comma",
                        "semicolon",
                        "tab",
                        "pipe",
                    ],
                    evidence={
                        "delimiter": delimiter_evidence.delimiter,
                        "sample_records": delimiter_evidence.sample_records,
                        "field_count": delimiter_evidence.field_count,
                        "consistency": delimiter_evidence.consistency,
                        "normalized_to_comma": delimiter_evidence.delimiter != ",",
                    },
                )
            )
            if delimiter_evidence.delimiter != ",":
                conversion_source = staging / "delimiter-normalized.csv"
                normalize_csv_delimiter(
                    source, conversion_source, delimiter_evidence.delimiter
                )
        target_root = settings.home / "datasets"
        check_disk_space(source_size, target_root, settings.min_free_disk_factor)
        parquet_path = staging / "data.parquet"
        temp_path = staging / "duckdb-tmp"
        temp_path.mkdir()
        conversion = ConversionResult()
        with DuckDBEngine(budget, temp_path, settings=settings) as engine:
            if input_format == "csv":
                detected_footer = (
                    detect_trailing_summary_rows(
                        conversion_source, physical_line_count=physical_line_count
                    )
                    if footer in {"auto", "trailing"}
                    else []
                )
                conversion = convert_csv_to_parquet(
                    conversion_source,
                    parquet_path,
                    engine,
                    null_tokens=effective_null_tokens,
                    lenient=lenient,
                    footer_rows=detected_footer,
                    staging_dir=staging,
                    detect_interior=footer == "auto",
                )
                if (
                    not conversion.promotion_scan_complete
                    or conversion.fallback_columns
                ):
                    conversion.promoted_columns.extend(
                        promote_numeric_varchars(engine, parquet_path, temp_path)
                    )
                if conversion.footer_rows:
                    actual_removed = len(conversion.footer_rows)
                    expected_removed = len(detected_footer) + len(
                        conversion.interior_rows
                    )
                    if actual_removed != expected_removed:
                        raise DataError(
                            "Removed footer record count does not match detection"
                        )
                if conversion.expected_rows:
                    output_rows = engine.row_count(DatasetRef(path=parquet_path))
                    if output_rows != conversion.expected_rows:
                        raise DataError(
                            "CSV conversion row count mismatch: expected "
                            f"{conversion.expected_rows}, found {output_rows}"
                        )
                decisions.extend(
                    _conversion_decisions(conversion, effective_null_tokens)
                )
            else:
                shutil.copyfile(source, parquet_path)
            dataset_ref = DatasetRef(path=parquet_path)
            rows = engine.row_count(dataset_ref)
            columns = engine.schema(dataset_ref)
        schema = parquet_schema(parquet_path)
        schema_digest = schema_hash(schema)
        identity = dataset_hash(parquet_path)
        output_size = parquet_path.stat().st_size
        report = IngestReport(
            dataset_id=identity,
            rows=rows,
            columns=len(columns),
            source_size_bytes=source_size,
            size_bytes=output_size,
            source_sha256=source_digest,
            schema_hash=schema_digest,
            dataset_hash=identity,
            format=input_format,
            source_filename=html.escape(source.name, quote=True),
            decisions=decisions,
            seconds=time.perf_counter() - started,
            null_tokens=effective_null_tokens if input_format == "csv" else [],
            footer_rows=len(conversion.footer_rows),
            footer_examples=[
                {
                    "line_number": item.line_number,
                    "text": item.escaped_text,
                    "non_empty_fields": item.non_empty_fields,
                    "fill_ratio": item.fill_ratio,
                }
                for item in conversion.footer_rows
            ],
            malformed_rows=conversion.malformed_rows,
            malformed_examples=conversion.malformed_examples,
        )
        if storage.exists(identity):
            decisions.append(
                IngestDecision(
                    subject="dataset_registration",
                    decision="already registered",
                    reasons=["Dataset hash already exists in local storage"],
                    evidence={"dataset_hash": identity},
                )
            )
            report = report.model_copy(update={"decisions": decisions})
        else:
            metadata: dict[str, object] = {
                "dataset_hash": identity,
                "schema_hash": schema_digest,
                "source_sha256": source_digest,
                "rows": rows,
                "columns": len(columns),
                "size_bytes": output_size,
                "source_filename": html.escape(source.name, quote=True),
                "source_size_bytes": source_size,
                "format": input_format,
                "footer_rows": report.footer_rows,
                "footer_examples": report.footer_examples,
                "malformed_rows": report.malformed_rows,
                "malformed_examples": report.malformed_examples,
                "null_tokens": report.null_tokens,
                "ingest_report": report.model_dump(mode="json"),
            }
            storage.put_dataset(identity, parquet_path, {"columns": schema}, metadata)
        if source_index is not None:
            source_index.remember_ingest_source(source_digest, options_hash, identity)
        return report
    except GlassboxError:
        raise
    except Exception as exc:
        raise DataError(f"Ingestion failed: {exc}") from exc
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
            remove_staging_metadata(staging)
