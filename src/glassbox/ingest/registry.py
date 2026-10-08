"""Validate, normalize, identify, and register local tabular datasets."""

from __future__ import annotations

import html
import shutil
import tempfile
import time
from pathlib import Path

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, GlassboxError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.convert import csv_to_parquet
from glassbox.ingest.decisions import IngestDecision, IngestReport
from glassbox.ingest.formats import detect_format
from glassbox.ingest.hashing import (
    dataset_hash,
    parquet_schema,
    schema_hash,
    source_sha256,
)
from glassbox.ingest.preflight import check_disk_space
from glassbox.storage.protocol import DatasetStorage


def ingest_dataset(
    src: str | Path,
    storage: DatasetStorage,
    settings: Settings,
    budget: ResourceBudget,
    *,
    lenient: bool = False,
    duckdb_memory_limit_gb: float | None = None,
) -> IngestReport:
    """Register CSV or Parquet input under a content-derived dataset identity."""
    started = time.perf_counter()
    source = Path(src)
    decisions: list[IngestDecision] = []
    work_root = settings.home / "tmp"
    try:
        work_root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="ingest-", dir=work_root))
    except OSError as exc:
        raise DataError(f"Could not create ingestion staging directory: {exc}") from exc
    try:
        input_format = detect_format(source, settings.max_input_gb)
        source = source.absolute()
        source_size = source.stat().st_size
        source_digest = source_sha256(source)
        decisions.append(
            IngestDecision(
                subject="source_format",
                decision=input_format,
                reasons=["Input format detected from magic bytes"],
                evidence={"filename_extension_ignored": True},
            )
        )
        target_root = settings.home / "datasets"
        check_disk_space(source_size, target_root, settings.min_free_disk_factor)
        parquet_path = staging / "data.parquet"
        temp_path = staging / "duckdb-tmp"
        temp_path.mkdir()
        with DuckDBEngine(
            budget, temp_path, memory_limit_gb=duckdb_memory_limit_gb
        ) as engine:
            if input_format == "csv":
                fallback = csv_to_parquet(source, parquet_path, engine, lenient=lenient)
                decisions.append(
                    IngestDecision(
                        subject="csv_type_inference",
                        decision="all_varchar_fallback"
                        if fallback
                        else "inferred_types",
                        reasons=[
                            "DuckDB inferred types from a 100,000-row sample"
                            if not fallback
                            else "A later value conflicted with sampled type inference"
                        ],
                        evidence={
                            "fallback_scope": "all columns" if fallback else "none"
                        },
                    )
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
        }
        if storage.exists(identity):
            decisions.append(
                IngestDecision(
                    subject="dataset_registration",
                    decision="already registered",
                    reasons=["Dataset hash already exists in local storage"],
                    evidence={"dataset_hash": identity},
                )
            )
        else:
            storage.put_dataset(identity, parquet_path, {"columns": schema}, metadata)
            decisions.append(
                IngestDecision(
                    subject="dataset_registration",
                    decision="registered",
                    reasons=["Stored under content-derived dataset hash"],
                    evidence={"dataset_hash": identity},
                )
            )
        return IngestReport(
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
        )
    except GlassboxError:
        raise
    except Exception as exc:
        raise DataError(f"Ingestion failed: {exc}") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
