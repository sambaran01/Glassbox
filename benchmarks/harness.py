"""Subprocess measurement helpers for reproducible benchmark runs."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO

import psutil

MB = 1024 * 1024
TAIL_BYTES = 1024 * 1024
SAMPLE_INTERVAL_SECONDS = 0.05


@dataclass(frozen=True)
class SubprocessResult:
    """Timing, resource, and output tail for one measured process tree."""

    wall_seconds: float
    peak_rss_mb: float
    cpu_seconds: float
    cpu_utilization: float
    exit_code: int
    stdout_tail: str
    stderr_tail: str
    peak_rss_mb_os: float | None = None

    def as_dict(self) -> dict[str, float | int | str | None]:
        return asdict(self)


def _safe_alive(process: psutil.Process) -> bool:
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def _read_tail(stream: BinaryIO) -> str:
    stream.flush()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(max(0, size - TAIL_BYTES))
    return stream.read().decode("utf-8", errors="replace")


def measure_subprocess(
    cmd: Sequence[str],
    cwd: str | Path | None = None,
    sample_interval: float = SAMPLE_INTERVAL_SECONDS,
) -> SubprocessResult:
    """Run and measure a command, summing resources across its process tree."""
    if not cmd:
        raise ValueError("cmd must not be empty")
    if sample_interval <= 0:
        raise ValueError("sample_interval must be positive")

    tracked: dict[tuple[int, float], psutil.Process] = {}
    cpu_by_process: dict[tuple[int, float], float] = {}
    peak_rss_bytes = 0
    peak_os_by_process: dict[tuple[int, float], int] = {}
    started = time.perf_counter()
    with (
        tempfile.TemporaryFile() as stdout_file,
        tempfile.TemporaryFile() as stderr_file,
    ):
        child = subprocess.Popen(
            list(cmd),
            cwd=cwd,
            stdout=stdout_file,
            stderr=stderr_file,
            shell=False,
        )
        try:
            root = psutil.Process(child.pid)
            root_key = (root.pid, root.create_time())
            tracked[root_key] = root
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            root = None

        while True:
            frontier = [root] if root is not None else []
            frontier.extend(tracked.values())
            visited: set[tuple[int, float]] = set()
            active_rss: list[int] = []
            while frontier:
                process = frontier.pop()
                if not _safe_alive(process):
                    continue
                try:
                    key = (process.pid, process.create_time())
                    if key in visited:
                        continue
                    visited.add(key)
                    tracked[key] = process
                    frontier.extend(process.children(recursive=False))
                    memory = process.memory_info()
                    active_rss.append(memory.rss)
                    cpu = process.cpu_times()
                    cpu_by_process[key] = max(
                        cpu_by_process.get(key, 0.0), cpu.user + cpu.system
                    )
                    peak_wset = getattr(memory, "peak_wset", None)
                    if isinstance(peak_wset, int):
                        peak_os_by_process[key] = max(
                            peak_os_by_process.get(key, 0), peak_wset
                        )
                except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
                    psutil.ZombieProcess,
                ):
                    continue

            peak_rss_bytes = max(peak_rss_bytes, sum(active_rss))
            root_running = child.poll() is None
            tree_running = any(_safe_alive(process) for process in tracked.values())
            if not root_running and not tree_running:
                break
            time.sleep(sample_interval)

        exit_code = child.wait()
        wall_seconds = time.perf_counter() - started
        cpu_seconds = sum(cpu_by_process.values())
        peak_os_bytes = sum(peak_os_by_process.values())
        return SubprocessResult(
            wall_seconds=wall_seconds,
            peak_rss_mb=peak_rss_bytes / MB,
            cpu_seconds=cpu_seconds,
            cpu_utilization=cpu_seconds / wall_seconds if wall_seconds else 0.0,
            exit_code=exit_code,
            stdout_tail=_read_tail(stdout_file),
            stderr_tail=_read_tail(stderr_file),
            peak_rss_mb_os=peak_os_bytes / MB if peak_os_bytes else None,
        )
