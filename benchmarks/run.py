"""Run reproducible DuckDB scenarios over generated Parquet datasets."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

import duckdb
import psutil

from benchmarks.generate import generate
from benchmarks.harness import measure_subprocess
from benchmarks.scenarios import SCENARIOS
from glassbox.modeling.preprocessing.planner import memory_estimate_status

INGEST_SCENARIOS = {"ingest_csv", "ingest_csv_real", "dataset_hash"}
EDA_SCENARIOS = {
    "eda_numerical",
    "eda_categorical",
    "eda_datetime",
    "eda_target",
    "eda_quality",
    "eda_correlation",
    "eda_leakage",
    "eda_advanced",
    "eda_all",
}
SPLIT_SCENARIOS = {"split_temporal", "split_group"}

PACKAGE_VERSIONS = {
    "duckdb": "duckdb",
    "pyarrow": "pyarrow",
    "numpy": "numpy",
    "scikit_learn": "scikit-learn",
    "lightgbm": "lightgbm",
    "glassbox": "glassbox",
}


def _cpu_model() -> str:
    model = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "")
    if model:
        return model.strip()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                return line.split(":", 1)[1].strip()
    return platform.machine() or "unknown"


def _git_commit(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _git_dirty(root: Path) -> bool | None:
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return bool(result.stdout.strip()) if result.returncode == 0 else None


def _number(value: object, default: float) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def collect_environment(root: str | Path | None = None) -> dict[str, object]:
    """Collect machine, OS, Python, dependency, and Git information."""
    project_root = Path(root) if root is not None else Path.cwd()
    versions: dict[str, str] = {}
    for key, distribution in PACKAGE_VERSIONS.items():
        try:
            versions[key] = metadata.version(distribution)
        except metadata.PackageNotFoundError:
            versions[key] = "unknown"
    return {
        "cpu_model": _cpu_model(),
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "total_ram_bytes": psutil.virtual_memory().total,
        "disk_total_bytes": psutil.disk_usage(str(project_root)).total,
        "disk_free_bytes": psutil.disk_usage(str(project_root)).free,
        "os": platform.platform(),
        "python": platform.python_version(),
        "versions": versions,
        "git_commit": _git_commit(project_root),
        "working_tree_dirty": _git_dirty(project_root),
    }


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", required=True)
    parser.add_argument("--memory-gb", type=float, nargs="+", default=[3.0])
    parser.add_argument(
        "--duckdb-memory-fraction", type=float, nargs="+", default=[0.7]
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument(
        "--families", choices=("linear", "gbdt"), nargs="+", default=["linear", "gbdt"]
    )
    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=(
            "all",
            *SCENARIOS,
            *sorted(EDA_SCENARIOS),
            *sorted(SPLIT_SCENARIOS),
            "profile",
            "plan",
            "load_features",
            "fit_transform",
            "plan_end_to_end",
            "eda_numerical",
            "eda_categorical",
            "eda_all",
            "split_temporal",
            "split_group",
            "train_model",
            "glassbox_run",
            "successive_halving",
            *sorted(INGEST_SCENARIOS),
        ),
        default=["all"],
    )
    parser.add_argument("--out", type=Path, default=Path("benchmarks/results"))
    parser.add_argument("--repeat-successes", type=int, default=0)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--repeat-2m", type=int, default=3)
    parser.add_argument("--repeat-failures", action="store_true")
    return parser.parse_args(argv)


def validate_memory_estimates(
    records: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Check each measured trainer peak is bounded by its frozen estimate."""
    checks: list[dict[str, object]] = []
    for record in records:
        worker = record.get("worker", {})
        if not isinstance(worker, dict):
            continue
        model_runs = worker.get("runs")
        candidates = model_runs if isinstance(model_runs, list) else [worker]
        for run in candidates:
            if not isinstance(run, dict):
                continue
            estimate = run.get("estimated_peak_bytes", run.get("memory_estimate_bytes"))
            peak = run.get("peak_rss_mb")
            if peak is None:
                metrics = record.get("metrics")
                if isinstance(metrics, dict):
                    peak = metrics.get("peak_rss_mb")
            if estimate is None or peak is None:
                continue
            run_info = run.get("run_info", {})
            hash_check = (
                run_info.get("hash_check") if isinstance(run_info, dict) else None
            )
            shared_hash_phase = (
                run.get("model") == "dummy" and hash_check == "skipped_by_runner"
            )
            checks.append(
                {
                    "rows": record.get("rows"),
                    "memory_gb": record.get("memory_gb"),
                    "model": run.get("model", record.get("model", "unknown")),
                    "estimated_peak_bytes": int(estimate),
                    "measured_peak_rss_mb": float(peak),
                    "status": (
                        "phase_mismatch_shared_hash"
                        if shared_hash_phase
                        else memory_estimate_status(int(estimate), float(peak))
                    ),
                    "measurement_boundary": "generated_candidate_process_tree",
                    "hash_check": hash_check,
                    "comparable_phase": not shared_hash_phase,
                    "phase_note": (
                        "The Dummy estimate includes standalone hash-verification "
                        "work, while this candidate reused the runner's verified "
                        "hash"
                        if shared_hash_phase
                        else None
                    ),
                }
            )
    return checks


def _scenario_names(requested: list[str]) -> list[str]:
    return (
        [
            *SCENARIOS,
            *sorted(EDA_SCENARIOS),
            *sorted(SPLIT_SCENARIOS),
            "profile",
            *sorted(INGEST_SCENARIOS),
        ]
        if "all" in requested
        else requested
    )


def _copy_parquet_to_csv(source: Path, destination: Path) -> None:
    """Stream Parquet to CSV as an unmeasured benchmark setup step."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    literal = "'" + str(destination.absolute()).replace("'", "''") + "'"
    try:
        with duckdb.connect(database=":memory:") as connection:
            connection.execute(
                f"COPY (SELECT * FROM read_parquet(?)) TO {literal} "
                "(FORMAT CSV, HEADER true)",
                [str(source.absolute())],
            )
    except duckdb.Error as exc:
        raise RuntimeError(f"Could not prepare benchmark CSV: {exc}") from exc


def run_benchmarks(
    sizes: list[int],
    memory_gb: list[float],
    threads: int,
    scenarios: list[str],
    out: str | Path,
    *,
    root: str | Path | None = None,
    dataset_dir: str | Path | None = None,
    repeat_successes: int = 0,
    repeats: int = 1,
    repeat_2m: int = 3,
    repeat_failures: bool = False,
    duckdb_memory_fractions: list[float] | None = None,
    families: list[str] | None = None,
) -> Path:
    """Generate missing datasets and measure each size/budget/scenario tuple."""
    project_root = (
        Path(root) if root is not None else Path(__file__).resolve().parents[1]
    )
    output_dir = Path(out)
    output_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = (
        Path(dataset_dir) if dataset_dir is not None else project_root / "data"
    )
    datasets_dir.mkdir(parents=True, exist_ok=True)
    selected_scenarios = _scenario_names(scenarios)
    needs_synthetic_dataset = any(
        scenario != "ingest_csv_real" for scenario in selected_scenarios
    )
    model_scenarios = {"plan", "load_features", "fit_transform", "plan_end_to_end"}
    selected_families = families or ["linear", "gbdt"]
    scenario_jobs: list[tuple[str, str | None, str | None]] = []
    for scenario in selected_scenarios:
        if scenario == "train_model":
            scenario_jobs.extend(
                [
                    (scenario, "linear", "dummy"),
                    (scenario, "linear", "logistic"),
                    (scenario, "gbdt", "lightgbm"),
                ]
            )
        elif scenario == "successive_halving":
            scenario_jobs.append((scenario, None, None))
        else:
            scenario_jobs.extend(
                (scenario, family, None)
                for family in (
                    selected_families if scenario in model_scenarios else [None]
                )
            )
    memory_fractions = duckdb_memory_fractions or [0.7]
    datasets: dict[int, Path] = {}
    for rows in sizes if needs_synthetic_dataset else []:
        dataset_path = datasets_dir / f"synth_{rows}.parquet"
        if rows == 2_000_000:
            existing_two_million = datasets_dir / "synth_2m.parquet"
            if existing_two_million.is_file():
                dataset_path = existing_two_million
        if not dataset_path.is_file():
            generate(rows=rows, cols=50, out=dataset_path)
        datasets[rows] = dataset_path

    if selected_scenarios and any(item in EDA_SCENARIOS for item in selected_scenarios):
        # Warm profile/classification caches outside each measured EDA worker.
        for dataset_path in datasets.values():
            warm_command = [
                sys.executable,
                "-m",
                "benchmarks.worker",
                "--scenario",
                "profile",
                "--dataset",
                str(dataset_path.absolute()),
                "--memory-gb",
                str(max(memory_gb)),
                "--threads",
                str(threads),
                "--profile-cache-dir",
                str((datasets_dir / ".benchmark-profile-cache").absolute()),
            ]
            subprocess.run(
                warm_command,
                cwd=project_root,
                check=True,
                capture_output=True,
                text=True,
            )

    csv_temp = tempfile.TemporaryDirectory(prefix="glassbox-csv-", dir=datasets_dir)
    csv_root = Path(csv_temp.name)
    csv_datasets: dict[int, Path] = {}
    if "ingest_csv" in selected_scenarios:
        for rows, parquet_path in datasets.items():
            csv_path = csv_root / f"synth_{rows}.csv"
            _copy_parquet_to_csv(parquet_path, csv_path)
            csv_datasets[rows] = csv_path

    environment = collect_environment(project_root)
    records: list[dict[str, object]] = []
    real_csv = project_root / "data" / "accepted_2007_to_2018Q4.csv"
    benchmark_rows = sizes if needs_synthetic_dataset else [0]
    for rows in benchmark_rows:
        dataset = datasets.get(rows)
        for budget_gb in memory_gb:
            for memory_fraction in memory_fractions:
                for scenario, family, model_name in scenario_jobs:
                    if scenario == "ingest_csv_real":
                        if not real_csv.is_file():
                            records.append(
                                {
                                    "rows": 0,
                                    "scenario": scenario,
                                    "model": model_name,
                                    "family": family,
                                    "memory_gb": budget_gb,
                                    "duckdb_memory_fraction": memory_fraction,
                                    "threads": threads,
                                    "repeat_index": 0,
                                    "dataset": str(real_csv),
                                    "dataset_file_bytes": None,
                                    "rows_processed": 0,
                                    "operation_seconds": 0.0,
                                    "status": "skipped_missing_input",
                                    "error": "Real Lending Club CSV is absent",
                                }
                            )
                            continue
                        input_dataset = real_csv
                    else:
                        if dataset is None:
                            raise RuntimeError(
                                f"Scenario {scenario} requires a synthetic dataset"
                            )
                        input_dataset = (
                            csv_datasets[rows] if scenario == "ingest_csv" else dataset
                        )
                    dataset_bytes = input_dataset.stat().st_size
                    command = [
                        sys.executable,
                        "-m",
                        "benchmarks.worker",
                        "--scenario",
                        scenario,
                        "--dataset",
                        str(input_dataset.absolute()),
                        "--memory-gb",
                        str(budget_gb),
                        "--duckdb-memory-fraction",
                        str(memory_fraction),
                        "--threads",
                        str(threads),
                        "--profile-cache-dir",
                        str((datasets_dir / ".benchmark-profile-cache").absolute()),
                    ]
                    if family is not None:
                        command.extend(["--family", family])
                    if model_name is not None:
                        command.extend(["--model", model_name])
                    if repeats < 1:
                        raise ValueError("repeats must be at least 1")
                    configured_repeats = repeat_2m if rows == 2_000_000 else repeats
                    repeat_count = max(repeat_successes + 1, configured_repeats)
                    for repeat_index in range(repeat_count):
                        available_before_bytes = psutil.virtual_memory().available
                        swap_before_bytes = psutil.swap_memory().used
                        measured = measure_subprocess(command, cwd=project_root)
                        available_after_bytes = psutil.virtual_memory().available
                        swap_after_bytes = psutil.swap_memory().used
                        worker_result: dict[str, object] = {}
                        worker_output_valid = False
                        try:
                            parsed = json.loads(
                                measured.stdout_tail.strip().splitlines()[-1]
                            )
                            if isinstance(parsed, dict):
                                worker_result = parsed
                                worker_output_valid = True
                        except (IndexError, json.JSONDecodeError):
                            pass

                        exit_code = measured.exit_code
                        spill_detected = bool(
                            worker_result.get("spill_detected", False)
                        )
                        worker_status = worker_result.get("status")
                        if exit_code == 0 and not worker_output_valid:
                            status = "failed"
                        elif exit_code == 0 and worker_status not in {
                            None,
                            "succeeded",
                        }:
                            status = str(worker_status)
                        elif exit_code == 0 and spill_detected:
                            status = "spilled"
                        elif exit_code == 0:
                            status = "succeeded"
                        elif worker_status == "failed_typed":
                            status = "failed_typed"
                        else:
                            status = "failed"
                        processed = int(
                            _number(
                                worker_result.get(
                                    "rows_processed", worker_result.get("rows", 0)
                                ),
                                0.0,
                            )
                        )
                        analyzer_estimates = worker_result.get("estimates", [])
                        if not isinstance(analyzer_estimates, list):
                            analyzer_estimates = []
                        estimate_seconds = [
                            float(item["est_seconds"])
                            for item in analyzer_estimates
                            if isinstance(item, dict)
                            and isinstance(item.get("est_seconds"), (int, float))
                        ]
                        estimate_peaks = [
                            int(item["est_peak_bytes"])
                            for item in analyzer_estimates
                            if isinstance(item, dict)
                            and isinstance(item.get("est_peak_bytes"), int)
                        ]
                        estimated_sampling_fractions = [
                            float(item["sampling_fraction"])
                            for item in analyzer_estimates
                            if isinstance(item, dict)
                            and isinstance(item.get("sampling_fraction"), (int, float))
                        ]
                        analyzer_results = worker_result.get("analyzers", [])
                        if not isinstance(analyzer_results, list):
                            analyzer_results = []
                        analyzer_timings = {
                            str(item["analyzer"]): item.get("timings", {})
                            for item in analyzer_results
                            if isinstance(item, dict) and "analyzer" in item
                        }
                        operation_value: object = measured.wall_seconds
                        for key in (
                            "operation_seconds",
                            "split_seconds",
                            "hash_seconds",
                            "profile_seconds",
                        ):
                            value = worker_result.get(key)
                            if isinstance(value, (int, float)):
                                operation_value = value
                                break
                        operation_seconds = _number(
                            operation_value, measured.wall_seconds
                        )
                        rate_seconds = (
                            operation_seconds
                            if scenario
                            in {
                                "dataset_hash",
                                "profile",
                                "plan",
                                "load_features",
                                "fit_transform",
                                "plan_end_to_end",
                                *EDA_SCENARIOS,
                                *SPLIT_SCENARIOS,
                                "train_model",
                                "glassbox_run",
                                "successive_halving",
                            }
                            else measured.wall_seconds
                        )
                        records.append(
                            {
                                "rows": rows,
                                "scenario": scenario,
                                "model": model_name,
                                "family": family,
                                "memory_gb": budget_gb,
                                "duckdb_memory_fraction": memory_fraction,
                                "threads": threads,
                                "repeat_index": repeat_index,
                                "available_ram_before_bytes": available_before_bytes,
                                "available_ram_after_bytes": available_after_bytes,
                                "swap_used_before_bytes": swap_before_bytes,
                                "swap_used_after_bytes": swap_after_bytes,
                                "dataset": str(dataset),
                                "dataset_file_bytes": dataset_bytes,
                                "csv_size_bytes": worker_result.get(
                                    "csv_size_bytes",
                                    dataset_bytes
                                    if scenario in {"ingest_csv", "ingest_csv_real"}
                                    else None,
                                ),
                                "parquet_size_bytes": worker_result.get(
                                    "parquet_size_bytes",
                                    dataset.stat().st_size
                                    if scenario == "dataset_hash"
                                    and dataset is not None
                                    else None,
                                ),
                                "rows_processed": processed,
                                "rows_per_second": (
                                    processed / rate_seconds
                                    if rate_seconds > 0
                                    else 0.0
                                ),
                                "operation_seconds": operation_seconds,
                                "estimated_operation_seconds": sum(estimate_seconds)
                                if estimate_seconds
                                else None,
                                "estimated_peak_rss_mb": (
                                    max(estimate_peaks) / (1024 * 1024)
                                    if estimate_peaks
                                    else _number(
                                        worker_result.get("memory_estimate_bytes"),
                                        0.0,
                                    )
                                    / (1024 * 1024)
                                    if isinstance(
                                        worker_result.get("memory_estimate_bytes"),
                                        (int, float),
                                    )
                                    else None
                                ),
                                "analyzer_timings": analyzer_timings,
                                "sampling_fraction": (
                                    worker_result.get("sampling_fraction")
                                    if isinstance(
                                        worker_result.get("sampling_fraction"),
                                        (int, float),
                                    )
                                    else estimated_sampling_fractions[0]
                                    if estimated_sampling_fractions
                                    else None
                                ),
                                "cache_hit": bool(
                                    any(
                                        item.get("cache_hit")
                                        for item in analyzer_estimates
                                        if isinstance(item, dict)
                                    )
                                ),
                                "estimate_to_peak_rss_ratio": (
                                    _number(
                                        worker_result.get("memory_estimate_bytes"),
                                        0.0,
                                    )
                                    / (1024 * 1024 * measured.peak_rss_mb)
                                    if _number(
                                        worker_result.get("memory_estimate_bytes"), 0.0
                                    )
                                    and measured.peak_rss_mb > 0
                                    else None
                                ),
                                "estimate_calibration": (
                                    memory_estimate_status(
                                        int(
                                            _number(
                                                worker_result.get(
                                                    "memory_estimate_bytes"
                                                ),
                                                0.0,
                                            )
                                        ),
                                        measured.peak_rss_mb,
                                    )
                                    if scenario in {"fit_transform", "train_model"}
                                    and _number(
                                        worker_result.get("memory_estimate_bytes"), 0.0
                                    )
                                    else "not_applicable"
                                ),
                                "rss_budget_ratio": (
                                    measured.peak_rss_mb / (budget_gb * 1024)
                                    if budget_gb > 0
                                    else None
                                ),
                                "status": status,
                                "spill_detected": spill_detected,
                                "spill_bytes_peak": worker_result.get(
                                    "spill_bytes_peak", 0
                                ),
                                "peak_temp_dir_mb": worker_result.get(
                                    "peak_temp_dir_mb", 0.0
                                ),
                                "process_killed": (
                                    True
                                    if exit_code in {-9, 137} and not worker_result
                                    else False
                                    if worker_result
                                    else None
                                ),
                                "error_reason": worker_result.get("error_reason"),
                                "error": worker_result.get("error")
                                or (
                                    "Worker output did not contain valid JSON"
                                    if not worker_output_valid
                                    else None
                                ),
                                "metrics": measured.as_dict(),
                                "worker": worker_result,
                            }
                        )
                        if exit_code != 0 and not repeat_failures:
                            break

    timestamp = datetime.now(UTC)
    memory_calibration = validate_memory_estimates(records)
    payload: dict[str, object] = {
        "timestamp": timestamp.isoformat(),
        "environment": environment,
        "memory_budgets_gb": memory_gb,
        "duckdb_memory_fractions": memory_fractions,
        "threads": threads,
        "sizes": sizes,
        "scenarios": selected_scenarios,
        "families": selected_families,
        "results": records,
        "memory_calibration": memory_calibration,
        "memory_calibration_passed": bool(memory_calibration)
        and all(
            check["status"] == "within_calibration" for check in memory_calibration
        ),
    }
    latest_path = output_dir / "latest.json"
    if latest_path.is_file():
        try:
            previous = json.loads(latest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = {}
        if isinstance(previous, dict):
            old_results = previous.get("results", [])
            if isinstance(old_results, list):
                old_training = [
                    item
                    for item in old_results
                    if isinstance(item, dict) and item.get("scenario") == "train_model"
                ]
                if old_training:
                    payload["prior_training_results"] = old_training
                    payload["prior_training_environment"] = previous.get(
                        "environment", {}
                    )
            for field in (
                "prior_preprocessing_results",
                "prior_preprocessing_environment",
                "prior_training_results",
                "prior_training_environment",
                "profile_measurement",
                "prior_m0_results",
            ):
                if field in previous and field not in payload:
                    payload[field] = previous[field]
    prior_m0_path = output_dir / "prior-m0-audit.json"
    if prior_m0_path.is_file() and "prior_m0_results" not in payload:
        payload["prior_m0_results"] = json.loads(
            prior_m0_path.read_text(encoding="utf-8")
        )
    profile_archives: list[tuple[float, dict[str, object]]] = []
    for archive in output_dir.glob("run-*.json"):
        try:
            archived_payload = json.loads(archive.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        archived_scenarios = (
            archived_payload.get("scenarios", [])
            if isinstance(archived_payload, dict)
            else []
        )
        if isinstance(archived_scenarios, list) and "profile" in archived_scenarios:
            profile_archives.append((archive.stat().st_mtime, archived_payload))
    if profile_archives and "profile_measurement" not in payload:
        _, archived_profile = max(profile_archives, key=lambda item: item[0])
        archived_results = archived_profile.get("results", [])
        if not isinstance(archived_results, list):
            archived_results = []
        archived_environment = archived_profile.get("environment", {})
        if not isinstance(archived_environment, dict):
            archived_environment = {}
        payload["profile_measurement"] = {
            "results": [
                item
                for item in archived_results
                if isinstance(item, dict) and item.get("scenario") == "profile"
            ],
            "git_commit": archived_environment.get("git_commit", "unknown"),
            "working_tree_dirty": archived_environment.get("working_tree_dirty"),
        }
    filename = f"run-{timestamp.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    result_path = output_dir / filename
    serialized = json.dumps(payload, indent=2, default=str) + "\n"
    result_path.write_text(serialized, encoding="utf-8")
    latest_path.write_text(serialized, encoding="utf-8")
    csv_temp.cleanup()
    return result_path


def main() -> None:
    args = _parse_args()
    run_benchmarks(
        sizes=args.sizes,
        memory_gb=args.memory_gb,
        threads=args.threads,
        scenarios=args.scenarios,
        out=args.out,
        repeat_successes=args.repeat_successes,
        repeats=args.repeats,
        repeat_2m=args.repeat_2m,
        repeat_failures=args.repeat_failures,
        duckdb_memory_fractions=args.duckdb_memory_fraction,
        families=args.families,
    )


if __name__ == "__main__":
    main()
