"""Verify the existing H3 matrix with measured host-memory preflights.

The older run_lending_club_matrix.py and its JSON remain historical evidence.
This runner writes independent records and copies the registered home before
each operation so experiment metadata and lockboxes cannot collide.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / ".venv" / "Scripts" / "glassbox.exe"
BASE_HOME = ROOT / "data" / "lending-club-audit-home"
OUT = ROOT / "benchmarks" / "results" / "audit" / "h3_verification"
BINARY = "477e1eca3bee5552c9a4c9dfac8af4c81ffe2e9bc0b8acdba78d31543d051b01"
FULL = "33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b"
EXCLUSIONS = ROOT / "data" / "lc_exclude.txt"
MIB = 1024**2
GIB = 1024**3
TIMEOUT_SECONDS = 40 * 60


def memory_snapshot() -> dict[str, int]:
    """Include controller RSS for audit, without reserving it twice."""
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return {
        "total_ram_bytes": vm.total,
        "available_ram_bytes": vm.available,
        "swap_used_bytes": swap.used,
        "controller_rss_bytes": psutil.Process().memory_info().rss,
    }


def required_available_bytes(estimated_tree_bytes: int, safety_mib: int) -> int:
    """Available RAM already excludes memory held by this controller."""
    return estimated_tree_bytes + safety_mib * MIB


def training_tree_estimate_bytes(
    plan_estimate_bytes: int,
    *,
    parent_mib: int,
    preparation_mib: int,
) -> int:
    """Trainer estimate is child RSS; add one concurrent CLI parent."""
    return max(plan_estimate_bytes + parent_mib * MIB, preparation_mib * MIB)


def _tree(root: psutil.Process) -> list[psutil.Process]:
    try:
        return [root, *root.children(recursive=True)]
    except psutil.Error:
        return [root]


def _kill_own_tree(root: psutil.Process) -> None:
    processes = _tree(root)
    for process in reversed(processes):
        try:
            process.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(processes, timeout=10)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def _save(report: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )


def _wait_for_headroom(required: int, wait_seconds: int) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    started = time.monotonic()
    while True:
        checks.append({"time_utc": datetime.now(UTC).isoformat(), **memory_snapshot()})
        if checks[-1]["available_ram_bytes"] >= required:
            return checks
        remaining = wait_seconds - (time.monotonic() - started)
        if remaining <= 0:
            return checks
        time.sleep(min(30.0, remaining))


def _attempt(
    report: dict[str, Any],
    *,
    label: str,
    kind: str,
    command: list[str],
    budget_gb: int,
    estimate_bytes: int,
    seed_home: Path,
    safety_mib: int,
    wait_seconds: int,
) -> dict[str, Any]:
    required = required_available_bytes(estimate_bytes, safety_mib)
    checks = _wait_for_headroom(required, wait_seconds)
    before = checks[-1]
    record: dict[str, Any] = {
        "label": label,
        "kind": kind,
        "command": command,
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "budget_gb": budget_gb,
        "watchdog_child_limit_bytes": int(budget_gb * GIB * 0.85),
        "estimated_process_tree_rss_bytes": estimate_bytes,
        "safety_margin_bytes": safety_mib * MIB,
        "required_available_ram_bytes": required,
        "preflight_checks": checks,
        "ram_swap_before": before,
    }
    if budget_gb * 1_000_000_000 > 0.7 * before["total_ram_bytes"]:
        record.update(
            status="SKIPPED_RESOURCE", reason="70% physical-RAM budget ceiling"
        )
    elif before["available_ram_bytes"] < required:
        record.update(
            status="SKIPPED_RESOURCE",
            reason="available RAM below measured estimate plus safety margin",
        )
    if "status" in record:
        record["ram_swap_after"] = memory_snapshot()
        report["operations"].append(record)
        _save(report)
        return record

    home = OUT / "homes" / label
    if home.exists():
        shutil.rmtree(home)
    shutil.copytree(seed_home, home)
    launch = memory_snapshot()
    record["ram_swap_before_launch"] = launch
    if launch["available_ram_bytes"] < required:
        record.update(
            status="SKIPPED_RESOURCE",
            reason="available RAM fell below preflight requirement after home copy",
            ram_swap_after=launch,
        )
        report["operations"].append(record)
        _save(report)
        return record

    logs = OUT / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stdout_path = logs / f"{label}.stdout.txt"
    stderr_path = logs / f"{label}.stderr.txt"
    started = time.monotonic()
    peak = 0
    reason: str | None = None
    with (
        stdout_path.open("w", encoding="utf-8") as stdout,
        stderr_path.open("w", encoding="utf-8") as stderr,
    ):
        child = subprocess.Popen(
            command,
            cwd=ROOT,
            env={**os.environ, "GLASSBOX_HOME": str(home)},
            stdout=stdout,
            stderr=stderr,
            text=True,
        )
        process = psutil.Process(child.pid)
        while child.poll() is None:
            rss = 0
            for member in _tree(process):
                try:
                    rss += member.memory_info().rss
                except psutil.Error:
                    pass
            peak = max(peak, rss)
            current = memory_snapshot()
            if current["swap_used_bytes"] - launch["swap_used_bytes"] > GIB:
                reason = "swap grew by more than 1 GiB"
            elif current["available_ram_bytes"] < safety_mib * MIB:
                reason = "host available RAM fell below safety margin"
            elif time.monotonic() - started > TIMEOUT_SECONDS:
                reason = "40-minute timeout"
            if reason is not None:
                _kill_own_tree(process)
                break
            time.sleep(0.1)
        exit_code = child.wait()
    record.update(
        status=(
            "ABORTED_RESOURCE"
            if reason is not None and reason != "40-minute timeout"
            else "TIMED_OUT"
            if reason is not None
            else "SUCCEEDED"
            if exit_code == 0
            else "FAILED"
        ),
        reason=reason,
        exit_code=exit_code,
        wall_seconds=time.monotonic() - started,
        peak_process_tree_rss_bytes=peak,
        ram_swap_after=memory_snapshot(),
        stdout_path=str(stdout_path.relative_to(ROOT)),
        stderr_path=str(stderr_path.relative_to(ROOT)),
        stdout_tail=stdout_path.read_text(encoding="utf-8", errors="replace")[-4000:],
        stderr_tail=stderr_path.read_text(encoding="utf-8", errors="replace")[-4000:],
    )
    if kind == "plan" and record["status"] == "SUCCEEDED":
        try:
            record["plan"] = json.loads(stdout_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            record["status"] = "FAILED"
            record["reason"] = "plan did not emit JSON"
    report["operations"].append(record)
    _save(report)
    return record


def _plan_command(family: str, budget: int, excluded: bool) -> list[str]:
    command = [
        str(CLI),
        "plan",
        BINARY,
        "--target",
        "loan_status",
        "--family",
        family,
        "--memory-gb",
        str(budget),
        "--time-minutes",
        "40",
        "--format",
        "json",
    ]
    if excluded:
        command.extend(["--exclude-file", str(EXCLUSIONS)])
    return command


def _run_command(
    label: str, dataset: str, budget: int, excluded: bool, models: str
) -> list[str]:
    command = [
        str(CLI),
        "run",
        dataset,
        "--target",
        "loan_status",
        "--models",
        models,
        "--memory-gb",
        str(budget),
        "--time-minutes",
        "40",
        "--yes",
        "--out",
        str(OUT / "packages" / label),
    ]
    if excluded:
        command.extend(["--exclude-file", str(EXCLUSIONS)])
    return command


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-home", type=Path, default=BASE_HOME)
    parser.add_argument("--safety-mib", type=int, default=256)
    parser.add_argument("--wait-seconds", type=int, default=30)
    parser.add_argument("--mode", choices=("plans", "runs", "all"), default="all")
    args = parser.parse_args()
    if not 128 <= args.safety_mib <= 1024 or not 0 <= args.wait_seconds <= 600:
        parser.error("safety-mib must be 128..1024 and wait-seconds must be 0..600")
    binary_path = args.seed_home / "datasets" / BINARY / "data.parquet"
    full_path = args.seed_home / "datasets" / FULL / "data.parquet"
    if not binary_path.is_file() or not full_path.is_file():
        parser.error("seed home must contain both registered H3 datasets")
    if (OUT / "results.json").exists():
        report = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    else:
        report = {
            "started_utc": datetime.now(UTC).isoformat(),
            "environment": {
                "platform": platform.platform(),
                "initial": memory_snapshot(),
            },
            "datasets": {
                "binary": {
                    "hash": BINARY,
                    "rows": pq.ParquetFile(binary_path).metadata.num_rows,
                },
                "full": {
                    "hash": FULL,
                    "rows": pq.ParquetFile(full_path).metadata.num_rows,
                },
            },
            "operations": [],
        }
    _save(report)
    completed = {item["label"] for item in report["operations"]}
    seed_home = args.seed_home
    if args.mode in ("plans", "all"):
        for excluded in (True, False):
            for family in ("linear", "gbdt"):
                for budget in (2, 3, 4, 5):
                    label = (
                        f"plan_{family}_{budget}gb_{'excluded' if excluded else 'all'}"
                    )
                    if label in completed:
                        continue
                    result = _attempt(
                        report,
                        label=label,
                        kind="plan",
                        command=_plan_command(family, budget, excluded),
                        budget_gb=budget,
                        estimate_bytes=750 * MIB,
                        seed_home=seed_home,
                        safety_mib=args.safety_mib,
                        wait_seconds=args.wait_seconds,
                    )
                    if result["status"] == "SUCCEEDED":
                        seed_home = OUT / "homes" / label
                    print(label, result["status"], flush=True)
    if args.mode in ("runs", "all"):
        plans = {
            item["label"]: item.get("plan")
            for item in report["operations"]
            if item["kind"] == "plan" and item["status"] == "SUCCEEDED"
        }
        matrix = [
            (
                f"binary_excluded_{budget}gb",
                BINARY,
                budget,
                True,
                "dummy,logistic,lightgbm",
            )
            for budget in (2, 3, 4, 5)
        ]
        matrix += [
            (f"binary_all_{budget}gb", BINARY, budget, False, "dummy,logistic,lightgbm")
            for budget in (3, 4)
        ]
        matrix += [
            ("binary_excluded_3gb_repeat", BINARY, 3, True, "dummy,logistic,lightgbm"),
            ("full_multiclass_3gb", FULL, 3, False, "dummy,lightgbm"),
        ]
        for label, dataset, budget, excluded, models in matrix:
            if label in completed:
                continue
            suffix = "excluded" if excluded else "all"
            selected = [
                plan["memory_estimate_bytes"]
                for family in ("linear", "gbdt")
                if (plan := plans.get(f"plan_{family}_{budget}gb_{suffix}"))
            ]
            model_estimate = max(selected, default=int(budget * GIB * 0.7))
            estimate = training_tree_estimate_bytes(
                model_estimate, parent_mib=750, preparation_mib=1107
            )
            result = _attempt(
                report,
                label=label,
                kind="training",
                command=_run_command(label, dataset, budget, excluded, models),
                budget_gb=budget,
                estimate_bytes=estimate,
                seed_home=seed_home,
                safety_mib=args.safety_mib,
                wait_seconds=args.wait_seconds,
            )
            result["selected_trainer_estimate_bytes"] = model_estimate
            _save(report)
            print(label, result["status"], flush=True)
    report["finished_utc"] = datetime.now(UTC).isoformat()
    _save(report)


if __name__ == "__main__":
    main()
