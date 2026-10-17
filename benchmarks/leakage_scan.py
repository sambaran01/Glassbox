"""Measured, temporary synthetic Parquet scan; no dataset is committed."""

from __future__ import annotations

import argparse
import json
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.leakage.scan import scan_leakage


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, required=True)
    arguments = parser.parse_args()
    if arguments.rows < 1:
        raise ValueError("rows must be positive")
    with tempfile.TemporaryDirectory(prefix="glassbox-leakage-bench-") as folder:
        path = Path(folder) / "data.parquet"
        writer = pq.ParquetWriter(
            path,
            pa.schema(
                [
                    pa.field("left", pa.int64()),
                    pa.field("right", pa.int64()),
                    pa.field("target", pa.int64()),
                ]
            ),
        )
        try:
            for offset in range(0, arguments.rows, 65_536):
                count = min(65_536, arguments.rows - offset)
                left = np.arange(offset, offset + count, dtype=np.int64)
                right = left % 31 + 2
                writer.write_table(
                    pa.table(
                        {
                            "left": left,
                            "right": right,
                            "target": left + right,
                        }
                    )
                )
        finally:
            writer.close()
        process = psutil.Process()
        peak = process.memory_info().rss
        peak_temporary_disk = 0
        stop = threading.Event()

        def sample_resources() -> None:
            nonlocal peak, peak_temporary_disk
            while not stop.wait(0.05):
                peak = max(peak, process.memory_info().rss)
                temporary_disk = sum(
                    item.stat().st_size
                    for item in path.parent.rglob("*")
                    if item.is_file() and item != path
                )
                peak_temporary_disk = max(peak_temporary_disk, temporary_disk)

        sampler = threading.Thread(target=sample_resources, daemon=True)
        sampler.start()
        started = time.perf_counter()
        try:
            result = scan_leakage(
                path,
                target="target",
                task="regression",
                dataset_fingerprint=dataset_hash(path),
                schema_fingerprint=schema_hash(parquet_schema(path)),
            )
        finally:
            stop.set()
            sampler.join()
        print(
            json.dumps(
                {
                    "rows": arguments.rows,
                    "runtime_seconds": round(time.perf_counter() - started, 3),
                    "peak_rss_bytes": peak,
                    "peak_temporary_disk_bytes": peak_temporary_disk,
                    "parquet_bytes": path.stat().st_size,
                    "candidate_pairs": result.measurements["candidate_pairs"],
                    "confirmed_findings": sum(
                        item.status == "confirmed" for item in result.findings
                    ),
                    "coverage": {
                        item.detector: item.status.value for item in result.coverage
                    },
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
