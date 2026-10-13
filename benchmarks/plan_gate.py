"""Measure the reviewable-plan workflow on a deterministic small dataset."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
from typer.testing import CliRunner

from benchmarks.harness import measure_subprocess


def _elapsed(operation: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    result = operation()
    return result, time.perf_counter() - started


def _worker() -> dict[str, Any]:
    from glassbox.artifacts.package import verify_manifest
    from glassbox.cli.main import app
    from glassbox.core.budget import ResourceBudget
    from glassbox.core.staging import create_staging_directory
    from glassbox.orchestration.coordinator import (
        coordinated_operation,
        recover_staging,
    )
    from glassbox.orchestration.runner import run_subprocess
    from glassbox.plans import load_plan, plan_identity

    with tempfile.TemporaryDirectory(prefix="glassbox-plan-bench-") as temp:
        root = Path(temp)
        source = root / "plan-fixture.parquet"
        rng = np.random.default_rng(407)
        feature = rng.normal(size=5_000).astype(np.float32)
        target = (feature + rng.normal(scale=0.8, size=5_000) > 0).astype(np.int8)
        pq.write_table(
            pa.table(
                {
                    "feature": feature,
                    "category": pa.array(np.where(feature > 0, "high", "low")),
                    "churn": target,
                }
            ),
            source,
        )
        home = root / "home"
        budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=15)
        os.environ.update(
            {
                "GLASSBOX_HOME": str(home),
                "GLASSBOX_MEMORY_GB": "2",
                "GLASSBOX_THREADS": "1",
                "GLASSBOX_TIME_MINUTES": "15",
            }
        )
        abandoned = create_staging_directory(
            home / "tmp",
            kind="ingest",
            destination=home / "datasets",
            operation_id="benchmark-abandoned",
        )
        (abandoned / "partial.parquet").write_bytes(b"partial")
        with coordinated_operation(home, "benchmark-admission", budget) as owner:
            recovery_started = time.perf_counter()
            recovery_actions = recover_staging(home, str(owner["operation_id"]))
            recovery_seconds = time.perf_counter() - recovery_started
            lock_acquisition_seconds = float(owner["lock_wait_seconds"])
            resource_admission_seconds = float(owner["resource_admission_seconds"])
        if not any(action["action"] == "removed" for action in recovery_actions):
            raise RuntimeError(f"staging recovery failed: {recovery_actions}")
        temp_peak_bytes = [0]
        stop_sampling = threading.Event()

        def sample_temp_usage() -> None:
            temp_root = home / "tmp"
            while not stop_sampling.is_set():
                current = (
                    sum(
                        path.stat().st_size
                        for path in temp_root.rglob("*")
                        if path.is_file()
                    )
                    if temp_root.exists()
                    else 0
                )
                temp_peak_bytes[0] = max(temp_peak_bytes[0], current)
                stop_sampling.wait(0.05)

        temp_sampler = threading.Thread(target=sample_temp_usage, daemon=True)
        temp_sampler.start()
        runner = CliRunner()
        elapsed: dict[str, float] = {}

        ingested, elapsed["ingest_seconds"] = _elapsed(
            lambda: runner.invoke(app, ["ingest", str(source)])
        )
        if ingested.exit_code:
            raise RuntimeError(f"ingest failed: {ingested.output}")
        dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
        evidence_path = root / "eda-evidence.json"
        eda_result, elapsed["eda_seconds"] = _elapsed(
            lambda: runner.invoke(
                app,
                [
                    "eda",
                    dataset_hash[:12],
                    "--target",
                    "churn",
                    "--preset",
                    "thorough",
                    "--memory-gb",
                    "2",
                    "--threads",
                    "1",
                    "--time-minutes",
                    "15",
                    "--analyzers",
                    "target,quality,leakage",
                    "--save-evidence",
                    str(evidence_path),
                    "--format",
                    "json",
                ],
            )
        )
        if eda_result.exit_code:
            raise RuntimeError(f"EDA failed: {eda_result.output}")
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        eda_report_path = root / "eda-report.html"
        eda_report, elapsed["eda_report_seconds"] = _elapsed(
            lambda: runner.invoke(
                app,
                [
                    "report",
                    "--evidence",
                    str(evidence_path),
                    "--output",
                    str(eda_report_path),
                ],
            )
        )
        if eda_report.exit_code:
            raise RuntimeError(f"EDA report failed: {eda_report.output}")
        plan_path = root / "plan.yaml"
        planned, elapsed["plan_generation_seconds"] = _elapsed(
            lambda: runner.invoke(
                app,
                [
                    "plan",
                    dataset_hash[:12],
                    "--target",
                    "churn",
                    "--family",
                    "linear",
                    "--memory-gb",
                    "2",
                    "--threads",
                    "1",
                    "--time-minutes",
                    "15",
                    "--output-yaml",
                    str(plan_path),
                    "--quiet",
                ],
            )
        )
        if planned.exit_code:
            raise RuntimeError(f"plan generation failed: {planned.output}")
        validated, elapsed["validation_seconds"] = _elapsed(
            lambda: runner.invoke(app, ["plan-validate", str(plan_path), "--quiet"])
        )
        if validated.exit_code:
            raise RuntimeError(f"plan validation failed: {validated.output}")
        plan = load_plan(plan_path)
        identity, elapsed["canonicalization_seconds"] = _elapsed(
            lambda: plan_identity(plan)
        )
        # Exercise the CLI approval path, including its Ledger write and atomic update.
        approval, elapsed["approval_seconds"] = _elapsed(
            lambda: runner.invoke(app, ["plan-approve", str(plan_path)])
        )
        if approval.exit_code:
            raise RuntimeError(f"plan approval failed: {approval.output}")
        run, elapsed["approved_execution_seconds"] = _elapsed(
            lambda: runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"])
        )
        if run.exit_code:
            raise RuntimeError(f"approved execution failed: {run.output}")
        match = re.search(r"Artifact: (.+?) \(\d+ bytes;", run.stdout)
        if match is None:
            raise RuntimeError(f"run did not report its package path: {run.stdout}")
        package = Path(match.group(1))
        manifest_errors = verify_manifest(package)
        if manifest_errors:
            raise RuntimeError(f"manifest verification failed: {manifest_errors}")
        plan_metadata = json.loads(
            (package / "metadata" / "plan.json").read_text(encoding="utf-8")
        )
        winner = str(plan_metadata["winner"])
        replay_dir = root / "replay"
        replay, elapsed["isolated_replay_seconds"] = _elapsed(
            lambda: run_subprocess(
                [
                    sys.executable,
                    "-B",
                    str(package / "source" / "training.py"),
                    "--data",
                    str(home / "datasets" / dataset_hash / "data.parquet"),
                    "--out",
                    str(replay_dir),
                    "--threads",
                    "1",
                ],
                cwd=package / "source",
                env={"PYTHONDONTWRITEBYTECODE": "1"},
                timeout=120,
                budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
            )
        )
        if replay.exit_code:
            raise RuntimeError(
                "generated training replay failed: "
                f"{replay.stdout_tail}\n{replay.stderr_tail}"
            )
        search, elapsed["successive_halving_seconds"] = _elapsed(
            lambda: runner.invoke(
                app,
                [
                    "run",
                    dataset_hash[:12],
                    "--target",
                    "churn",
                    "--models",
                    "dummy,logistic",
                    "--search-strategy",
                    "successive_halving",
                    "--initial-fraction",
                    "0.25",
                    "--reduction-factor",
                    "2",
                    "--max-search-rounds",
                    "2",
                    "--max-candidates",
                    "2",
                    "--bootstrap-repetitions",
                    "20",
                    "--memory-gb",
                    "2",
                    "--threads",
                    "1",
                    "--time-minutes",
                    "15",
                    "--yes",
                ],
            )
        )
        if search.exit_code:
            raise RuntimeError(f"successive-halving run failed: {search.output}")
        original_dir = package.parent / "runs" / winner / "output"
        replay_metrics = json.loads(
            (replay_dir / "metrics.json").read_text(encoding="utf-8")
        )
        original_metrics = json.loads(
            (original_dir / "metrics.json").read_text(encoding="utf-8")
        )
        replay_metrics_match = (
            replay_metrics["validation"] == original_metrics["validation"]
        )
        replay_predictions_match = pq.read_table(
            replay_dir / "predictions_validation_sample.parquet"
        ).equals(pq.read_table(original_dir / "predictions_validation_sample.parquet"))
        original_info = json.loads(
            (original_dir / "run_info.json").read_text(encoding="utf-8")
        )
        replay_info = json.loads(
            (replay_dir / "run_info.json").read_text(encoding="utf-8")
        )
        stop_sampling.set()
        temp_sampler.join(timeout=1)
        return {
            "rows": 5_000,
            "columns": 3,
            "dataset_seed": 407,
            "eda_resource_budget": {
                "memory_gb": 2,
                "threads": 1,
                "time_minutes": 15,
            },
            "eda_analyzers": [item["analyzer"] for item in evidence["results"]],
            "eda_preset_identity": evidence["metadata"]["preset_identity"],
            "eda_report_bytes": eda_report_path.stat().st_size,
            "standard_package_bytes": sum(
                path.stat().st_size for path in package.rglob("*") if path.is_file()
            ),
            "successive_halving_completed": True,
            "peak_temp_disk_bytes": temp_peak_bytes[0],
            "lock_acquisition_seconds": lock_acquisition_seconds,
            "resource_admission_seconds": resource_admission_seconds,
            "staging_recovery_seconds": recovery_seconds,
            "staging_recovery_actions": recovery_actions,
            "plan_identity": identity,
            "executed_plan_identity": plan_metadata["plan_identity"],
            "plan_identity_matches": identity == plan_metadata["plan_identity"],
            "manifest_verified": True,
            "replay_metrics_identical": replay_metrics_match,
            "replay_validation_predictions_identical": replay_predictions_match,
            "replay_partition_identity_matches": (
                replay_info["partition_identity"] == original_info["partition_identity"]
            ),
            "replay_peak_process_tree_rss_mb": replay.peak_rss_mb,
            "elapsed": elapsed,
        }


def _git_value(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False, timeout=5
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(_worker(), sort_keys=True))
        return
    memory_before = psutil.virtual_memory()
    swap_before = psutil.swap_memory()
    measured = measure_subprocess(
        [sys.executable, "-m", "benchmarks.plan_gate", "--worker"],
        cwd=Path(__file__).resolve().parents[1],
    )
    if measured.exit_code:
        raise SystemExit(
            f"benchmark worker failed ({measured.exit_code}): "
            f"{measured.stderr_tail}\n{measured.stdout_tail}"
        )
    memory_after = psutil.virtual_memory()
    swap_after = psutil.swap_memory()
    worker = json.loads(measured.stdout_tail.strip().splitlines()[-1])
    output = {
        "commit": _git_value("rev-parse", "HEAD"),
        "dirty": bool(_git_value("status", "--porcelain")),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "physical_memory_total_bytes": psutil.virtual_memory().total,
            "available_memory_before_bytes": memory_before.available,
            "available_memory_after_bytes": memory_after.available,
            "swap_used_before_bytes": swap_before.used,
            "swap_used_after_bytes": swap_after.used,
        },
        "wall_seconds": measured.wall_seconds,
        "peak_process_tree_rss_mb": measured.peak_rss_mb,
        **worker,
    }
    destination = (
        Path(__file__).resolve().parent / "results" / "audit" / "m2-reliability.json"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
