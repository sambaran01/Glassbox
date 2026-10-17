"""Measure compact split provenance capture and verification costs.

This benchmark intentionally isolates the provenance helpers. It does not run
model training and must not be cited as end-to-end training overhead.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from benchmarks.harness import measure_subprocess
from glassbox.provenance.runtime import (
    ExecutionEventWriter,
    assignment_codes,
    sha256_file,
    verify_split_assignment_file,
    write_split_assignments,
)


def _run_case(row_count: int) -> dict[str, Any]:
    eligible = np.arange(row_count, dtype=np.int64)
    train_end = int(row_count * 0.7)
    validation_end = int(row_count * 0.85)
    train = eligible[:train_end]
    validation = eligible[train_end:validation_end]
    test = eligible[validation_end:]

    with tempfile.TemporaryDirectory(prefix="glassbox-provenance-capture-") as name:
        root = Path(name)
        assignment_path = root / "split-assignments.bin"
        event_path = root / "pipeline-events.jsonl"

        started = time.perf_counter()
        assignments = assignment_codes(
            row_count,
            eligible,
            train,
            validation,
            test,
            train,
        )
        assignment_seconds = time.perf_counter() - started

        started = time.perf_counter()
        partition_counts = write_split_assignments(
            assignment_path, memoryview(assignments)
        )
        write_seconds = time.perf_counter() - started

        started = time.perf_counter()
        verified_counts = verify_split_assignment_file(
            assignment_path, expected_rows=row_count
        )
        verify_seconds = time.perf_counter() - started
        if verified_counts != partition_counts:
            raise RuntimeError("assignment counts changed during verification")

        writer = ExecutionEventWriter(
            event_path,
            training_run_id=f"benchmark-{row_count}",
            training_job_id="benchmark-job",
            dataset_fingerprint="a" * 64,
            plan_identity="b" * 64,
            canonical_ir_identity="c" * 64,
            generated_script_sha256="d" * 64,
            executed_script_sha256="d" * 64,
        )
        started = time.perf_counter()
        writer.record("split_established", "glassbox.split_indices/1", rows=row_count)
        writer.record(
            "preprocessing_fit_started",
            "glassbox.column_transformer",
            input_partition="train",
            fit_partition="train",
            rows=train_end,
        )
        writer.record(
            "preprocessing_fit_completed",
            "glassbox.column_transformer",
            input_partition="train",
            fit_partition="train",
            rows=train_end,
        )
        event_seconds = time.perf_counter() - started

        started = time.perf_counter()
        assignment_sha256 = sha256_file(assignment_path)
        event_sha256 = sha256_file(event_path)
        checksum_seconds = time.perf_counter() - started

        return {
            "rows": row_count,
            "partition_counts": partition_counts,
            "assignment_codes_seconds": assignment_seconds,
            "assignment_write_seconds": write_seconds,
            "assignment_verify_seconds": verify_seconds,
            "event_write_seconds": event_seconds,
            "checksum_seconds": checksum_seconds,
            "assignment_artifact_bytes": assignment_path.stat().st_size,
            "event_artifact_bytes": event_path.stat().st_size,
            "temporary_disk_peak_bytes": sum(
                path.stat().st_size for path in root.rglob("*") if path.is_file()
            ),
            "assignment_sha256": assignment_sha256,
            "event_sha256": event_sha256,
            "events_written": writer.count,
        }


def _run_child(rows: int) -> int:
    print(json.dumps(_run_case(rows), sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows", type=int, nargs="+", default=[100_000, 1_000_000, 2_000_000]
    )
    parser.add_argument("--case-rows", type=int)
    args = parser.parse_args()
    if args.case_rows is not None:
        if args.case_rows < 1:
            parser.error("--case-rows must be positive")
        return _run_child(args.case_rows)

    results = []
    for rows in args.rows:
        if rows < 1:
            parser.error("--rows values must be positive")
        measured = measure_subprocess(
            [
                sys.executable,
                "-m",
                "benchmarks.provenance_capture",
                "--case-rows",
                str(rows),
            ],
            cwd=Path(__file__).resolve().parents[1],
        )
        if measured.exit_code != 0:
            raise RuntimeError(
                f"provenance capture case failed for {rows:,} rows: "
                f"{measured.stderr_tail or measured.stdout_tail}"
            )
        result = json.loads(measured.stdout_tail.strip().splitlines()[-1])
        result.update(
            {
                "process_tree_wall_seconds": measured.wall_seconds,
                "process_tree_peak_rss_mb": measured.peak_rss_mb,
                "minimum_host_available_bytes": measured.minimum_host_available_bytes,
            }
        )
        results.append(result)
    print(
        json.dumps({"benchmark": "provenance-capture-v1", "results": results}, indent=2)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
