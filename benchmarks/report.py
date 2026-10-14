"""Render benchmark result JSON as the published benchmark tables."""

# The renderer intentionally emits single-line Markdown table rows.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any


def _scenario_rows(records: list[dict[str, Any]], budget: float) -> list[str]:
    matching = [
        record
        for record in records
        if record.get("memory_gb") == budget
        and record.get("scenario")
        not in {
            "ingest_csv",
            "ingest_csv_real",
            "dataset_hash",
            "profile",
            "plan",
            "load_features",
            "fit_transform",
            "eda_numerical",
            "eda_categorical",
            "eda_all",
        }
    ]
    groups: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for record in matching:
        key = (int(record.get("rows", 0)), str(record.get("scenario", "")))
        groups.setdefault(key, []).append(record)

    lines: list[str] = []
    for (rows, scenario), repeated in sorted(groups.items()):
        metrics = [record.get("metrics", {}) for record in repeated]
        walls = [float(item.get("wall_seconds", 0)) for item in metrics]
        rss = [float(item.get("peak_rss_mb", 0)) for item in metrics]
        os_rss = []
        for item in metrics:
            memory = item.get("memory_accounting", {})
            observed = (
                item.get("sampled_peak_process_tree_working_set_mb")
                if item.get("sampled_peak_process_tree_working_set_mb") is not None
                else memory.get("sampled_peak_process_tree_working_set_mb")
            )
            if observed is not None:
                os_rss.append(float(observed))
        temp_peaks = [float(record.get("peak_temp_dir_mb", 0)) for record in repeated]
        statuses = {str(record.get("status", "unknown")) for record in repeated}
        status = next(
            (value for value in ("failed_typed", "failed") if value in statuses),
            "spilled" if "spilled" in statuses else "succeeded",
        )
        lines.append(
            "| {rows} | {scenario} | {wall:.3f} | {rss:.1f} | {os_rss} | {temp:.2f} | {ratio:.3f} | {cpu:.2f} | {rate:.1f} | {spilled} | {status} |".format(
                rows=rows,
                scenario=scenario,
                wall=statistics.median(walls),
                rss=max(rss, default=0),
                os_rss=f"{max(os_rss):.1f}" if os_rss else "n/a",
                temp=max(temp_peaks, default=0),
                ratio=max(rss, default=0) / (budget * 1024),
                cpu=statistics.median(
                    float(item.get("cpu_utilization", 0)) for item in metrics
                ),
                rate=statistics.median(
                    float(record.get("rows_per_second", 0)) for record in repeated
                ),
                spilled=any(bool(record.get("spill_detected")) for record in repeated),
                status=status,
            )
        )
    return lines


def _ingestion_rows(records: list[dict[str, Any]], scenario: str) -> list[str]:
    selected = [record for record in records if record.get("scenario") == scenario]
    groups: dict[tuple[int, float], list[dict[str, Any]]] = {}
    for record in selected:
        groups.setdefault(
            (int(record.get("rows", 0)), float(record.get("memory_gb", 0))), []
        ).append(record)
    lines: list[str] = []
    for (rows, budget), repeated in sorted(groups.items()):
        metrics = [record.get("metrics", {}) for record in repeated]
        worker = [record.get("worker", {}) for record in repeated]
        statuses = {str(record.get("status", "unknown")) for record in repeated}
        status = next(
            (
                value
                for value in (
                    "failed_typed",
                    "failed",
                    "spilled",
                    "skipped_missing_input",
                )
                if value in statuses
            ),
            "succeeded",
        )
        elapsed = (
            [float(item.get("hash_seconds", 0)) for item in worker]
            if scenario == "dataset_hash"
            else [float(item.get("wall_seconds", 0)) for item in metrics]
        )
        wall = statistics.median(elapsed)
        rss = max((float(item.get("peak_rss_mb", 0)) for item in metrics), default=0)
        temp = max(
            (float(record.get("peak_temp_dir_mb", 0)) for record in repeated),
            default=0,
        )
        rate = statistics.median(
            float(record.get("rows_per_second", 0)) for record in repeated
        )
        csv_bytes = next(
            (
                int(item["csv_size_bytes"])
                for item in worker
                if item.get("csv_size_bytes") is not None
            ),
            next(
                (
                    int(record["csv_size_bytes"])
                    for record in repeated
                    if record.get("csv_size_bytes") is not None
                ),
                None,
            ),
        )
        parquet_bytes = next(
            (
                int(item["parquet_size_bytes"])
                for item in worker
                if item.get("parquet_size_bytes") is not None
            ),
            next(
                (
                    int(record["parquet_size_bytes"])
                    for record in repeated
                    if record.get("parquet_size_bytes") is not None
                ),
                None,
            ),
        )
        csv_mb = f"{csv_bytes / (1024**2):.2f}" if csv_bytes is not None else "n/a"
        parquet_mb = (
            f"{parquet_bytes / (1024**2):.2f}" if parquet_bytes is not None else "n/a"
        )
        display_rows = (
            int(repeated[0].get("rows_processed", rows))
            if scenario == "ingest_csv_real"
            else rows
        )
        lines.append(
            f"| {display_rows} | {budget:g} | {wall:.3f} | {rss:.1f} | {temp:.2f} | {rate:.1f} | "
            f"{csv_mb} | {parquet_mb} | {status} |"
        )
    return lines


def render_report(results: dict[str, Any]) -> str:
    """Render one run payload without inventing missing measurements."""
    prior_m0 = results.get("prior_m0_results", {})
    prior_records = prior_m0.get("results", [])
    current_records = results.get("results", [])
    current_engine_records = [
        record
        for record in current_records
        if record.get("duckdb_memory_fraction") is None
        and record.get("scenario")
        not in {"ingest_csv", "ingest_csv_real", "dataset_hash"}
    ]
    records = [*prior_records, *current_engine_records]
    budgets = sorted(
        {
            float(value)
            for value in [
                *prior_m0.get("memory_budgets_gb", []),
                *results.get("memory_budgets_gb", []),
            ]
        },
        reverse=True,
    )
    scan_budgets = sorted(
        {
            float(record["memory_gb"])
            for record in [*prior_records, *current_engine_records]
            if record.get("memory_gb") is not None
        },
        reverse=True,
    )
    environment = results.get("environment", {})
    versions = environment.get("versions", {})
    cpu_cores = (
        f"{environment.get('physical_cores', 'unknown')} physical / "
        f"{environment.get('logical_cores', 'unknown')} logical"
    )
    ram_gb = float(environment.get("total_ram_bytes", 0)) / (1024**3)
    lines = [
        "# Benchmarks",
        "",
        f"Measured on commit `{environment.get('git_commit', 'unknown')}` at {results.get('timestamp', 'unknown')}.",
        "",
        "## Method",
        "",
        "Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.",
        "",
        "## Environment",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| CPU / cores | {environment.get('cpu_model', 'unknown')} / {cpu_cores} |",
        f"| RAM | {ram_gb:.2f} GiB |" if ram_gb else "| RAM | unknown |",
        "| Disk total / free | {total:.2f} / {free:.2f} GiB |".format(
            total=float(environment.get("disk_total_bytes", 0)) / (1024**3),
            free=float(environment.get("disk_free_bytes", 0)) / (1024**3),
        ),
        f"| OS | {environment.get('os', 'unknown')} |",
        f"| Python | {environment.get('python', 'unknown')} |",
        f"| DuckDB / PyArrow / LightGBM | {versions.get('duckdb', 'unknown')} / {versions.get('pyarrow', 'unknown')} / {versions.get('lightgbm', 'unknown')} |",
        f"| NumPy / scikit-learn / Glassbox | {versions.get('numpy', 'unknown')} / {versions.get('scikit_learn', 'unknown')} / {versions.get('glassbox', 'unknown')} |",
        f"| Memory budgets | {', '.join(str(value) for value in budgets)} GB |",
        f"| Git commit | `{environment.get('git_commit', 'unknown')}` |",
        "| Working tree at measurement | working tree: {state} |".format(
            state=(
                "clean"
                if environment.get("working_tree_dirty") is False
                else "dirty"
                if environment.get("working_tree_dirty") is True
                else "unknown"
            )
        ),
        "",
        "## Engine scan scenarios",
        "",
    ]
    if prior_m0:
        prior_environment = prior_m0.get("environment", {})
        lines.extend(
            [
                f"Engine scan results carried forward from commit `{prior_environment.get('git_commit', 'unknown')}` measured at {prior_m0.get('timestamp', 'unknown')}; hashing diagnostics and memory calibration below are from the current clean run.",
                "",
            ]
        )
    for budget in scan_budgets:
        lines.extend(
            [
                f"### Memory budget: {budget} GB",
                "",
                "| Rows | Scenario | Wall s (median) | Peak RSS MB | Sampled concurrent process-tree working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |",
                "|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
                *_scenario_rows(records, budget),
                "",
            ]
        )

    profile_measurement = results.get("profile_measurement", {})
    profile_records = profile_measurement.get("results", [])
    if profile_records:
        dirty = profile_measurement.get("working_tree_dirty")
        tree_state = (
            "clean" if dirty is False else "dirty" if dirty is True else "unknown"
        )
        lines.extend(
            [
                "## Profiling",
                "",
                f"Measured on commit `{profile_measurement.get('git_commit', 'unknown')}` with working tree `{tree_state}`.",
                "",
                "| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Queries | Rows/s | Status |",
                "|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        groups: dict[tuple[int, float], list[dict[str, Any]]] = {}
        for item in profile_records:
            groups.setdefault(
                (int(item.get("rows", 0)), float(item.get("memory_gb", 0))), []
            ).append(item)
        for (rows, budget), trials in sorted(groups.items()):
            workers = [item.get("worker", {}) for item in trials]
            metrics = [item.get("metrics", {}) for item in trials]
            statuses = sorted({str(item.get("status", "unknown")) for item in trials})
            query_values = [int(worker.get("queries", 0)) for worker in workers]
            lines.append(
                f"| {rows} | {budget:g} | "
                f"{statistics.median(float(worker.get('profile_seconds', 0)) for worker in workers):.3f} | "
                f"{max(float(metric.get('peak_rss_mb', 0)) for metric in metrics):.1f} | "
                f"{max(float(item.get('peak_temp_dir_mb', 0)) for item in trials):.2f} | "
                f"{statistics.median(query_values):g} | "
                f"{statistics.median(float(item.get('rows_per_second', 0)) for item in trials):.1f} | {'/'.join(statuses)} |"
            )
        cache_measurements = [
            float(item.get("worker", {}).get("cache_hit_seconds", 0))
            for item in profile_records
            if int(item.get("rows", 0)) == 2_000_000
        ]
        if cache_measurements:
            lines.extend(
                [
                    "",
                    f"2M cache-hit profile/classify median: {statistics.median(cache_measurements):.3f} s.",
                ]
            )
        comparisons = [
            item.get("worker", {})
            for item in profile_records
            if int(item.get("rows", 0)) == 2_000_000
        ]
        if comparisons:
            worker = comparisons[0]
            lines.append(
                f"2M ground-truth classification: {worker.get('ground_truth_comparisons', 0)} comparisons; "
                f"{len(worker.get('ground_truth_disagreements', []))} disagreements."
            )
            duplicate = worker.get("duplicate_summary", {})
            lines.append(
                "2M duplicate summary: "
                f"{duplicate.get('full_row_duplicates', 'unknown')} full-row duplicates; "
                f"{duplicate.get('duplicates_excluding_identifiers', 'unknown')} excluding identifiers "
                f"({float(duplicate.get('duplicate_fraction_excluding_identifiers', 0)):.6f})."
            )
        stage_groups = profile_measurement.get("stage_groups", [])
        if stage_groups:
            lines.extend(
                [
                    "",
                    "### Profiler stage timings",
                    "",
                    "Before values are the instrumented pre-optimization runs (dirty tree); after values are clean-tree post-commit runs. RSS is the maximum sampled RSS for that stage.",
                    "",
                    "| Phase | Rows | Stage | Wall s | Peak RSS MB |",
                    "|---|---:|---|---:|---:|",
                ]
            )
            for row in stage_groups:
                lines.append(
                    f"| {row['phase']} | {row['rows']} | {row['stage']} | {row['wall_seconds']:.3f} | {row['peak_rss_mb']:.1f} |"
                )
    elif not any(line.startswith("## Profiling") for line in lines):
        lines.extend(["## Profiling", "", "Not measured yet.", ""])

    prior_preprocessing = results.get("prior_preprocessing_results", [])
    preprocessing_records = [
        item
        for item in current_records
        if item.get("scenario")
        in {"plan", "load_features", "fit_transform", "plan_end_to_end"}
    ]
    if isinstance(prior_preprocessing, list):
        preprocessing_records.extend(
            item
            for item in prior_preprocessing
            if isinstance(item, dict)
            and item.get("scenario")
            in {"plan", "load_features", "fit_transform", "plan_end_to_end"}
        )
    if preprocessing_records:
        preprocessing_environment = results.get(
            "prior_preprocessing_environment", environment
        )
        lines.extend(
            [
                "## Preprocessing",
                "",
                f"Historical preprocessing runs measured on commit `{preprocessing_environment.get('git_commit', 'unknown')}`; working tree dirty flag `{preprocessing_environment.get('working_tree_dirty', 'unknown')}`. Training measurements below use the current benchmark commit.",
                "",
                "| Rows | GB | Family | Scenario | Wall s | Peak RSS MB | RSS / budget | Estimate MB | Estimate / actual | Mode | Status |",
                "|---:|---:|---|---|---:|---:|---:|---:|---:|---|---|",
            ]
        )
        groups: dict[tuple[int, str, str, float], list[dict[str, Any]]] = {}
        for item in preprocessing_records:
            key = (
                int(item.get("rows", 0)),
                str(item.get("family", "unknown")),
                str(item.get("scenario", "unknown")),
                float(item.get("memory_gb", 0)),
            )
            groups.setdefault(key, []).append(item)
        for (rows, family, scenario, budget), trials in sorted(groups.items()):
            workers = [item.get("worker", {}) for item in trials]
            walls = [float(item.get("operation_seconds", 0)) for item in trials]
            rss = max(
                float(item.get("metrics", {}).get("peak_rss_mb", 0)) for item in trials
            )
            statuses = "/".join(
                sorted({str(item.get("status", "unknown")) for item in trials})
            )
            worker = workers[0]
            estimate_mb = float(worker.get("memory_estimate_bytes", 0)) / 1024**2
            actual_peak = max(
                float(item.get("metrics", {}).get("peak_rss_mb", 0)) for item in trials
            )
            ratio = estimate_mb / actual_peak if actual_peak else 0.0
            mode = str(worker.get("training_mode", "n/a"))
            lines.append(
                f"| {rows} | {budget:g} | {family} | {scenario} | {statistics.median(walls):.3f} | {rss:.1f} | {rss / (budget * 1024):.3f} | {estimate_mb:.2f} | {ratio:.3f} | {mode} | {statuses} |"
            )
        flagged = [
            item
            for item in preprocessing_records
            if float(item.get("metrics", {}).get("peak_rss_mb", 0))
            > 0.85 * float(item.get("memory_gb", 0)) * 1024
            or item.get("estimate_calibration") in {"underestimate", "overestimate"}
        ]
        if flagged:
            lines.extend(
                [
                    "",
                    "Calibration and watchdog flags:",
                    "",
                ]
            )
            for item in flagged:
                lines.append(
                    f"- {item.get('rows')} rows, {item.get('memory_gb')} GB, "
                    f"{item.get('family')} {item.get('scenario')}: "
                    f"RSS/budget={float(item.get('rss_budget_ratio', 0)):.3f}; "
                    f"estimate calibration={item.get('estimate_calibration', 'n/a')}."
                )
        fit_rows = [
            item
            for item in preprocessing_records
            if int(item.get("rows", 0)) == 2_000_000
            and item.get("scenario") == "fit_transform"
            and float(item.get("memory_gb", 0)) == 2.0
        ]
        if fit_rows:
            lines.extend(["", "2M fit memory check (2 GB budget):"])
            for family in sorted({str(item.get("family")) for item in fit_rows}):
                trials = [item for item in fit_rows if item.get("family") == family]
                estimate_mb = (
                    float(trials[0].get("worker", {}).get("memory_estimate_bytes", 0))
                    / 1024**2
                )
                peak_rss = max(
                    float(item.get("metrics", {}).get("peak_rss_mb", 0))
                    for item in trials
                )
                limit_mb = 0.7 * 2.0 * 1024
                watchdog_mb = 0.85 * 2.0 * 1024
                fits = estimate_mb <= limit_mb
                lines.append(
                    f"- {family}: estimate {estimate_mb:.2f} MiB vs max sampled process RSS {peak_rss:.1f} MiB; `check_fits` {'accepted' if fits else 'refused'} the {limit_mb:.1f} MiB estimate threshold. 85% process watchdog threshold: {watchdog_mb:.1f} MiB."
                )
        lines.append("")
        stage_trials = [
            item
            for item in preprocessing_records
            if int(item.get("rows", 0)) == 2_000_000
            and item.get("family") == "linear"
            and item.get("scenario") == "fit_transform"
        ]
        if stage_trials:
            stages = stage_trials[0].get("worker", {}).get("stages", {})
            lines.extend(
                [
                    "2M linear fit stage timeline (first recorded trial):",
                    "",
                    "| Stage | Wall s | Peak RSS MB |",
                    "|---|---:|---:|",
                ]
            )
            for stage, detail in stages.items():
                lines.append(
                    f"| {stage} | {float(detail.get('wall_seconds', 0)):.3f} | {float(detail.get('peak_rss_mb', 0)):.1f} |"
                )
            lines.append("")
    else:
        lines.extend(["## Preprocessing", "", "Not measured yet.", ""])

    training_records = [
        item for item in current_records if item.get("scenario") == "train_model"
    ]
    prior_training = results.get("prior_training_results", [])
    if isinstance(prior_training, list):
        training_records.extend(
            item for item in prior_training if isinstance(item, dict)
        )
    if training_records:
        training_environment = results.get("prior_training_environment", environment)
        dirty = training_environment.get("working_tree_dirty", "unknown")
        state = "clean" if dirty is False else "dirty" if dirty is True else "unknown"
        lines.extend(
            [
                "## Training",
                "",
                f"Measured on commit `{training_environment.get('git_commit', 'unknown')}`; working tree `{state}`.",
                "",
                "Preparation (ingest/profile/classify/plan/split) is outside the operation wall timer. Process-tree peak RSS covers the whole worker process, including setup.",
                "",
                "| Rows | GB | Model | Wall s (median) | Peak RSS MB | RSS / budget | Mode / train rows | Validation primary metric | Estimate MB / actual MB (ratio) | Status |",
                "|---:|---:|---|---:|---:|---:|---|---:|---:|---|",
            ]
        )
        groups: dict[tuple[int, float, str], list[dict[str, Any]]] = {}
        for item in training_records:
            key = (
                int(item.get("rows", 0)),
                float(item.get("memory_gb", 0)),
                str(item.get("model", "unknown")),
            )
            groups.setdefault(key, []).append(item)
        for (rows, budget, model), trials in sorted(groups.items()):
            worker_results = [item.get("worker", {}) for item in trials]
            peak = max(
                float(item.get("metrics", {}).get("peak_rss_mb", 0)) for item in trials
            )
            wall = statistics.median(
                float(item.get("operation_seconds", 0)) for item in trials
            )
            worker = worker_results[0]
            train_rows = worker.get("train_rows_used", 0)
            mode = worker.get("training_mode", "n/a")
            metric_name = str(worker.get("primary_metric", ""))
            metric_values = [
                item.get("validation_metrics", {}).get(metric_name)
                for item in worker_results
            ]
            numeric_metrics = [
                float(value) for value in metric_values if value is not None
            ]
            metric_value = (
                f"{statistics.median(numeric_metrics):.5f}"
                if numeric_metrics
                else "undefined"
            )
            estimate = float(worker.get("memory_estimate_bytes", 0)) / 1024**2
            estimate_ratio = estimate / peak if peak else 0.0
            statuses = "/".join(
                sorted({str(item.get("status", "unknown")) for item in trials})
            )
            lines.append(
                f"| {rows} | {budget:g} | {model} | {wall:.3f} | {peak:.1f} | "
                f"{peak / (budget * 1024):.3f} | {mode} / {train_rows} | "
                f"{metric_value} ({metric_name}) | {estimate:.1f} / {peak:.1f} ({estimate_ratio:.3f}) | {statuses} |"
            )
        flagged: list[str] = []
        for item in training_records:
            peak = float(item.get("metrics", {}).get("peak_rss_mb", 0))
            budget = float(item.get("memory_gb", 0))
            operation = float(item.get("operation_seconds", 0))
            ratio = float(item.get("estimate_to_peak_rss_ratio") or 0)
            reasons: list[str] = []
            if budget and peak > 0.85 * budget * 1024:
                reasons.append(
                    f"RSS/budget={peak / (budget * 1024):.3f} exceeds watchdog"
                )
            if operation > 60:
                reasons.append(f"operation wall={operation:.3f}s exceeds 60s")
            if ratio < 1:
                reasons.append(f"estimate under by ratio {ratio:.3f}")
            if reasons:
                flagged.append(
                    f"- {item.get('rows')} rows, {budget:g} GB, {item.get('model')}: "
                    + "; ".join(reasons)
                )
        if flagged:
            lines.extend(["", "Training flags:", "", *sorted(set(flagged))])

        stage_rows = [
            item
            for item in training_records
            if int(item.get("rows", 0)) == 2_000_000
            and float(item.get("memory_gb", 0)) == 3.0
        ]
        if stage_rows:
            lines.extend(
                [
                    "",
                    "2M training stage breakdown at 3 GB (median wall; maximum in-process stage RSS):",
                    "",
                    "| Model | Stage | Wall s | Peak RSS MB |",
                    "|---|---|---:|---:|",
                ]
            )
            stage_names = [
                "load_train",
                "fit_preprocessor",
                "transform_train",
                "load_valid",
                "transform_valid",
                "fit_model",
                "predict_valid",
            ]
            for model in sorted({str(item.get("model")) for item in stage_rows}):
                repeated = [item for item in stage_rows if item.get("model") == model]
                for stage in stage_names:
                    details = [
                        item.get("worker", {}).get("stage_timings", {}).get(stage, {})
                        for item in repeated
                    ]
                    times = [float(value.get("wall_seconds", 0)) for value in details]
                    rss_values = [
                        float(value.get("peak_rss_mb", 0)) for value in details
                    ]
                    if any(times):
                        lines.append(
                            f"| {model} | {stage} | {statistics.median(times):.3f} | {max(rss_values):.1f} |"
                        )
        lines.append("")

    distinct_records = [
        item
        for item in records
        if item.get("rows") == 2_000_000
        and item.get("scenario") == "exact_distinct_all"
    ]
    if distinct_records:
        distinct_rows: dict[str, list[dict[str, float | int]]] = {}
        for record in distinct_records:
            worker = record.get("worker", {})
            for batch in worker.get("batches", []):
                for name, values in batch.items():
                    distinct_rows.setdefault(name, []).append(values)
        errors = [
            (name, float(values[0]["relative_error"]))
            for name, values in distinct_rows.items()
            if values
        ]
        outliers = [(name, error) for name, error in errors if error > 0.02]
        all_errors = [error for _, error in errors]
        lines.extend(
            [
                "## Distinct-count accuracy",
                "",
                "| Column | Approx count | Exact count | Relative error |",
                "|---|---:|---:|---:|",
            ]
        )
        for name, error in sorted(outliers):
            values = distinct_rows[name][0]
            lines.append(
                f"| {name} | {values['approx']} | {values['exact']} | {error:.6f} |"
            )
        if not outliers:
            lines.append("| none | — | — | — |")
        metadata_columns = (
            distinct_records[0]
            .get("worker", {})
            .get("metadata_distinct_count_columns", [])
        )
        lines.append(
            f"Sidecar true distinct-count fields present for {len(metadata_columns)} columns."
        )
        lines.extend(
            [
                "",
                "| All-column error summary | Value |",
                "|---|---:|",
                f"| Minimum relative error | {min(all_errors):.6f} |",
                f"| Median relative error | {statistics.median(all_errors):.6f} |",
                f"| Maximum relative error | {max(all_errors):.6f} |",
                "",
                "| Memory GB | Exact all-column wall s (median) | Peak RSS MB |",
                "|---:|---:|---:|",
            ]
        )
        for budget in (3, 1):
            budget_records = [
                item for item in distinct_records if item.get("memory_gb") == budget
            ]
            if budget_records:
                lines.append(
                    "| {budget} | {wall:.3f} | {rss:.1f} |".format(
                        budget=budget,
                        wall=statistics.median(
                            float(item.get("metrics", {}).get("wall_seconds", 0))
                            for item in budget_records
                        ),
                        rss=max(
                            float(item.get("metrics", {}).get("peak_rss_mb", 0))
                            for item in budget_records
                        ),
                    )
                )

    criterion_group = [
        record
        for record in records
        if record.get("rows") == 2_000_000
        and record.get("memory_gb") == 3
        and record.get("scenario") == "row_count_schema"
    ]
    lines.extend(
        [
            "## M0 exit criterion",
            "",
            "| Rows | Memory GB | Scenario | Wall s median | Peak RSS MB | Peak temp dir MB | Status |",
            "|---:|---:|---|---:|---:|---:|---|",
        ]
    )
    if criterion_group:
        criterion_metrics = [item.get("metrics", {}) for item in criterion_group]
        statuses = {str(item.get("status", "unknown")) for item in criterion_group}
        status = (
            "failed"
            if any(s.startswith("failed") for s in statuses)
            else next(iter(statuses))
        )
        lines.append(
            "| 2,000,000 | 3 | row_count_schema | {wall:.3f} | {rss:.1f} | {temp:.2f} | {status} |".format(
                wall=statistics.median(
                    float(item.get("wall_seconds", 0)) for item in criterion_metrics
                ),
                rss=max(
                    float(item.get("peak_rss_mb", 0)) for item in criterion_metrics
                ),
                temp=max(
                    float(item.get("peak_temp_dir_mb", 0)) for item in criterion_group
                ),
                status=status,
            )
        )
    else:
        lines.append(
            "| 2,000,000 | 3 | row_count_schema | not measured | not measured | n/a | missing |"
        )

    validation = results.get("validation", prior_m0.get("validation", []))
    if validation:
        lines.extend(
            [
                "",
                "## Dataset result validation",
                "",
                "| Check | Result | Observed |",
                "|---|---|---|",
            ]
        )
        lines.extend(
            f"| {item.get('name')} | {'PASS' if item.get('passed') else 'FAIL'} | {item.get('observed')} |"
            for item in validation
        )

    stress_records = [
        record
        for record in records
        if float(record.get("memory_gb", 10)) < 1
        and record.get("scenario")
        not in {"ingest_csv", "ingest_csv_real", "dataset_hash"}
    ]
    if stress_records:
        lines.extend(
            [
                "",
                "## Low-memory stress outcomes",
                "",
                "| Scenario | Memory GB | Repeat | Status | Process killed | Error |",
                "|---|---:|---:|---|---|---|",
            ]
        )
        lines.extend(
            "| {scenario} | {memory} | {repeat} | {status} | {killed} | {error} |".format(
                scenario=record.get("scenario", ""),
                memory=record.get("memory_gb", ""),
                repeat=record.get("repeat_index", 0),
                status=record.get("status", "unknown"),
                killed=record.get("process_killed", "unknown"),
                error=record.get("error") or "—",
            )
            for record in stress_records
        )

    spill_probe = results.get("spill_probe", prior_m0.get("spill_probe", {}))
    if spill_probe:
        small_probe = spill_probe.get("small_group_by", {})
        large_probe = spill_probe.get("large_group_by", {})
        lines.extend(
            [
                "",
                "## Spill detector probe",
                "",
                "| Probe | Rows | Memory GB | Result | Peak temp dir MB | Detail |",
                "|---|---:|---:|---|---:|---|",
                "| Unique-key group-by | {rows} | {memory} | {result} | {peak:.2f} | returned {returned} rows |".format(
                    rows=small_probe.get("rows", ""),
                    memory=small_probe.get("memory_gb", ""),
                    result=small_probe.get("result", "unknown"),
                    peak=float(small_probe.get("peak_temp_dir_mb", 0)),
                    returned=small_probe.get("rows_returned", ""),
                ),
                "| Unique-key group-by | {rows} | {memory} | {result} | n/a | {error} |".format(
                    rows=large_probe.get("rows", ""),
                    memory=large_probe.get("memory_gb", ""),
                    result=large_probe.get("result", "unknown"),
                    error=large_probe.get("error", "unknown"),
                ),
            ]
        )

    calibration = [
        record
        for record in current_records
        if record.get("scenario")
        in {
            "ingest_csv",
            "exact_distinct_all",
            "exact_duplicates",
            "null_minmax_mean",
        }
        and record.get("duckdb_memory_fraction") is not None
    ]
    if len({record.get("duckdb_memory_fraction") for record in calibration}) > 1:
        lines.extend(
            [
                "",
                "## DuckDB memory calibration",
                "",
                "Each cell summarizes three subprocess runs: median wall time, maximum sampled process-tree RSS, maximum RSS-to-budget ratio, and whether any run spilled.",
                "",
                "| Budget GB | Fraction | Scenario | Status | Wall s | Peak RSS MB | RSS / budget | Spilled |",
                "|---:|---:|---|---|---:|---:|---:|---|",
            ]
        )
        groups: dict[tuple[float, float, str], list[dict[str, object]]] = {}
        for record in calibration:
            key = (
                float(record["memory_gb"]),
                float(record["duckdb_memory_fraction"]),
                str(record["scenario"]),
            )
            groups.setdefault(key, []).append(record)
        for (budget, fraction, scenario), trials in sorted(groups.items()):
            walls = sorted(float(item["operation_seconds"]) for item in trials)
            rss_values = [float(item["metrics"]["peak_rss_mb"]) for item in trials]
            ratios = [float(item["rss_budget_ratio"]) for item in trials]
            statuses = sorted({str(item["status"]) for item in trials})
            lines.append(
                f"| {budget:g} | {fraction:g} | {scenario} | {'/'.join(statuses)} | "
                f"{walls[len(walls) // 2]:.3f} | {max(rss_values):.1f} | "
                f"{max(ratios):.4f} | {any(bool(item.get('spill_detected')) for item in trials)} |"
            )

    hash_memory = results.get("hash_memory_measurements", [])
    if isinstance(hash_memory, list) and hash_memory:
        lines.extend(
            [
                "",
                "## Dataset hash memory calibration",
                "",
                "| Rows | Peak RSS MB | RSS start MB | RSS end MB | Arrow allocated at end MB | Arrow pool max MB | Wall s |",
                "|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for item in hash_memory:
            if not isinstance(item, dict):
                continue
            worker = item.get("worker", {})
            metrics = item.get("metrics", {})
            if not isinstance(worker, dict) or not isinstance(metrics, dict):
                continue
            lines.append(
                "| {rows} | {peak:.1f} | {start:.1f} | {end:.1f} | {allocated:.2f} | {pool:.1f} | {wall:.3f} |".format(
                    rows=item.get("rows", ""),
                    peak=float(metrics.get("peak_rss_mb", 0.0)),
                    start=float(worker.get("rss_start_mb", 0.0)),
                    end=float(worker.get("rss_end_mb", 0.0)),
                    allocated=float(worker.get("arrow_allocated_bytes_end", 0))
                    / 1_048_576,
                    pool=float(worker.get("arrow_pool_max_bytes", 0)) / 1_048_576,
                    wall=float(worker.get("hash_seconds", 0.0)),
                )
            )

    lines.extend(["", "## Ingestion", ""])
    lines.extend(
        [
            "| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | CSV size MB | Parquet size MB | Status |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    prior_ingestion = results.get("prior_ingestion_results", {})
    prior_ingestion_records = (
        prior_ingestion.get("results", []) if isinstance(prior_ingestion, dict) else []
    )
    if prior_ingestion_records:
        prior_environment = prior_ingestion.get("environment", {})
        prior_commit = (
            prior_environment.get("git_commit", "unknown")
            if isinstance(prior_environment, dict)
            else "unknown"
        )
        lines.extend(
            [
                f"CSV ingestion measurements for 100K-2M rows are carried forward from code commit `{prior_commit}`; the calibration rows below were measured on the clean commit shown above.",
                "",
            ]
        )
        ingestion_records = prior_ingestion_records
    else:
        ingestion_records = [
            record
            for record in current_records
            if record.get("scenario") in {"ingest_csv", "ingest_csv_real"}
            and record.get("duckdb_memory_fraction") is None
        ]
    ingest_rows = _ingestion_rows(ingestion_records, "ingest_csv")
    lines.extend(
        ingest_rows or ["| not measured | — | — | — | — | — | — | — | missing |"]
    )
    real_ingest_rows = _ingestion_rows(ingestion_records, "ingest_csv_real")
    if real_ingest_rows:
        lines.extend(
            [
                "",
                "### Lending Club real-file regression scenario",
                "",
                *real_ingest_rows,
            ]
        )
    lines.extend(
        [
            "",
            "## Dataset hash step",
            "",
            "| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | Parquet size MB | Status |",
            "|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    hash_rows = _ingestion_rows(current_records, "dataset_hash")
    # The shared helper includes CSV size; drop that column for the hash-only view.
    if hash_rows:
        for row in hash_rows:
            fields = row.split("|")
            lines.append("|".join([*fields[:7], *fields[8:]]))
    else:
        lines.append("| not measured | — | — | — | — | — | — | missing |")
    lines.extend(
        [
            "",
            "### Content identity comparison",
            "",
            "A 5,000-row generated Parquet dataset and its CSV export produced different schema and dataset hashes because CSV type inference widened generator float32 columns to float64. Re-ingesting the same CSV produced identical hashes. The source hashes differ because the Parquet and CSV input bytes differ.",
            "",
        ]
    )
    if not any(
        str(item.get("scenario", "")).startswith("eda_") for item in current_records
    ):
        lines.extend(
            [
                "",
                "## EDA",
                "",
                "Not measured yet (milestone M1+).",
                "",
                "| Rows | EDA s | Peak RSS MB | Rows/s |",
                "|---:|---:|---:|---:|",
            ]
        )
        lines.extend([f"| {size} | | | |" for size in ("100K", "500K", "1M", "2M")])
    if not training_records:
        lines.extend(
            [
                "",
                "## Training",
                "",
                "Not measured yet (milestone M1+).",
                "",
                "| Rows | Mode | Model | Train s | Peak RSS MB | Primary metric |",
                "|---:|---|---|---:|---:|---|",
            ]
        )
        lines.extend([f"| {size} | | | | | |" for size in ("1M", "2M")])
    lines.extend(
        [
            "",
            "## Out-of-core vs in-memory (M4)",
            "",
            "Not measured yet (milestone M1+).",
            "",
            "| Rows | Mode | Peak RSS MB | Train s | Metric | Delta vs in-memory |",
            "|---:|---|---:|---:|---:|---:|",
            "| 2M | | | | | |",
        ]
    )
    end_to_end = [
        item for item in current_records if item.get("scenario") == "glassbox_run"
    ]
    lines.extend(["", "## End-to-end", ""])
    if end_to_end:
        lines.extend(
            [
                f"Measured on commit `{environment.get('git_commit', 'unknown')}`; working tree dirty flag `{environment.get('working_tree_dirty', 'unknown')}`.",
                "",
                "Each row is one subprocess trial; total wall time includes worker startup and orchestration. The 2M cases have three trials per budget.",
                "",
                "| Rows | GB | Trial | Total wall s | Operation s | Whole-run peak MB | RSS / budget | >85%? | Logistic peak MB | Logistic RSS / budget | Watchdog overshoot MB | Mode / rows used | Winner | Validation primary | Test primary | Artifact MB | Status |",
                "|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---|---|---:|---:|---:|---|",
            ]
        )
        for item in sorted(
            end_to_end,
            key=lambda value: (
                int(value.get("rows", 0)),
                float(value.get("memory_gb", 0)),
                int(value.get("repeat_index", 0)),
            ),
        ):
            rows = int(item.get("rows", 0))
            budget = float(item.get("memory_gb", 0))
            worker = item.get("worker", {})
            metrics = item.get("metrics", {})
            peak = float(metrics.get("peak_rss_mb", 0))
            logistic_run = next(
                (
                    run
                    for run in worker.get("runs", [])
                    if isinstance(run, dict) and run.get("model") == "logistic"
                ),
                {},
            )
            logistic_peak = float(logistic_run.get("peak_rss_mb", 0))
            overshoot = float(logistic_run.get("watchdog_overshoot_mb", 0))
            metric = str(worker.get("primary_metric", "average_precision"))
            validation = worker.get("validation_metrics", {}).get(metric, "n/a")
            test = worker.get("test_metrics", {}).get(metric, "n/a")
            lines.append(
                f"| {rows} | {budget:g} | {int(item.get('repeat_index', 0)) + 1} | {float(metrics.get('wall_seconds', 0)):.3f} | {float(item.get('operation_seconds', 0)):.3f} | {peak:.1f} | {peak / (budget * 1024):.3f} | {'yes' if peak / (budget * 1024) > 0.85 else 'no'} | {logistic_peak:.1f} | {logistic_peak / (budget * 1024):.3f} | {overshoot:.1f} | {worker.get('training_mode', 'n/a')} / {worker.get('rows_used', 'n/a')} | {worker.get('winner', 'n/a')} | {validation} | {test} | {float(worker.get('artifact_size_bytes', 0)) / 1024**2:.2f} | {item.get('status', 'unknown')} |"
            )
        calibration_rows: list[str] = []
        for item in sorted(
            end_to_end,
            key=lambda value: (
                int(value.get("rows", 0)),
                float(value.get("memory_gb", 0)),
                int(value.get("repeat_index", 0)),
            ),
        ):
            worker = item.get("worker", {})
            for run in worker.get("runs", []):
                if not isinstance(run, dict):
                    continue
                candidate_estimate = run.get("estimated_peak_bytes")
                candidate_peak_mb = run.get("peak_rss_mb")
                if candidate_estimate is None or candidate_peak_mb is None:
                    continue
                estimate_mb = float(candidate_estimate) / 1024**2
                actual_mb = float(candidate_peak_mb)
                ratio = estimate_mb / actual_mb if actual_mb > 0 else 0.0
                candidate_run_info = run.get("run_info", {})
                candidate_hash_check = (
                    candidate_run_info.get("hash_check")
                    if isinstance(candidate_run_info, dict)
                    else None
                )
                shared_hash_phase = (
                    run.get("model") == "dummy"
                    and candidate_hash_check == "skipped_by_runner"
                )
                if shared_hash_phase:
                    calibration_status = "phase mismatch: runner-shared hash"
                elif ratio < 1.0:
                    calibration_status = "underestimate"
                elif ratio > 1.6:
                    calibration_status = "over 1.6x"
                else:
                    calibration_status = "within 1.0-1.6x"
                calibration_rows.append(
                    f"| {int(item.get('rows', 0))} | {float(item.get('memory_gb', 0)):g} | "
                    f"{run.get('model', 'unknown')} | {estimate_mb:.1f} | {actual_mb:.1f} | "
                    f"{ratio:.3f} | {candidate_hash_check or 'n/a'} | {calibration_status} |"
                )
        lines.extend(
            [
                "",
                "Per-trainer peak-RSS estimate calibration (candidate subprocess tree; "
                "the hash-check column identifies whether the candidate re-ran or "
                "reused the experiment-level source verification):",
                "",
                "| Rows | GB | Trainer | Estimated peak MB | Measured peak MB | Estimate / actual | Hash check | Status |",
                "|---:|---:|---|---:|---:|---:|---|---|",
                *(
                    calibration_rows
                    or ["| not measured | — | — | — | — | — | — | missing |"]
                ),
            ]
        )
        calibration_check = results.get("memory_calibration", [])
        if isinstance(calibration_check, list) and calibration_check:
            invalid = [
                row
                for row in calibration_check
                if isinstance(row, dict) and row.get("status") != "within_calibration"
            ]
            phase_mismatch = [
                row
                for row in invalid
                if row.get("status") == "phase_mismatch_shared_hash"
            ]
            outside = len(invalid) - len(phase_mismatch)
            lines.extend(
                [
                    "",
                    "Memory estimate validation: "
                    + ("FAIL" if invalid else "PASS")
                    + f" ({outside} comparable estimate(s) outside the 1.0-1.6x range; "
                    + f"{len(phase_mismatch)} phase-mismatched comparison(s)).",
                ]
            )
        lines.extend(
            [
                "",
                "2M Logistic per-transformer wall time and process-tree RSS (rows are per successful trial):",
                "",
                "| GB | Trial | Transformer group | Fit s | Transform s | Sampled peak RSS MB |",
                "|---:|---:|---|---:|---:|---:|",
            ]
        )
        for item in sorted(
            (row for row in end_to_end if int(row.get("rows", 0)) == 2_000_000),
            key=lambda value: (
                float(value.get("memory_gb", 0)),
                int(value.get("repeat_index", 0)),
            ),
        ):
            worker = item.get("worker", {})
            for run in worker.get("runs", []):
                if not isinstance(run, dict) or run.get("model") != "logistic":
                    continue
                info = run.get("run_info", {})
                fit_groups = info.get("transformer_fit_seconds", {})
                transform_groups = info.get("transformer_transform_seconds", {})
                stage_peaks = run.get("peak_rss_by_stage_mb", {})
                group_names = sorted(set(fit_groups) | set(transform_groups))
                for group in group_names:
                    peak_value = max(
                        (
                            float(value)
                            for stage, value in stage_peaks.items()
                            if stage
                            in {
                                f"transformer_fit:{group}",
                                f"transformer_transform:{group}",
                            }
                        ),
                        default=0.0,
                    )
                    lines.append(
                        f"| {float(item.get('memory_gb', 0)):g} | {int(item.get('repeat_index', 0)) + 1} | {group} | {float(fit_groups.get(group, 0)):.3f} | {float(transform_groups.get(group, 0)):.3f} | {peak_value:.1f} |"
                    )
        if any(item.get("rows") == 2_000_000 for item in end_to_end):
            lines.extend(
                [
                    "",
                    "Per-run stage wall times:",
                    "",
                    "| Rows | GB | Trial | Register | Profile + problem | Plan | Dummy | Logistic | LightGBM | Final test | Package |",
                    "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
                ]
            )
            lines.extend(
                "| {rows} | {budget:g} | {trial} | {register:.3f} | {profile:.3f} | {plan:.3f} | {dummy:.3f} | {logistic:.3f} | {lightgbm:.3f} | {test:.3f} | {package:.3f} |".format(
                    rows=int(item.get("rows", 0)),
                    budget=float(item.get("memory_gb", 0)),
                    trial=int(item.get("repeat_index", 0)) + 1,
                    register=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("ingest_and_register", 0)
                    ),
                    profile=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("profile_and_problem_detection", 0)
                    ),
                    plan=float(
                        item.get("worker", {}).get("timings", {}).get("planning", 0)
                    ),
                    dummy=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("training_dummy", 0)
                    ),
                    logistic=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("training_logistic", 0)
                    ),
                    lightgbm=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("training_lightgbm", 0)
                    ),
                    test=float(
                        item.get("worker", {})
                        .get("timings", {})
                        .get("final_test_evaluation", 0)
                    ),
                    package=float(
                        item.get("worker", {}).get("timings", {}).get("package", 0)
                    ),
                )
                for item in sorted(
                    end_to_end,
                    key=lambda value: (
                        int(value.get("rows", 0)),
                        float(value.get("memory_gb", 0)),
                        int(value.get("repeat_index", 0)),
                    ),
                )
            )
        lines.extend(
            [
                "",
                "Per-model validation results and generated training stage times:",
                "",
                "| Rows | GB | Trial | Dummy AP | Logistic AP | Logistic n_iter | Logistic converged | LightGBM AP | Dummy train s | Logistic train s | LightGBM train s | Winner | Test AP |",
                "|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---:|",
            ]
        )
        for item in sorted(
            end_to_end,
            key=lambda value: (
                int(value.get("rows", 0)),
                float(value.get("memory_gb", 0)),
                int(value.get("repeat_index", 0)),
            ),
        ):
            worker = item.get("worker", {})
            by_model = {
                str(run.get("model")): run
                for run in worker.get("runs", [])
                if isinstance(run, dict)
            }

            def model_ap(model_runs: dict[str, Any], name: str) -> str:
                run = model_runs.get(name, {})
                value = run.get("validation_metrics", {}).get("average_precision")
                if value is not None:
                    return f"{float(value):.6f}"
                reason = str(run.get("failure_reason", ""))
                if "MEMORY_LIMIT" in reason:
                    return "failed: MEMORY_LIMIT"
                status = str(run.get("status", "failed")).upper()
                return f"failed: {status}"

            logistic = by_model.get("logistic", {})
            logistic_iter = logistic.get("n_iter")
            logistic_converged = logistic.get("converged")
            timings = worker.get("timings", {})
            lines.append(
                "| {rows} | {budget:g} | {trial} | {dummy_ap} | {logistic_ap} | {n_iter} | {converged} | {lightgbm_ap} | {dummy_s:.3f} | {logistic_s:.3f} | {lightgbm_s:.3f} | {winner} | {test_ap} |".format(
                    rows=int(item.get("rows", 0)),
                    budget=float(item.get("memory_gb", 0)),
                    trial=int(item.get("repeat_index", 0)) + 1,
                    dummy_ap=model_ap(by_model, "dummy"),
                    logistic_ap=model_ap(by_model, "logistic"),
                    n_iter="n/a" if logistic_iter is None else logistic_iter,
                    converged="n/a"
                    if logistic_converged is None
                    else str(logistic_converged).lower(),
                    lightgbm_ap=model_ap(by_model, "lightgbm"),
                    dummy_s=float(timings.get("training_dummy", 0)),
                    logistic_s=float(timings.get("training_logistic", 0)),
                    lightgbm_s=float(timings.get("training_lightgbm", 0)),
                    winner=worker.get("winner", "n/a"),
                    test_ap="n/a"
                    if worker.get("test_metrics", {}).get("average_precision") is None
                    else f"{float(worker['test_metrics']['average_precision']):.6f}",
                )
            )
        round_trip = results.get("round_trip_verification")
        if isinstance(round_trip, dict):
            lines.extend(
                [
                    "",
                    (
                        "2M package-source round trip: {winner}, {seconds:.3f} s; "
                        "validation metrics exact={metrics}, prediction sample exact={predictions} "
                        "({prediction_rows} rows), measured on `{commit}` with dirty flag `{dirty}`."
                    ).format(
                        winner=round_trip.get("winner", "n/a"),
                        seconds=float(round_trip.get("wall_seconds", 0)),
                        metrics=round_trip.get("metrics_equal", "unknown"),
                        predictions=round_trip.get(
                            "prediction_sample_equal", "unknown"
                        ),
                        prediction_rows=round_trip.get("prediction_rows", "n/a"),
                        commit=round_trip.get("code_commit", "unknown"),
                        dirty=round_trip.get("working_tree_dirty", "unknown"),
                    ),
                ]
            )
    else:
        lines.append("Not measured yet.")

    eda_records = [
        item
        for item in current_records
        if str(item.get("scenario", "")).startswith("eda_")
    ]
    if eda_records:
        eda_environment = results.get("environment", environment)
        dirty = eda_environment.get("working_tree_dirty", "unknown")
        lines.extend(
            [
                "## EDA",
                "",
                f"Measured on commit `{eda_environment.get('git_commit', 'unknown')}`; working tree dirty flag `{dirty}`.",
                "",
                "Profile, classification and dataset identity preparation use warm caches outside the reported analyzer operation timer. Process-tree RSS still includes Python imports and cached setup.",
                "",
                "| Rows | GB | Analyzer | Mode | Wall s (median) | Peak RSS MB | RSS / budget | Queries | Columns | Rows/s | Status |",
                "|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        grouped_eda: dict[tuple[int, float, str], list[dict[str, Any]]] = {}
        for record in eda_records:
            worker = record.get("worker", {})
            for analysis in worker.get("analyzers", []):
                key = (
                    int(record.get("rows", 0)),
                    float(record.get("memory_gb", 0)),
                    str(analysis.get("analyzer", "unknown")),
                )
                grouped_eda.setdefault(key, []).append(
                    {"record": record, "worker": worker, "analysis": analysis}
                )
        for (rows, budget, name), trials in sorted(grouped_eda.items()):
            walls = [
                float(item["analysis"].get("timings", {}).get("wall_seconds", 0))
                for item in trials
            ]
            peaks = [
                float(item["record"].get("metrics", {}).get("peak_rss_mb", 0))
                for item in trials
            ]
            analysis = trials[0]["analysis"]
            queries = next(
                (
                    int(item.get("queries", 0))
                    for item in trials[0]["worker"].get("estimates", [])
                    if item.get("analyzer") == name
                ),
                0,
            )
            status = "/".join(
                sorted(
                    {str(item["record"].get("status", "unknown")) for item in trials}
                )
            )
            wall = statistics.median(walls)
            peak = max(peaks, default=0.0)
            lines.append(
                f"| {rows} | {budget:g} | {name} | {analysis.get('mode', 'n/a')} | {wall:.3f} | {peak:.1f} | {peak / (budget * 1024):.3f} | {queries} | {analysis.get('columns_analyzed', 0)} | {rows / wall if wall else 0:.1f} | {status} |"
            )
        lines.extend(
            [
                "",
                "### Cost-model time validation",
                "",
                "| Rows | GB | Analyzer | Estimated s | Measured s (median) | Estimate / measured | Check |",
                "|---:|---:|---|---:|---:|---:|---|",
            ]
        )
        for key, trials in sorted(grouped_eda.items()):
            rows, budget, name = key
            worker = trials[0]["worker"]
            estimate = next(
                (
                    float(item.get("est_seconds", 0))
                    for item in worker.get("estimates", [])
                    if item.get("analyzer") == name
                ),
                0.0,
            )
            actual = statistics.median(
                float(item["analysis"].get("timings", {}).get("wall_seconds", 0))
                for item in trials
            )
            ratio = estimate / actual if actual else float("inf")
            check = "PASS" if actual <= estimate <= 3 * actual else "FAIL"
            lines.append(
                f"| {rows} | {budget:g} | {name} | {estimate:.3f} | {actual:.3f} | {ratio:.3f} | {check} |"
            )
        accuracy = results.get("eda_sampled_accuracy")
        if isinstance(accuracy, dict):
            lines.extend(
                [
                    "",
                    "2M sampled-versus-exact summary: maximum absolute error "
                    f"{accuracy.get('max_absolute_error', 'n/a')}; median absolute "
                    f"error {accuracy.get('median_absolute_error', 'n/a')}.",
                ]
            )
        lines.append("")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results", type=Path, default=Path("benchmarks/results/latest.json")
    )
    parser.add_argument("--out", type=Path, default=Path("docs/benchmarks.md"))
    args = parser.parse_args()
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    args.out.write_text(render_report(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
