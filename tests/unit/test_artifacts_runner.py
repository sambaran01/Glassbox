"""Generated-source and monitored-runner regression coverage."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import FailureReason
from glassbox.orchestration import runner
from glassbox.orchestration.runner import RunnerFailure, run_subprocess


def test_runner_captures_progress_and_nonzero_exit() -> None:
    result = run_subprocess(
        [sys.executable, "-c", "import json; print(json.dumps({'stage':'ready'}))"],
        cwd=".",
        env={},
        timeout=10,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    assert result.progress == ({"stage": "ready"},)
    assert "ready" in result.peak_rss_by_stage_mb
    assert result.watchdog_overshoot_mb == 0
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [
                sys.executable,
                "-c",
                "import sys; print('bad', file=sys.stderr); sys.exit(3)",
            ],
            cwd=".",
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert captured.value.reason == FailureReason.DATA_ERROR
    assert "bad" in captured.value.result.stderr_tail


def test_runner_timeout_is_typed() -> None:
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            cwd=".",
            env={},
            timeout=0.1,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert captured.value.reason == FailureReason.TIMEOUT


def test_runner_cancellation_terminates_owned_process_tree(tmp_path: Path) -> None:
    import psutil

    cancellation = threading.Event()
    marker = tmp_path / "child.pid"

    def cancel_after_child_starts() -> None:
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        cancellation.set()

    thread = threading.Thread(target=cancel_after_child_starts)
    thread.start()
    child_script = (
        f"import os,time; open({str(marker)!r},'w').write(str(os.getpid())); "
        "time.sleep(30)"
    )
    script = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{child_script!r}]); "
        "time.sleep(30)"
    )
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", script],
            cwd=".",
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
            cancel_event=cancellation,
            cancel_grace_seconds=0.1,
        )
    thread.join()
    assert captured.value.reason == FailureReason.CANCELLED
    assert marker.exists()
    child_pid = int(marker.read_text())
    time.sleep(0.1)
    assert not psutil.pid_exists(child_pid)


def test_runner_memory_watchdog_kills_process_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import psutil

    # Keep the child process's import-time RSS below the mocked kill boundary;
    # the allocation then crosses it during sampling and exercises overshoot.
    monkeypatch.setattr(ResourceBudget, "watchdog_memory_gb", lambda self: 0.15)
    marker = tmp_path / "grandchild.pid"
    inner = (
        f"import os,time; open({str(marker)!r},'w').write(str(os.getpid())); "
        "x=bytearray(160*1024*1024); time.sleep(30)"
    )
    script = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{inner!r}]); time.sleep(30)"
    )
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", script],
            cwd=tmp_path,
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert captured.value.reason == FailureReason.MEMORY_LIMIT
    assert captured.value.result.watchdog_overshoot_mb > 0
    if marker.exists():
        pid = int(marker.read_text())
        time.sleep(0.1)
        assert not psutil.pid_exists(pid)


def test_runner_samples_more_frequently_and_records_fast_allocation_overshoot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ResourceBudget, "watchdog_memory_gb", lambda self: 0.1)
    script = (
        "x=bytearray(220*1024*1024); "
        "[x.__setitem__(i,1) for i in range(0,len(x),4096)]; "
        "import time; time.sleep(5)"
    )
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", script],
            cwd=".",
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
            sample_interval=0.1,
        )
    result = captured.value.result
    assert captured.value.reason == FailureReason.MEMORY_LIMIT
    assert result.peak_rss_mb > 100
    assert result.watchdog_overshoot_mb > 10


def test_runner_keeps_observed_child_in_watchdog_after_parent_exits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    marker = tmp_path / "child-ready"
    release = tmp_path / "allocate-now"
    child_script = tmp_path / "child.py"
    child_script.write_text(
        "from pathlib import Path\n"
        "import time\n"
        f"Path({str(marker)!r}).write_text('ready')\n"
        f"while not Path({str(release)!r}).exists():\n"
        "    time.sleep(0.01)\n"
        "data = bytearray(150 * 1024 * 1024)\n"
        "for offset in range(0, len(data), 4096):\n"
        "    data[offset] = 1\n"
        "time.sleep(1)\n",
        encoding="utf-8",
    )
    parent_script = tmp_path / "parent.py"
    parent_script.write_text(
        "from pathlib import Path\n"
        "import os\n"
        "import subprocess\n"
        "import sys\n"
        "import time\n"
        f"subprocess.Popen([sys.executable, {str(child_script)!r}])\n"
        f"while not Path({str(marker)!r}).exists():\n"
        "    time.sleep(0.01)\n"
        "time.sleep(0.2)\n"
        f"Path({str(release)!r}).touch()\n"
        "os._exit(0)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ResourceBudget, "watchdog_memory_gb", lambda self: 0.1)
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, str(parent_script)],
            cwd=tmp_path,
            env={},
            timeout=4,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
            sample_interval=0.02,
        )
    assert captured.value.reason == FailureReason.MEMORY_LIMIT
    assert captured.value.result.peak_rss_mb > 100


@pytest.mark.parametrize(
    ("exit_code", "reason"),
    [
        (1, FailureReason.TRAINER_ERROR),
        (2, FailureReason.INVALID_CONFIG),
        (3, FailureReason.DATA_ERROR),
        (4, FailureReason.INVALID_CONFIG),
    ],
)
def test_runner_maps_exit_codes(exit_code: int, reason: FailureReason) -> None:
    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", f"raise SystemExit({exit_code})"],
            cwd=".",
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert captured.value.reason == reason


def test_runner_handles_child_exit_before_process_monitor_attaches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_popen = subprocess.Popen
    real_process = runner.psutil.Process
    child_pid: int | None = None

    def popen_after_child_exit(*args: object, **kwargs: object) -> subprocess.Popen:
        nonlocal child_pid
        process = real_popen(*args, **kwargs)
        child_pid = process.pid
        process.wait(timeout=10)
        return process

    def process_for_pid(process_id: int | None = None, *args: object, **kwargs: object):
        if process_id == child_pid:
            raise runner.psutil.NoSuchProcess(process_id)
        return real_process(process_id, *args, **kwargs)

    monkeypatch.setattr(runner.subprocess, "Popen", popen_after_child_exit)
    monkeypatch.setattr(runner.psutil, "Process", process_for_pid)

    with pytest.raises(RunnerFailure) as captured:
        run_subprocess(
            [sys.executable, "-c", "raise SystemExit(1)"],
            cwd=".",
            env={},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )

    assert captured.value.reason == FailureReason.TRAINER_ERROR
