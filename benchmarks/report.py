"""Render benchmark result JSON as the published benchmark tables."""

# Table rows are intentionally emitted as single Markdown source lines.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def render_report(results: dict[str, Any]) -> str:
    """Render one run payload without inventing missing measurements."""
    environment = results.get("environment", {})
    versions = environment.get("versions", {})
    cpu_cores = f"{environment.get('physical_cores', 'unknown')} physical / {environment.get('logical_cores', 'unknown')} logical"
    ram_gb = float(environment.get("total_ram_bytes", 0)) / (1024**3)
    lines = [
        "# Benchmarks",
        "",
        f"Measured on commit `{environment.get('git_commit', 'unknown')}` at {results.get('timestamp', 'unknown')}.",
        "",
        "## Method",
        "",
        "Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. Dataset file size and detected temporary spill are recorded with each result.",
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
        f"| Memory budgets | {', '.join(str(value) for value in results.get('memory_budgets_gb', []))} GB |",
        f"| Git commit | `{environment.get('git_commit', 'unknown')}` |",
        f"| Working tree dirty at measurement | {environment.get('working_tree_dirty', 'unknown')} |",
        "",
        "## Engine scan scenarios",
        "",
    ]
    records = results.get("results", [])
    budgets = results.get("memory_budgets_gb", [])
    for budget in budgets:
        lines.extend(
            [
                f"### Memory budget: {budget} GB",
                "",
                "| Rows | Scenario | Wall s | Peak RSS MB | CPU util | Rows/s | Status |",
                "|---:|---|---:|---:|---:|---:|---|",
            ]
        )
        matching = [record for record in records if record.get("memory_gb") == budget]
        for record in matching:
            metrics = record.get("metrics", {})
            lines.append(
                "| {rows} | {scenario} | {wall:.3f} | {rss:.1f} | {cpu:.2f} | {rate:.1f} | {status} |".format(
                    rows=record.get("rows", ""),
                    scenario=record.get("scenario", ""),
                    wall=float(metrics.get("wall_seconds", 0)),
                    rss=float(metrics.get("peak_rss_mb", 0)),
                    cpu=float(metrics.get("cpu_utilization", 0)),
                    rate=float(record.get("rows_per_second", 0)),
                    status=record.get("status", "unknown"),
                )
            )
        lines.append("")
    criterion = next(
        (
            record
            for record in records
            if record.get("rows") == 2_000_000
            and record.get("memory_gb") == 3
            and record.get("scenario") == "row_count_schema"
        ),
        None,
    )
    lines.extend(
        [
            "## M0 exit criterion",
            "",
            "| Rows | Memory GB | Scenario | Wall s | Peak RSS MB | Status |",
            "|---:|---:|---|---:|---:|---|",
        ]
    )
    if criterion is None:
        lines.append(
            "| 2,000,000 | 3 | row_count_schema | not measured | not measured | missing |"
        )
    else:
        metrics = criterion.get("metrics", {})
        lines.append(
            "| 2,000,000 | 3 | row_count_schema | {wall:.3f} | {rss:.1f} | {status} |".format(
                wall=float(metrics.get("wall_seconds", 0)),
                rss=float(metrics.get("peak_rss_mb", 0)),
                status=criterion.get("status", "unknown"),
            )
        )
    lines.extend(
        ["", "## Ingestion and profiling", "", "Not measured yet (milestone M1+).", ""]
    )
    lines.extend(
        [
            "| Rows | Ingest s | Profile s | Peak RSS MB | Disk MB | Rows/s |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    lines.extend([f"| {size} | | | | | |" for size in ("100K", "500K", "1M", "2M")])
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
        ]
    )
    lines.append("| 2M | | | | | |")
    return "\n".join(lines) + "\n"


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
