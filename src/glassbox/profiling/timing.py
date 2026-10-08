"""Small in-process wall-time and sampled RSS measurement helpers."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from typing import cast

import psutil  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field


class StageTiming(BaseModel):
    """Observed wall duration and sampled process RSS for one profiler stage."""

    model_config = ConfigDict(frozen=True)

    wall_seconds: float = Field(ge=0)
    peak_rss_mb: float = Field(ge=0)


class _Sampler:
    def __init__(self, interval_seconds: float) -> None:
        self.process = psutil.Process()
        self.interval_seconds = interval_seconds
        self.peak_rss = self._rss()
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._poll, daemon=True)

    def _rss(self) -> int:
        try:
            return cast(int, self.process.memory_info().rss)
        except psutil.Error:
            return 0

    def _poll(self) -> None:
        while not self.stop_event.wait(self.interval_seconds):
            self.peak_rss = max(self.peak_rss, self._rss())

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> float:
        self.stop_event.set()
        self.thread.join()
        self.peak_rss = max(self.peak_rss, self._rss())
        return self.peak_rss / (1024 * 1024)


@contextmanager
def measure_stage(
    timings: MutableMapping[str, StageTiming],
    name: str,
    *,
    interval_seconds: float = 0.01,
) -> Iterator[None]:
    """Record one stage, merging repeated names by duration and peak RSS."""
    sampler = _Sampler(interval_seconds)
    started = time.perf_counter()
    sampler.start()
    try:
        yield
    finally:
        wall = time.perf_counter() - started
        peak = sampler.stop()
        previous = timings.get(name)
        timings[name] = StageTiming(
            wall_seconds=wall + (previous.wall_seconds if previous else 0.0),
            peak_rss_mb=max(peak, previous.peak_rss_mb if previous else 0.0),
        )
