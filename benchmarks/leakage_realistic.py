"""Budget-admitted mixed-schema and split-bound leakage scan benchmark."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.core.budget import ResourceBudget
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.models import ScanLimits
from glassbox.leakage.scan import scan_leakage
from glassbox.leakage.scan_models import PartitionAssignment
from glassbox.orchestration.coordinator import (
    CoordinationError,
    coordinated_operation,
)

_TARGET = "target_value"
_CHUNK_ROWS = 8_192


def write_wide_fixture(path: Path, rows: int, chunk_rows: int = _CHUNK_ROWS) -> None:
    """Stream a deterministic mixed Parquet fixture without row-sized frames."""
    if rows < 1 or chunk_rows < 1:
        raise ValueError("rows and chunk_rows must be positive")
    schema = pa.schema(
        [
            *(pa.field(f"measure_{index:02d}", pa.float32()) for index in range(14)),
            pa.field("event_id", pa.string()),
            pa.field("entity_id", pa.string()),
            pa.field("segment", pa.string()),
            pa.field("channel", pa.string()),
            pa.field("observed_at", pa.timestamp("ns")),
            pa.field(_TARGET, pa.float32()),
        ]
    )
    writer = pq.ParquetWriter(path, schema, compression="zstd")
    try:
        for offset in range(0, rows, chunk_rows):
            count = min(chunk_rows, rows - offset)
            ordinal = np.arange(offset, offset + count, dtype=np.int64)
            left = (ordinal % 10_000).astype(np.float32)
            right = (ordinal % 97).astype(np.float32)
            missing = ordinal % 101 == 0
            right[missing] = np.nan
            target = (left + right).astype(np.float32)
            target[missing] = np.nan
            columns: dict[str, object] = {
                "measure_00": left,
                "measure_01": right,
            }
            for index in range(2, 14):
                columns[f"measure_{index:02d}"] = (
                    np.full(count, 3.0, dtype=np.float32)
                    if index == 13
                    else ((ordinal % (index * 19 + 1)) / (index + 1)).astype(np.float32)
                )
            columns.update(
                {
                    "event_id": [f"event-{value:09d}" for value in ordinal],
                    "entity_id": [
                        f"entity-{value % max(1, rows // 5):09d}" for value in ordinal
                    ],
                    "segment": [f"segment-{value % 17:02d}" for value in ordinal],
                    "channel": [
                        None if value % 101 == 0 else f"channel-{value % 257:03d}"
                        for value in ordinal
                    ],
                    "observed_at": (
                        np.datetime64("2022-01-01T00:00:00", "ns")
                        + ordinal.astype("timedelta64[s]")
                    ),
                    _TARGET: target,
                }
            )
            writer.write_table(pa.Table.from_pydict(columns, schema=schema))
    finally:
        writer.close()


def benchmark_split(rows: int, dataset_fingerprint: str) -> PartitionAssignment:
    """Create benchmark-only chronological labels; not historical evidence."""
    train_end = int(rows * 0.6)
    validation_end = int(rows * 0.8)
    labels = tuple(
        "train"
        if ordinal < train_end
        else "validation"
        if ordinal < validation_end
        else "test"
        for ordinal in range(rows)
    )
    identity = hashlib.sha256(
        f"benchmark-only:{dataset_fingerprint}:{rows}:temporal-v1".encode()
    ).hexdigest()
    return PartitionAssignment(
        split_identity=identity,
        labels=labels,
        strategy="temporal",
        timestamp_column="observed_at",
        entity_column="entity_id",
    )


def _temporary_usage(root: Path, excluded: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        if path == excluded:
            continue
        try:
            if path.is_file():
                total += path.stat().st_size
        except FileNotFoundError:
            # The scanner may remove a short-lived spill file between the
            # directory walk and stat; it is no longer consuming disk.
            continue
    return total


def run_benchmark(rows: int, *, split_bound: bool) -> dict[str, object]:
    if rows < 1:
        raise ValueError("rows must be positive")
    if split_bound and rows > 100_000:
        raise ValueError(
            "the default scanner duplicate-row budget supports split-bound "
            "measurements up to 100,000 rows"
        )

    with tempfile.TemporaryDirectory(prefix="glassbox-leakage-matrix-") as folder:
        root = Path(folder)
        dataset = root / "mixed.parquet"
        write_wide_fixture(dataset, rows)
        dataset_fingerprint = dataset_hash(dataset)
        schema_fingerprint = schema_hash(parquet_schema(dataset))
        split = benchmark_split(rows, dataset_fingerprint) if split_bound else None
        limits = ScanLimits()
        budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
        process = psutil.Process()
        peak_rss = process.memory_info().rss
        peak_temporary_disk = 0
        stop = threading.Event()
        previous_tempdir = tempfile.tempdir
        tempfile.tempdir = str(root)

        def sample_usage() -> None:
            nonlocal peak_rss, peak_temporary_disk
            while not stop.wait(0.05):
                peak_rss = max(peak_rss, process.memory_info().rss)
                peak_temporary_disk = max(
                    peak_temporary_disk, _temporary_usage(root, dataset)
                )

        sampler = threading.Thread(target=sample_usage, daemon=True)
        sampler.start()
        started = time.perf_counter()
        try:
            try:
                with coordinated_operation(
                    root / "glassbox-home", "leakage_matrix_benchmark", budget
                ):
                    result = scan_leakage(
                        dataset,
                        target=_TARGET,
                        task="regression",
                        dataset_fingerprint=dataset_fingerprint,
                        schema_fingerprint=schema_fingerprint,
                        split=split,
                        limits=limits,
                    )
            except CoordinationError as exc:
                return {
                    "status": "resource_rejected",
                    "rows": rows,
                    "schema_columns": len(pq.read_schema(dataset).names),
                    "dataset_fingerprint": dataset_fingerprint,
                    "source_bytes": dataset.stat().st_size,
                    "resource_admission": "rejected",
                    "reason": str(exc),
                    "scan_executed": False,
                }
            stop.set()
            sampler.join()
            peak_temporary_disk = max(
                peak_temporary_disk, _temporary_usage(root, dataset)
            )
            result_bytes = len(result.model_dump_json().encode("utf-8"))
            return {
                "status": "completed",
                "scenario": "wide_mixed_split_bound" if split_bound else "wide_mixed",
                "assignment_provenance": (
                    "benchmark_only_synthetic_chronological_labels"
                    if split_bound
                    else "not_supplied"
                ),
                "rows": rows,
                "schema_columns": len(pq.read_schema(dataset).names),
                "dataset_fingerprint": dataset_fingerprint,
                "schema_fingerprint": schema_fingerprint,
                "source_bytes": dataset.stat().st_size,
                "result_json_bytes": result_bytes,
                "runtime_seconds": round(time.perf_counter() - started, 3),
                "scanner_wall_seconds": result.measurements.get("wall_seconds"),
                "peak_rss_bytes_sampled": peak_rss,
                "temporary_disk_peak_bytes_sampled": peak_temporary_disk,
                "candidate_pairs": result.measurements.get("candidate_pairs"),
                "findings": [
                    {
                        "detector": item.detector,
                        "status": item.status.value,
                        "columns": list(item.columns),
                    }
                    for item in result.findings
                ],
                "coverage": {
                    item.detector: {
                        "status": item.status.value,
                        "rows_examined": item.rows_examined,
                        "columns_examined": item.columns_examined,
                        "reason": item.reason,
                    }
                    for item in result.coverage
                },
                "resource_limits": limits.model_dump(mode="json"),
                "resource_admission": "passed",
                "admitted_budget_memory_gb": budget.memory_gb,
                "dataset_is_unchanged": dataset_hash(dataset) == dataset_fingerprint,
            }
        finally:
            stop.set()
            sampler.join()
            tempfile.tempdir = previous_tempdir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--split-bound", action="store_true")
    args = parser.parse_args()
    result = run_benchmark(args.rows, split_bound=args.split_bound)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if result["status"] != "completed":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
