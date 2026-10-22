"""Render a concise Markdown summary from a raw real-world benchmark record."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

_DATASET_LABELS = {
    "adult-income": "Adult Income",
    "bike-sharing": "Bike Sharing (hourly)",
    "bank-marketing": "Bank Marketing (pre-call)",
    "covertype": "Covertype",
}
_SOURCE_URLS = {
    "adult-income": "https://archive.ics.uci.edu/dataset/2/adult",
    "bike-sharing": "https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset",
    "bank-marketing": "https://archive.ics.uci.edu/dataset/222/bank+marketing",
    "covertype": "https://archive.ics.uci.edu/dataset/31/covertype",
}
_TARGET_POLICIES = {
    "adult-income": (
        "Predict income >50K from the 14 supplied non-target census attributes; "
        "no documented post-outcome field was excluded."
    ),
    "covertype": (
        "Predict Cover_Type from the 54 supplied cartographic predictors; no "
        "target-derived field was identified in the source schema."
    ),
}


def _number(value: object, digits: int = 3) -> str:
    return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "—"


def _metric_keys(task: str) -> tuple[str, ...]:
    if task == "regression":
        return ("rmse", "mae", "r2")
    if task == "multiclass_classification":
        return ("accuracy", "f1_macro", "f1_weighted", "roc_auc_ovr")
    return ("accuracy", "f1", "roc_auc", "average_precision")


def _metrics(document: object, keys: tuple[str, ...]) -> str:
    if not isinstance(document, dict):
        return "—"
    return ", ".join(f"{key}={_number(document.get(key))}" for key in keys)


def _leakage_summary(glassbox: dict[str, Any]) -> str:
    evidence = glassbox.get("leakage_evidence")
    results = evidence.get("results") if isinstance(evidence, dict) else None
    leakage = next(
        (
            item
            for item in results or []
            if isinstance(item, dict) and item.get("analyzer") == "leakage"
        ),
        None,
    )
    if not isinstance(leakage, dict):
        return "not recorded"
    findings = leakage.get("findings")
    columns = sorted(
        {
            name
            for finding in findings or []
            if isinstance(finding, dict)
            for name in finding.get("columns", [])
            if isinstance(name, str)
        }
    )
    suffix = f"; review flags: {', '.join(columns)}" if columns else "; no flags"
    return (
        f"{leakage.get('status', 'unknown')} / {leakage.get('mode', 'unknown')}{suffix}"
    )


def render_report(document: dict[str, Any]) -> str:
    """Render measurements without recomputing or inferring values."""
    datasets = document.get("datasets")
    environment = document.get("environment")
    if not isinstance(datasets, dict) or not isinstance(environment, dict):
        raise ValueError("benchmark record must contain datasets and environment")
    platform_name = environment.get(
        "platform_release", environment.get("platform", "not recorded")
    )
    cpu_name = environment.get("processor") or "not reported"
    logical_processors = environment.get("logical_cpu_count") or "not reported"
    ram_gib = _number(int(environment.get("host_memory_total_bytes", 0)) / 1024**3, 2)

    lines = [
        "# Real-world ML benchmarks — v1.0",
        "",
        "> These are single-run measurements on the recorded Windows host, not "
        "performance guarantees. Glassbox and both baselines use the exact same "
        "recorded train/validation/test row assignments. See the JSON file beside "
        "this report for raw stage output, resource samples, hashes, and failures.",
        "",
        f"- Application base commit: `{document.get('git_commit', 'not recorded')}`",
        "- Benchmark source SHA-256: "
        f"`{document.get('benchmark_source_sha256', 'not recorded')}`",
        f"- Platform: {platform_name}",
        f"- CPU: {cpu_name}; logical processors: {logical_processors}; "
        f"RAM: {ram_gib} GiB",
        "",
        "## Comparison",
        "",
        "All binary classifiers select the F1 threshold on the shared validation "
        "partition; the held-out test partition is evaluated once. Dummy uses "
        "prior scores for classification and the training mean for regression; "
        "threshold tuning can select one label for all rows when a prior score is "
        "constant. The sklearn pipeline fits median/mode imputers, "
        "standard scaling for numeric columns, one-hot encoding for categorical "
        "columns, then LogisticRegression or Ridge. Glassbox runs one approved "
        "LogisticRegression candidate (Ridge for regression), with its normal 2 GiB "
        "budget and one thread. Glassbox full-workflow time includes ingest, sampled "
        "leakage EDA, planning, approval, and training; baseline time includes the "
        "baseline worker's load, fit, validation threshold selection, and test "
        "scoring.",
        "",
        "| Dataset / arm | Rows (train / val / test) | Test metrics | Wall seconds | "
        "Peak process-tree RSS |",
        "|---|---:|---|---:|---:|",
    ]
    order = ("adult-income", "bike-sharing", "bank-marketing", "covertype")
    for name in order:
        result = datasets.get(name)
        if not isinstance(result, dict):
            lines.append(f"| {_DATASET_LABELS[name]} | — | **not run** | — | — |")
            continue
        dataset = result.get("dataset", {})
        split = result.get("split", {})
        counts = split.get("counts", {}) if isinstance(split, dict) else {}
        rows = dataset.get("rows", "—") if isinstance(dataset, dict) else "—"
        row_counts = (
            f"{counts.get('train', '—')} / {counts.get('validation', '—')} / "
            f"{counts.get('test', '—')}"
            if isinstance(counts, dict)
            else "—"
        )
        keys = _metric_keys(
            str(dataset.get("task", "")) if isinstance(dataset, dict) else ""
        )
        glassbox = result.get("glassbox")
        arms = result.get("arms")
        if not isinstance(glassbox, dict) or not isinstance(arms, dict):
            lines.append(
                f"| {_DATASET_LABELS[name]} | {rows} ({row_counts}) | "
                "**failed** | — | — |"
            )
            continue
        stage_data = glassbox.get("stages", {})
        training = (
            stage_data.get("training", {}) if isinstance(stage_data, dict) else {}
        )
        if not isinstance(training, dict):
            training = {}
        gb_runtime = glassbox.get("total_wall_seconds")
        gb_peak = glassbox.get("peak_stage_process_tree_rss_mb")
        gb_label = (
            f"Glassbox; workflow {_number(gb_runtime)}s / training "
            f"{_number(training.get('wall_seconds'))}s"
        )
        lines.append(
            f"| {_DATASET_LABELS[name]} — {gb_label} | {rows} ({row_counts}) | "
            f"{_metrics(glassbox.get('test_metrics'), keys)} | {_number(gb_runtime)} | "
            f"{_number(gb_peak, 2)} MiB |"
        )
        for arm_name in ("dummy", "sklearn-pipeline"):
            arm = arms.get(arm_name)
            if not isinstance(arm, dict):
                lines.append(
                    f"| {arm_name} | {rows} ({row_counts}) | **not recorded** | — | — |"
                )
                continue
            measurement = arm.get("measurement", {})
            if not isinstance(measurement, dict):
                measurement = {}
            lines.append(
                f"| {_DATASET_LABELS[name]} — {arm_name} | {rows} ({row_counts}) | "
                f"{_metrics(arm.get('metrics'), keys)} | "
                f"{_number(measurement.get('wall_seconds'))} | "
                f"{_number(measurement.get('peak_process_tree_rss_mb'), 2)} MiB |"
            )

    lines.extend(
        [
            "",
            "`Peak process-tree RSS` is the highest sampled sum across the measured "
            "process tree, not a hard memory bound. Glassbox RSS is the maximum "
            "across workflow stages; baseline RSS is measured for its worker. Wall "
            "time is a single observed process run and includes startup overhead.",
            "",
            "## Dataset timing, leakage review, and outcome",
            "",
            "| Dataset | Target policy and excluded columns | "
            "Glassbox leakage review | Result / failure stage |",
            "|---|---|---|---|",
        ]
    )
    for name in order:
        result = datasets.get(name)
        if not isinstance(result, dict):
            continue
        policy = result.get("target_timing_and_exclusions", {})
        dataset = result.get("dataset", {})
        glassbox = result.get("glassbox", {})
        policy = policy if isinstance(policy, dict) else {}
        dataset = dataset if isinstance(dataset, dict) else {}
        glassbox = glassbox if isinstance(glassbox, dict) else {}
        exclusions = policy.get("excluded_columns") or []
        exclusion_text = ", ".join(f"`{column}`" for column in exclusions) or "none"
        rationale = policy.get("rationale", "")
        if rationale.startswith("Source and target timing policy"):
            rationale = _TARGET_POLICIES.get(name, rationale)
        stage = glassbox.get("failure_stage") or "none"
        failure = glassbox.get("failure") or result.get("failure")
        result_text = str(result.get("status", "unknown"))
        if failure:
            result_text += f"; `{stage}`: {str(failure).replace('|', '/')}"
        lines.append(
            f"| {_DATASET_LABELS[name]} "
            f"(`{policy.get('target', dataset.get('target', 'unknown'))}`) | "
            f"{exclusion_text}; {rationale} | "
            f"{_leakage_summary(glassbox)}. These are screening/review signals, not "
            f"automatic feature removals or proof of leakage. | {result_text} |"
        )

    lines.extend(
        [
            "",
            "## Reproduction",
            "",
            "Use the same source files whose SHA-256 values appear in the raw JSON. "
            "No benchmark data is committed. The workspace must be new and empty; "
            "the runner refuses to reuse a workspace containing old plans or "
            "artifacts.",
            "",
            "```powershell",
            "python -m benchmarks.real_world_ml `",
            "  --data-root C:\\Users\\Lenovo\\Desktop\\datas `",
            "  --workspace .build\\real-world-ml-v1.0-new `",
            "  --output docs\\audits\\real-world-ml-benchmarks-v1.0.json",
            "python -m benchmarks.render_real_world_report `",
            "  docs\\audits\\real-world-ml-benchmarks-v1.0.json `",
            "  docs\\audits\\real-world-ml-benchmarks-v1.0.md",
            "```",
            "",
            "Dataset sources: "
            + ", ".join(
                f"[{_DATASET_LABELS[name]}]({_SOURCE_URLS[name]})" for name in order
            )
            + ".",
            "",
            "## Interpretation limits",
            "",
            "The datasets have different sizes and domains; each is a separate task, "
            "not a pooled leaderboard. These results are one seed/one host and do not "
            "establish confidence intervals, 1M–2M row performance, sustained-load "
            "behavior, or production capacity. A standard-library validation failure "
            "or runtime error remains recorded as a failure in the JSON rather than "
            "being omitted from the comparison.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "output",
        type=Path,
        nargs="?",
        default=Path("docs/audits/real-world-ml-benchmarks-v1.0.md"),
    )
    args = parser.parse_args(argv)
    document = json.loads(args.input.read_text(encoding="utf-8"))
    report = render_report(document)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8", newline="\n")
    print(f"Wrote benchmark report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
