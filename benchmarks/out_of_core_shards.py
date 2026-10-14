"""Measure bounded shard writing and repeatable Arrow reads on synthetic Parquet."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]
SEED = 512


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _worker(rows: int) -> dict[str, Any]:
    from glassbox.core.budget import ResourceBudget
    from glassbox.engine.batches import ParquetShardBatchSource
    from glassbox.engine.shards import write_parquet_shards
    from glassbox.engine.types import DatasetRef
    from glassbox.ingest.hashing import dataset_hash

    rng = np.random.default_rng(SEED)
    table = pa.table(
        {
            "row_id": np.arange(rows, dtype=np.int64),
            "value": rng.normal(size=rows).astype(np.float32),
            "nullable": pa.array(
                [None if index % 19 == 0 else float(index) for index in range(rows)],
                type=pa.float64(),
            ),
            "category": [f"category-{index % 401}" for index in range(rows)],
            "high_cardinality": [f"customer-{index:07d}" for index in range(rows)],
            "target": np.arange(rows, dtype=np.int8) % 2,
        }
    )
    with tempfile.TemporaryDirectory(prefix="glassbox-m4-benchmark-") as name:
        root = Path(name)
        source = root / "source.parquet"
        output = root / "shards"
        pq.write_table(table, source, row_group_size=2048, compression="zstd")
        fingerprint = dataset_hash(source)
        partition_identity = hashlib.sha256(
            f"{fingerprint}:all:{SEED}".encode("ascii")
        ).hexdigest()
        budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=10)
        started = time.perf_counter()
        manifest = write_parquet_shards(
            DatasetRef(path=source),
            output,
            dataset_fingerprint=fingerprint,
            split_identity=f"all:{fingerprint}",
            partition_role="all",
            partition_identity=partition_identity,
            budget=budget,
            rows_per_shard=2_000,
            batch_rows=512,
            max_batch_bytes=4 * 1024**2,
        )
        write_seconds = time.perf_counter() - started

        reader = ParquetShardBatchSource(output, budget=budget)
        started = time.perf_counter()
        full_rows = sum(batch.num_rows for batch in reader.iter_batches(128))
        full_scan_seconds = time.perf_counter() - started

        started = time.perf_counter()
        projected_rows = sum(
            batch.num_rows
            for batch in reader.iter_batches(128, columns=["row_id", "target"])
        )
        projected_scan_seconds = time.perf_counter() - started

        started = time.perf_counter()
        repeated_rows = sum(batch.num_rows for batch in reader.iter_batches(128))
        repeated_scan_seconds = time.perf_counter() - started

        batch_timings: dict[str, float] = {}
        for size in (16, 512):
            started = time.perf_counter()
            observed = sum(batch.num_rows for batch in reader.iter_batches(size))
            batch_timings[str(size)] = time.perf_counter() - started
            if observed != rows:
                raise AssertionError("bounded scan omitted rows")
        return {
            "rows": rows,
            "schema_width": len(table.schema),
            "source_bytes": source.stat().st_size,
            "dataset_fingerprint": fingerprint,
            "split_identity": manifest.split_identity,
            "partition_identity": manifest.partition_identity,
            "shard_count": len(manifest.shards),
            "shard_sizes_bytes": [entry.size_bytes for entry in manifest.shards],
            "total_shard_bytes": sum(entry.size_bytes for entry in manifest.shards),
            "manifest_bytes": (output / "manifest.json").stat().st_size,
            "row_cap": manifest.max_batch_rows,
            "byte_cap": manifest.max_batch_bytes,
            "write_seconds": write_seconds,
            "write_input_mib_per_second": (
                source.stat().st_size / 1024**2 / write_seconds
            ),
            "full_scan_seconds": full_scan_seconds,
            "full_scan_mib_per_second": (
                sum(entry.size_bytes for entry in manifest.shards)
                / 1024**2
                / full_scan_seconds
            ),
            "projected_scan_seconds": projected_scan_seconds,
            "repeated_scan_seconds": repeated_scan_seconds,
            "batch_size_scan_seconds": batch_timings,
            "rows_observed": [full_rows, projected_rows, repeated_rows],
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--rows", type=int, default=10_000)
    args = parser.parse_args()
    if args.rows < 1:
        raise SystemExit("--rows must be positive")
    if args.worker:
        print(json.dumps(_worker(args.rows), sort_keys=True))
        return
    process = measure_subprocess(
        [
            sys.executable,
            "-m",
            "benchmarks.out_of_core_shards",
            "--worker",
            "--rows",
            str(args.rows),
        ],
        cwd=ROOT,
    )
    if process.exit_code != 0:
        raise RuntimeError(process.stderr_tail or process.stdout_tail)
    measured = json.loads(process.stdout_tail.strip().splitlines()[-1])
    payload = {
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "platform": platform.platform(),
        "python": sys.version,
        "seed": SEED,
        "resource_budget_gb": 2,
        "threads": 1,
        "process_tree_wall_seconds": process.wall_seconds,
        "peak_process_tree_rss_mb": process.peak_rss_mb,
        "peak_process_tree_rss_mb_os": process.peak_rss_mb_os,
        "worker": measured,
    }
    print(json.dumps(payload, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
