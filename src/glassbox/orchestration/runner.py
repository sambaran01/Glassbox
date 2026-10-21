"""Portable subprocess execution with process-tree timeout and RSS watchdogs."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

import psutil

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import (
    FailureReason,
    GlassboxError,
)

TAIL_BYTES = 64 * 1024
SAMPLE_SECONDS = 0.1


@dataclass(frozen=True)
class RunnerResult:
    exit_code: int
    wall_seconds: float
    peak_rss_mb: float
    stdout_tail: str
    stderr_tail: str
    progress: tuple[dict[str, object], ...]
    watchdog_overshoot_mb: float = 0.0
    peak_rss_by_stage_mb: dict[str, float] = field(default_factory=dict)


class RunnerFailure(GlassboxError):
    """Typed subprocess failure retaining the captured process result."""

    def __init__(
        self, reason: FailureReason, message: str, result: RunnerResult
    ) -> None:
        super().__init__(reason, message)
        self.result = result


def _append_tail(tail: deque[str], line: str) -> None:
    tail.append(line)
    while (
        sum(len(item.encode("utf-8", errors="replace")) for item in tail) > TAIL_BYTES
    ):
        tail.popleft()


def _read_lines(
    stream_name: str, stream: TextIO, output: queue.Queue[tuple[str, str]]
) -> None:
    try:
        for line in iter(stream.readline, ""):
            output.put((stream_name, line))
    finally:
        stream.close()


def _tree(
    root: psutil.Process, known: dict[tuple[int, float], psutil.Process]
) -> list[psutil.Process]:
    result: list[psutil.Process] = []
    # Revisit descendants already observed before their parent exits or
    # re-parents them. Otherwise a live spawned worker can disappear from RSS
    # accounting and watchdog coverage when traversal starts at a dead root.
    frontier = [root, *known.values()]
    seen: set[tuple[int, float]] = set()
    while frontier:
        process = frontier.pop()
        try:
            key = (process.pid, process.create_time())
            if key in seen:
                continue
            seen.add(key)
            known[key] = process
            if _safe_running(process):
                result.append(process)
                frontier.extend(process.children(recursive=False))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return result


def _safe_running(process: psutil.Process) -> bool:
    try:
        return bool(process.is_running() and process.status() != psutil.STATUS_ZOMBIE)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def _kill_tree(known: dict[tuple[int, float], psutil.Process]) -> None:
    processes = list(known.values())
    for process in reversed(processes):
        try:
            process.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    if processes:
        psutil.wait_procs(processes, timeout=3)


def _terminate_tree(
    known: dict[tuple[int, float], psutil.Process], grace_seconds: float
) -> None:
    """Ask owned processes to stop, then force-kill survivors after a bound."""
    processes = list(known.values())
    for process in reversed(processes):
        try:
            process.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    _, alive = psutil.wait_procs(processes, timeout=grace_seconds)
    for process in reversed(alive):
        try:
            process.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    if alive:
        psutil.wait_procs(alive, timeout=3)


def _failure_reason(exit_code: int) -> FailureReason:
    if exit_code == 2 or exit_code == 4:
        return FailureReason.INVALID_CONFIG
    if exit_code == 3:
        return FailureReason.DATA_ERROR
    return FailureReason.TRAINER_ERROR


def run_subprocess(
    command: Sequence[str],
    cwd: str | Path,
    env: Mapping[str, str] | None,
    timeout: float,
    budget: ResourceBudget,
    on_progress: Callable[[dict[str, object]], None] | None = None,
    sample_interval: float = SAMPLE_SECONDS,
    cancel_event: threading.Event | None = None,
    cancel_grace_seconds: float = 5.0,
) -> RunnerResult:
    """Run a child with process-tree RSS sampling and typed failure mapping."""
    if not command or timeout <= 0 or sample_interval <= 0 or cancel_grace_seconds < 0:
        raise ValueError(
            "command, positive timeout/sample interval, and nonnegative "
            "cancel grace are required"
        )
    child_env = os.environ.copy()
    if env is not None:
        child_env.update(env)
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        child_env[name] = str(budget.threads)
    child_env["LIGHTGBM_NUM_THREADS"] = str(budget.threads)
    started = time.perf_counter()
    process = subprocess.Popen(
        list(command),
        cwd=Path(cwd),
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        shell=False,
    )
    assert process.stdout is not None and process.stderr is not None
    lines: queue.Queue[tuple[str, str]] = queue.Queue()
    readers = [
        threading.Thread(
            target=_read_lines, args=("stdout", process.stdout, lines), daemon=True
        ),
        threading.Thread(
            target=_read_lines, args=("stderr", process.stderr, lines), daemon=True
        ),
    ]
    for reader in readers:
        reader.start()
    stdout_tail: deque[str] = deque()
    stderr_tail: deque[str] = deque()
    progress: list[dict[str, object]] = []
    current_stage = "startup"
    stage_peak_rss: dict[str, int] = {}
    known: dict[tuple[int, float], psutil.Process] = {}
    try:
        root: psutil.Process | None = psutil.Process(process.pid)
    except psutil.NoSuchProcess:
        root = None
    max_rss = 0
    failure: tuple[FailureReason, str] | None = None
    watchdog_bytes = budget.watchdog_memory_gb() * 1024**3
    try:
        while (
            process.poll() is None
            or any(_safe_running(child) for child in known.values())
            or any(reader.is_alive() for reader in readers)
            or not lines.empty()
        ):
            while True:
                try:
                    stream_name, line = lines.get_nowait()
                except queue.Empty:
                    break
                tail = stdout_tail if stream_name == "stdout" else stderr_tail
                _append_tail(tail, line)
                if stream_name == "stdout":
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(parsed, dict):
                        progress.append(parsed)
                        stage_value = parsed.get("stage")
                        if isinstance(stage_value, str):
                            current_stage = stage_value
                        if on_progress is not None:
                            on_progress(parsed)
            active = _tree(root, known) if root is not None else []
            rss = 0
            for child_process in active:
                try:
                    rss += child_process.memory_info().rss
                except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
                    psutil.ZombieProcess,
                ):
                    continue
            max_rss = max(max_rss, rss)
            stage_peak_rss[current_stage] = max(
                stage_peak_rss.get(current_stage, 0), rss
            )
            elapsed = time.perf_counter() - started
            if cancel_event is not None and cancel_event.is_set():
                failure = (FailureReason.CANCELLED, "Subprocess cancellation requested")
                _terminate_tree(known, cancel_grace_seconds)
                break
            if rss > watchdog_bytes:
                failure = (
                    FailureReason.MEMORY_LIMIT,
                    f"Process tree RSS {rss} bytes exceeded 85% budget threshold "
                    f"{int(watchdog_bytes)} bytes",
                )
                _kill_tree(known)
                break
            if elapsed > timeout:
                failure = (
                    FailureReason.TIMEOUT,
                    f"Subprocess exceeded {timeout:g}s timeout",
                )
                _kill_tree(known)
                break
            time.sleep(sample_interval)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _kill_tree(known)
            process.wait()
        for reader in readers:
            reader.join(timeout=2)
        while not lines.empty():
            stream_name, line = lines.get_nowait()
            _append_tail(stdout_tail if stream_name == "stdout" else stderr_tail, line)
        result = RunnerResult(
            exit_code=int(process.returncode or 0),
            wall_seconds=time.perf_counter() - started,
            peak_rss_mb=max_rss / 1024**2,
            watchdog_overshoot_mb=(
                max(0.0, max_rss - watchdog_bytes) / 1024**2
                if failure is not None and failure[0] == FailureReason.MEMORY_LIMIT
                else 0.0
            ),
            peak_rss_by_stage_mb={
                stage: value / 1024**2 for stage, value in stage_peak_rss.items()
            },
            stdout_tail="".join(stdout_tail),
            stderr_tail="".join(stderr_tail),
            progress=tuple(progress),
        )
        if failure is not None:
            raise RunnerFailure(failure[0], failure[1], result)
        if result.exit_code != 0:
            reason = _failure_reason(result.exit_code)
            raise RunnerFailure(
                reason,
                f"Subprocess exited with code {result.exit_code}: "
                f"{result.stderr_tail[-1000:]}",
                result,
            )
        return result
    except BaseException:
        if process.poll() is None:
            _kill_tree(known)
        raise
