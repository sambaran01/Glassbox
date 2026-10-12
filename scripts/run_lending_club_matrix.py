"""Run the Lending Club model matrix with per-attempt resource records.

All outputs are written under the ignored benchmarks/results/audit directory.
The input CSV and registered Parquet datasets are read-only.
"""

from __future__ import annotations

import fnmatch
import importlib.metadata
import json
import os
import platform
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
GLASSBOX = ROOT / ".venv" / "Scripts" / "glassbox.exe"
HOME = ROOT / "data" / "lending-club-audit-home"
BINARY = "477e1eca3bee5552c9a4c9dfac8af4c81ffe2e9bc0b8acdba78d31543d051b01"
FULL = "33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b"
OUT = ROOT / "benchmarks" / "results" / "audit"
RESULT = OUT / "lending_club_matrix.json"
LOGS = OUT / "logs"
EXCLUSIONS = ROOT / "data" / "lc_exclude.txt"
GIB = 1024**3
MAX_WAIT = 600
TIMEOUT = 40 * 60

EXPLICIT = [
    "out_prncp",
    "out_prncp_inv",
    "total_pymnt",
    "total_pymnt_inv",
    "total_rec_prncp",
    "total_rec_int",
    "total_rec_late_fee",
    "recoveries",
    "collection_recovery_fee",
    "last_pymnt_d",
    "last_pymnt_amnt",
    "next_pymnt_d",
    "last_credit_pull_d",
    "last_fico_range_high",
    "last_fico_range_low",
    "hardship_flag",
    "hardship_type",
    "hardship_reason",
    "hardship_status",
    "hardship_amount",
    "hardship_start_date",
    "hardship_end_date",
    "hardship_length",
    "hardship_dpd",
    "hardship_loan_status",
    "payment_plan_start_date",
    "hardship_payoff_balance_amount",
    "hardship_last_payment_amount",
    "debt_settlement_flag",
    "debt_settlement_flag_date",
    "settlement_status",
    "settlement_date",
    "settlement_amount",
    "settlement_percentage",
    "settlement_term",
]
PATTERNS = [
    "hardship_*",
    "settlement_*",
    "debt_settlement_flag*",
    "payment_plan_start_date",
]


def snapshot() -> dict[str, int | float]:
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    return {
        "total_ram_bytes": vm.total,
        "available_ram_bytes": vm.available,
        "swap_total_bytes": sw.total,
        "swap_used_bytes": sw.used,
    }


def save(results: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    RESULT.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def kill_tree(root: psutil.Process) -> None:
    try:
        children = root.children(recursive=True)
    except psutil.Error:
        children = []
    for proc in children:
        try:
            proc.kill()
        except psutil.Error:
            pass
    try:
        root.kill()
    except psutil.Error:
        pass
    psutil.wait_procs(children + [root], timeout=10)


def tree_rss(root: psutil.Process) -> int:
    try:
        procs = [root, *root.children(recursive=True)]
    except psutil.Error:
        procs = [root]
    total = 0
    for proc in procs:
        try:
            total += proc.memory_info().rss
        except psutil.Error:
            continue
    return total


def execute(
    results: dict[str, Any],
    label: str,
    command: list[str],
    budget_gb: float,
    kind: str,
    **extra: Any,
) -> dict[str, Any]:
    budget_bytes = int(budget_gb * 1_000_000_000)
    ram_limit_bytes = int(psutil.virtual_memory().total * 0.70)
    before = snapshot()
    rec: dict[str, Any] = {
        "label": label,
        "kind": kind,
        "command": command,
        "budget_gb": budget_gb,
        "commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip(),
        "dirty": bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ROOT,
                capture_output=True,
                text=True,
            ).stdout.strip()
        ),
        "ram_swap_before": before,
        **extra,
    }
    if budget_bytes > ram_limit_bytes:
        rec.update(
            status="skipped_total_ram_limit",
            error=f"budget {budget_gb} GB exceeds 70% of total physical RAM",
            ram_limit_bytes=ram_limit_bytes,
        )
        rec["ram_swap_after"] = snapshot()
        results["operations"].append(rec)
        save(results)
        return rec
    required = budget_bytes + int(1.5 * GIB)
    deadline = time.monotonic() + MAX_WAIT
    while before["available_ram_bytes"] < required and time.monotonic() < deadline:
        time.sleep(30)
        before = snapshot()
        rec.setdefault("wait_checks", []).append(
            {"time_utc": datetime.now(UTC).isoformat(), **before}
        )
        results["active_operation"] = rec
        save(results)
    if before["available_ram_bytes"] < required:
        rec.update(
            status="skipped_available_ram",
            measured_available_ram_bytes=before["available_ram_bytes"],
            required_available_ram_bytes=required,
        )
        rec["ram_swap_after"] = snapshot()
        results["operations"].append(rec)
        results.pop("active_operation", None)
        save(results)
        return rec

    LOGS.mkdir(parents=True, exist_ok=True)
    stdout_path, stderr_path = (
        LOGS / f"{label}.stdout.txt",
        LOGS / f"{label}.stderr.txt",
    )
    started = time.monotonic()
    peak = 0
    swap_start = int(before["swap_used_bytes"])
    timed_out = swapping = False
    with (
        stdout_path.open("w", encoding="utf-8", errors="replace") as stdout,
        stderr_path.open("w", encoding="utf-8", errors="replace") as stderr,
    ):
        proc = subprocess.Popen(
            command,
            cwd=ROOT,
            env={**os.environ, "GLASSBOX_HOME": str(HOME)},
            stdout=stdout,
            stderr=stderr,
            text=True,
        )
        root = psutil.Process(proc.pid)
        while proc.poll() is None:
            peak = max(peak, tree_rss(root))
            current_swap = int(psutil.swap_memory().used)
            if current_swap - swap_start > GIB:
                swapping = True
                kill_tree(root)
                break
            if time.monotonic() - started > TIMEOUT:
                timed_out = True
                kill_tree(root)
                break
            time.sleep(0.1)
        try:
            code = proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            kill_tree(root)
            code = proc.poll()
    wall = time.monotonic() - started
    after = snapshot()
    rec.update(
        {
            "status": "swapping_aborted"
            if swapping
            else "killed_timeout"
            if timed_out
            else "succeeded"
            if code == 0
            else "failed",
            "exit_code": code,
            "wall_seconds": wall,
            "peak_tree_rss_bytes": peak,
            "peak_rss_budget_ratio": peak / budget_bytes,
            "ram_swap_after": after,
            "swap_growth_bytes": int(after["swap_used_bytes"]) - swap_start,
            "stdout_path": str(stdout_path.relative_to(ROOT)),
            "stderr_path": str(stderr_path.relative_to(ROOT)),
            "stdout": stdout_path.read_text(encoding="utf-8", errors="replace")[
                -20000:
            ],
            "stderr": stderr_path.read_text(encoding="utf-8", errors="replace")[
                -20000:
            ],
        }
    )
    if timed_out:
        rec["error"] = "Exceeded 40-minute watchdog; own process tree terminated."
    elif swapping:
        rec["error"] = (
            "swapping: swap usage grew by more than 1 GiB during run; "
            "own process tree terminated."
        )
    results["operations"].append(rec)
    results.pop("active_operation", None)
    save(results)
    print(
        json.dumps(
            {
                k: rec.get(k)
                for k in (
                    "label",
                    "status",
                    "wall_seconds",
                    "peak_tree_rss_bytes",
                    "swap_growth_bytes",
                    "exit_code",
                )
            }
        ),
        flush=True,
    )
    return rec


def main() -> None:
    full_path = HOME / "datasets" / FULL / "data.parquet"
    binary_path = HOME / "datasets" / BINARY / "data.parquet"
    schema_columns = pq.read_schema(binary_path).names
    expanded = sorted(
        {name for name in EXPLICIT if name in schema_columns}
        | {
            name
            for name in schema_columns
            if any(fnmatch.fnmatchcase(name, pattern) for pattern in PATTERNS)
        }
    )
    results: dict[str, Any] = {
        "started_utc": datetime.now(UTC).isoformat(),
        "commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "glassbox": importlib.metadata.version("glassbox"),
            "psutil": importlib.metadata.version("psutil"),
            "initial_ram_swap": snapshot(),
        },
        "datasets": {
            "binary": {
                "rows": pq.ParquetFile(binary_path).metadata.num_rows,
                "columns": len(schema_columns),
                "path": str(binary_path),
            },
            "full": {
                "rows": pq.ParquetFile(full_path).metadata.num_rows,
                "columns": len(pq.read_schema(full_path).names),
                "path": str(full_path),
            },
        },
        "exclusion_file": str(EXCLUSIONS),
        "expanded_exclusions": expanded,
        "missing_explicit_exclusions": sorted(set(EXPLICIT) - set(schema_columns)),
        "operations": [],
    }
    EXCLUSIONS.write_text("\n".join([*EXPLICIT, *PATTERNS]) + "\n", encoding="utf-8")
    save(results)
    # Planning is completed before the model matrix, with each plan individually gated.
    for excluded in (True, False):
        for family in ("linear", "gbdt"):
            for budget in (2, 3, 4, 5):
                label = f"plan_{family}_{budget}gb_{'excluded' if excluded else 'all'}"
                cmd = [
                    str(GLASSBOX),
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
                    "--quiet",
                ]
                if excluded:
                    cmd += ["--exclude-file", str(EXCLUSIONS)]
                execute(
                    results,
                    label,
                    cmd,
                    budget,
                    "plan",
                    exclusions=excluded,
                    family=family,
                )
    matrix: list[tuple[str, str, int, bool, str]] = []
    for budget in (2, 3, 4, 5):
        matrix.append(
            (
                f"binary_excluded_{budget}gb",
                BINARY,
                budget,
                True,
                "dummy,logistic,lightgbm",
            )
        )
    for budget in (3, 4):
        matrix.append(
            (f"binary_all_{budget}gb", BINARY, budget, False, "dummy,logistic,lightgbm")
        )
    matrix.append(
        ("binary_excluded_3gb_repeat", BINARY, 3, True, "dummy,logistic,lightgbm")
    )
    matrix.append(("full_multiclass_3gb", FULL, 3, False, "dummy,lightgbm"))
    for label, dataset, budget, excluded, models in matrix:
        cmd = [
            str(GLASSBOX),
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
            cmd += ["--exclude-file", str(EXCLUSIONS)]
        result = execute(
            results,
            label,
            cmd,
            budget,
            "training",
            exclusions=excluded,
            dataset=dataset,
            models=models,
        )
        if label == "full_multiclass_3gb" and result["status"] == "failed":
            text = result.get("stdout", "") + result.get("stderr", "")
            result["multiclass_error_detected"] = True
            result["suggested_derive_command"] = next(
                (
                    line.strip()
                    for line in text.splitlines()
                    if "glassbox derive" in line
                ),
                None,
            )
            save(results)
            # Preserve the suggested derive command for the required retry.
            if result["suggested_derive_command"]:
                result["filtered_multiclass_attempt_note"] = (
                    "Suggested derive command recorded for the filtered retry."
                )
                save(results)
    results["finished_utc"] = datetime.now(UTC).isoformat()
    save(results)


if __name__ == "__main__":
    main()
