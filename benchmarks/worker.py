"""Run exactly one DuckDB scan scenario and emit one JSON result line."""

from __future__ import annotations

import argparse
import json
import tempfile
import threading
import time
from pathlib import Path

import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from benchmarks.harness import SAMPLE_INTERVAL_SECONDS
from benchmarks.scenarios import SCENARIOS
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import GlassboxError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.hashing import dataset_hash
from glassbox.ingest.registry import ingest_dataset
from glassbox.storage.local import LocalDatasetStorage

MIB = 1024 * 1024
SPILL_THRESHOLD_BYTES = MIB
INGEST_SCENARIOS = {"ingest_csv", "dataset_hash"}


class SpillMonitor:
    """Track the largest temporary spill footprint observed during a scenario."""

    def __init__(
        self,
        directory: Path,
        interval: float = SAMPLE_INTERVAL_SECONDS,
        temp_directory_name: str | None = None,
    ) -> None:
        self.directory = directory
        self.interval = interval
        self.temp_directory_name = temp_directory_name
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self.peak_bytes = 0
        self._started = False

    @property
    def peak_temp_dir_mb(self) -> float:
        return self.peak_bytes / MIB

    @property
    def spilled(self) -> bool:
        return self.peak_bytes > SPILL_THRESHOLD_BYTES

    def start(self) -> None:
        self._thread.start()
        self._started = True

    def stop(self) -> None:
        if not self._started:
            self.peak_bytes = max(self.peak_bytes, self._directory_bytes())
            return
        self._stop.set()
        self._thread.join()
        self._started = False
        self.peak_bytes = max(self.peak_bytes, self._directory_bytes())

    def _poll(self) -> None:
        while not self._stop.wait(self.interval):
            self.peak_bytes = max(self.peak_bytes, self._directory_bytes())

    def _directory_bytes(self) -> int:
        total = 0
        try:
            directories = (
                [
                    path
                    for path in self.directory.rglob(self.temp_directory_name)
                    if path.is_dir()
                ]
                if self.temp_directory_name is not None
                else [self.directory]
            )
            for directory in directories:
                for path in directory.rglob("*"):
                    if not path.is_file():
                        continue
                    try:
                        total += path.stat().st_size
                    except OSError:
                        continue
        except OSError:
            return total
        return total


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario", choices=(*SCENARIOS, *sorted(INGEST_SCENARIOS)), required=True
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--memory-gb", type=float, required=True)
    parser.add_argument("--duckdb-memory-fraction", type=float, default=0.7)
    parser.add_argument("--threads", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    monitor: SpillMonitor | None = None
    try:
        if args.scenario in INGEST_SCENARIOS:
            return _run_ingest_scenario(args)
        with tempfile.TemporaryDirectory(
            prefix="glassbox-duckdb-", dir=args.dataset.resolve().parent
        ) as temp:
            temp_path = Path(temp)
            monitor = SpillMonitor(temp_path)
            ref = DatasetRef(path=args.dataset)
            budget = ResourceBudget(
                memory_gb=args.memory_gb,
                threads=args.threads,
                time_minutes=24 * 60,
            )
            with DuckDBEngine(
                budget,
                temp_path,
                settings=Settings(duckdb_memory_fraction=args.duckdb_memory_fraction),
            ) as engine:
                monitor.start()
                result = SCENARIOS[args.scenario](engine, ref)
            monitor.stop()
            result.update(
                {
                    "scenario": args.scenario,
                    "status": "succeeded",
                    "spill_detected": monitor.spilled,
                    "spill_bytes_peak": monitor.peak_bytes,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                }
            )
            print(json.dumps(result, default=str, separators=(",", ":")))
            return 0
    except GlassboxError as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "rows_processed": 0,
                    "status": "failed_typed",
                    "error_reason": exc.reason.value,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "spill_bytes_peak": monitor.peak_bytes if monitor else 0,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1
    except Exception as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed",
                    "rows_processed": 0,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1


def _run_ingest_scenario(args: argparse.Namespace) -> int:
    """Measure one ingestion or content-hash operation in this process."""
    if args.scenario == "dataset_hash":
        try:
            rows = pq.ParquetFile(args.dataset).metadata.num_rows
            process = psutil.Process()
            rss_start_mb = process.memory_info().rss / MIB
            started = time.perf_counter()
            identity = dataset_hash(args.dataset)
            hash_seconds = time.perf_counter() - started
            rss_end_mb = process.memory_info().rss / MIB
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "succeeded",
                        "rows_processed": rows,
                        "dataset_hash": identity,
                        "hash_seconds": hash_seconds,
                        "rss_start_mb": rss_start_mb,
                        "rss_end_mb": rss_end_mb,
                        "arrow_allocated_bytes_end": pa.total_allocated_bytes(),
                        "arrow_pool_max_bytes": pa.default_memory_pool().max_memory(),
                        "peak_temp_dir_mb": 0.0,
                        "spill_detected": False,
                    },
                    separators=(",", ":"),
                )
            )
            return 0
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "failed",
                        "rows_processed": 0,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                    separators=(",", ":"),
                )
            )
            return 1

    monitor: SpillMonitor | None = None
    try:
        with tempfile.TemporaryDirectory(
            prefix="glassbox-ingest-", dir=args.dataset.absolute().parent
        ) as home:
            settings = Settings(
                home=Path(home),
                duckdb_memory_fraction=args.duckdb_memory_fraction,
                _env_file=None,
            )
            budget = ResourceBudget(
                memory_gb=args.memory_gb,
                threads=args.threads,
                time_minutes=24 * 60,
            )
            monitor = SpillMonitor(
                settings.home / "tmp", temp_directory_name="duckdb-tmp"
            )
            monitor.start()
            report = ingest_dataset(
                args.dataset,
                LocalDatasetStorage(settings.home),
                settings,
                budget,
            )
            monitor.stop()
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "succeeded",
                        "rows_processed": report.rows,
                        "seconds": report.seconds,
                        "csv_size_bytes": report.source_size_bytes,
                        "parquet_size_bytes": report.size_bytes,
                        "dataset_hash": report.dataset_hash,
                        "spill_detected": monitor.spilled,
                        "spill_bytes_peak": monitor.peak_bytes,
                        "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                    },
                    separators=(",", ":"),
                )
            )
            return 0
    except GlassboxError as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed_typed",
                    "rows_processed": 0,
                    "error_reason": exc.reason.value,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1
    except Exception as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed",
                    "rows_processed": 0,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
