"""Subprocess measurement helpers for reproducible benchmark runs."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psutil

MB = 1024 * 1024
TAIL_BYTES = 1024 * 1024
SAMPLE_INTERVAL_SECONDS = 0.05


@dataclass(frozen=True)
class SubprocessResult:
    """Timing and sampled memory facts for one managed process tree.

    Tree peaks are maxima of concurrent samples. Per-process Windows peaks are
    lifetime peaks and their sum is deliberately exposed under a different
    name because that sum need not have occurred concurrently.
    """

    wall_seconds: float
    peak_rss_mb: float
    cpu_seconds: float
    cpu_utilization: float
    exit_code: int
    stdout_tail: str
    stderr_tail: str
    sampled_peak_process_tree_working_set_mb: float | None = None
    sum_individual_peak_working_sets_mb: float | None = None
    last_observed_process_tree_rss_mb: float | None = None
    last_observed_process_tree_working_set_mb: float | None = None
    per_process_peak_working_sets: tuple[dict[str, float | int], ...] = ()
    host_available_before_bytes: int = 0
    minimum_host_available_bytes: int = 0
    host_available_after_bytes: int = 0

    @property
    def peak_rss_mb_os(self) -> float | None:
        """Deprecated historical metric: sum of individual process peaks."""
        return self.sum_individual_peak_working_sets_mb

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _safe_alive(process: psutil.Process) -> bool:
    try:
        return bool(process.is_running() and process.status() != psutil.STATUS_ZOMBIE)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def _read_tail(stream: Any) -> str:
    stream.flush()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(max(0, size - TAIL_BYTES))
    content: bytes = stream.read()
    return content.decode("utf-8", errors="replace")


def _cleanup_owned_process_tree(
    child: subprocess.Popen[bytes], tracked: dict[tuple[int, float], psutil.Process]
) -> None:
    """Stop only processes created beneath this measurement's child process."""
    owned_by_key = dict(tracked)
    if child.poll() is None:
        try:
            root = psutil.Process(child.pid)
            key = (root.pid, root.create_time())
            owned_by_key.setdefault(key, root)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    frontier = list(owned_by_key.values())
    while frontier:
        process = frontier.pop()
        try:
            descendants = process.children(recursive=False)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        for descendant in descendants:
            try:
                key = (descendant.pid, descendant.create_time())
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if key not in owned_by_key:
                owned_by_key[key] = descendant
                frontier.append(descendant)

    owned = list(owned_by_key.values())
    for process in reversed(owned):
        try:
            if _safe_alive(process):
                process.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    _, alive = psutil.wait_procs(owned, timeout=2)
    for process in reversed(alive):
        try:
            process.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    if alive:
        psutil.wait_procs(alive, timeout=2)
    if child.poll() is None:
        child.kill()
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def measure_subprocess(
    cmd: Sequence[str],
    cwd: str | Path | None = None,
    sample_interval: float = SAMPLE_INTERVAL_SECONDS,
    env: Mapping[str, str] | None = None,
) -> SubprocessResult:
    """Run and measure a command, summing resources across its process tree."""
    if not cmd:
        raise ValueError("cmd must not be empty")
    if sample_interval <= 0:
        raise ValueError("sample_interval must be positive")

    tracked: dict[tuple[int, float], psutil.Process] = {}
    cpu_by_process: dict[tuple[int, float], float] = {}
    peak_rss_bytes = 0
    peak_working_set_by_process: dict[tuple[int, float], int] = {}
    peak_concurrent_working_set_bytes = 0
    last_tree_rss_bytes: int | None = None
    last_tree_working_set_bytes: int | None = None
    host_available_before = int(psutil.virtual_memory().available)
    minimum_host_available = host_available_before
    started = time.perf_counter()
    with (
        tempfile.TemporaryFile() as stdout_file,
        tempfile.TemporaryFile() as stderr_file,
    ):
        child = subprocess.Popen(
            list(cmd),
            cwd=cwd,
            env=None if env is None else {**os.environ, **env},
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

        try:
            while True:
                frontier = [root] if root is not None else []
                frontier.extend(tracked.values())
                visited: set[tuple[int, float]] = set()
                active_rss: list[int] = []
                active_working_set: list[int] = []
                complete_working_set_sample = True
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
                        working_set = getattr(memory, "wset", None)
                        if isinstance(working_set, int):
                            active_working_set.append(working_set)
                        else:
                            complete_working_set_sample = False
                        peak_working_set = getattr(memory, "peak_wset", None)
                        if isinstance(peak_working_set, int):
                            peak_working_set_by_process[key] = max(
                                peak_working_set_by_process.get(key, 0),
                                peak_working_set,
                            )
                        cpu = process.cpu_times()
                        cpu_by_process[key] = max(
                            cpu_by_process.get(key, 0.0), cpu.user + cpu.system
                        )
                    except (
                        psutil.NoSuchProcess,
                        psutil.AccessDenied,
                        psutil.ZombieProcess,
                    ):
                        continue

                current_rss = sum(active_rss)
                peak_rss_bytes = max(peak_rss_bytes, current_rss)
                if active_rss:
                    last_tree_rss_bytes = current_rss
                if active_working_set and complete_working_set_sample:
                    current_working_set = sum(active_working_set)
                    peak_concurrent_working_set_bytes = max(
                        peak_concurrent_working_set_bytes, current_working_set
                    )
                    last_tree_working_set_bytes = current_working_set
                minimum_host_available = min(
                    minimum_host_available,
                    int(psutil.virtual_memory().available),
                )
                root_running = child.poll() is None
                tree_running = any(_safe_alive(process) for process in tracked.values())
                if not root_running and not tree_running:
                    break
                time.sleep(sample_interval)
        except BaseException:
            _cleanup_owned_process_tree(child, tracked)
            raise

        exit_code = child.wait()
        wall_seconds = time.perf_counter() - started
        cpu_seconds = sum(cpu_by_process.values())
        host_available_after = int(psutil.virtual_memory().available)
        per_process_peaks = tuple(
            {
                "pid": pid,
                "create_time": create_time,
                "peak_working_set_bytes": peak_bytes,
            }
            for (pid, create_time), peak_bytes in sorted(
                peak_working_set_by_process.items()
            )
        )
        individual_peak_sum = sum(peak_working_set_by_process.values())
        return SubprocessResult(
            wall_seconds=wall_seconds,
            peak_rss_mb=peak_rss_bytes / MB,
            cpu_seconds=cpu_seconds,
            cpu_utilization=cpu_seconds / wall_seconds if wall_seconds else 0.0,
            exit_code=exit_code,
            stdout_tail=_read_tail(stdout_file),
            stderr_tail=_read_tail(stderr_file),
            sampled_peak_process_tree_working_set_mb=(
                peak_concurrent_working_set_bytes / MB
                if peak_concurrent_working_set_bytes
                else None
            ),
            sum_individual_peak_working_sets_mb=(
                individual_peak_sum / MB if individual_peak_sum else None
            ),
            last_observed_process_tree_rss_mb=(
                last_tree_rss_bytes / MB if last_tree_rss_bytes is not None else None
            ),
            last_observed_process_tree_working_set_mb=(
                last_tree_working_set_bytes / MB
                if last_tree_working_set_bytes is not None
                else None
            ),
            per_process_peak_working_sets=per_process_peaks,
            host_available_before_bytes=host_available_before,
            minimum_host_available_bytes=minimum_host_available,
            host_available_after_bytes=host_available_after,
        )
