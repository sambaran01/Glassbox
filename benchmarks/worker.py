"""Run exactly one DuckDB scan scenario and emit one JSON result line."""

from __future__ import annotations

import argparse
import json
import tempfile
import threading
from pathlib import Path

from benchmarks.harness import SAMPLE_INTERVAL_SECONDS
from benchmarks.scenarios import SCENARIOS
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import GlassboxError
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef

MIB = 1024 * 1024
SPILL_THRESHOLD_BYTES = MIB


class SpillMonitor:
    """Track the largest temporary spill footprint observed during a scenario."""

    def __init__(
        self, directory: Path, interval: float = SAMPLE_INTERVAL_SECONDS
    ) -> None:
        self.directory = directory
        self.interval = interval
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
            for path in self.directory.rglob("*"):
                if path.is_file():
                    try:
                        total += path.stat().st_size
                    except OSError:
                        continue
        except OSError:
            return total
        return total


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--memory-gb", type=float, required=True)
    parser.add_argument("--threads", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    monitor: SpillMonitor | None = None
    try:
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
            with DuckDBEngine(budget, temp_path) as engine:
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
                    "rows_processed": 0,
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "spill_bytes_peak": monitor.peak_bytes if monitor else 0,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
