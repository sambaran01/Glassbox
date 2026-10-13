"""Measure report rendering against bounded synthetic evidence bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]


def _git(command: list[str]) -> str:
    result = subprocess.run(
        ["git", *command], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _bundle(columns: int) -> dict[str, Any]:
    names = [f"feature_{index:04d}" for index in range(columns)]
    column_data = {
        name: {
            "dtype": "DOUBLE",
            "null_pct": (index % 100) / 100,
            "distinct_count": 100 + index,
            "mean": index / 10,
            "std": index / 100 + 1,
            "quantiles": {"0.25": index / 20, "0.5": index / 10},
            "histogram": {"counts": [index % 37 for _ in range(20)]},
        }
        for index, name in enumerate(names)
    }
    findings = [
        {
            "severity": "WARNING" if index % 4 == 0 else "INFO",
            "code": "synthetic_missingness",
            "message": f"Recorded synthetic finding for {name}",
            "columns": [name],
            "evidence": {"null_pct": (index % 100) / 100, "sample_rows": 20000},
            "recommendation": "Review the field before downstream use.",
        }
        for index, name in enumerate(names)
    ]
    ledger = [
        {
            "run_id": "report-benchmark",
            "seq": index + 1,
            "stage": "eda_findings",
            "subject": name,
            "decision": "finding_recorded",
            "reasons": ["Synthetic benchmark ledger evidence"],
            "evidence": {"severity": findings[index]["severity"], "column": name},
            "confidence": 0.9,
            "alternatives": ["No action"],
            "overridable": True,
            "overrides": None,
            "actor": "system",
            "reason_for_override": None,
            "timestamp": "2026-01-01T00:00:00Z",
        }
        for index, name in enumerate(names)
    ]
    seed = f"glassbox-report-{columns}".encode()
    return {
        "schema_version": 1,
        "dataset_hash": hashlib.sha256(seed).hexdigest(),
        "config_hash": hashlib.sha256(seed + b"-config").hexdigest(),
        "dataset_profile": {"rows": 100000, "columns": columns},
        "classifications": {
            name: {
                "name": name,
                "role": "NUMERICAL",
                "confidence": 0.95,
                "reasons": ["Synthetic benchmark classification"],
                "evidence": {"dtype": "DOUBLE"},
            }
            for name in names
        },
        "ledger": ledger,
        "results": [
            {
                "analyzer": "quality",
                "version": "benchmark",
                "status": "WARNING",
                "mode": "SAMPLED",
                "columns": column_data,
                "findings": findings,
                "timings": {"wall_seconds": 1.0},
                "failure_reason": None,
                "traceback": None,
                "started_at": "2026-01-01T00:00:00Z",
                "columns_analyzed": columns,
                "columns_skipped": {},
            }
        ],
    }


def _worker(columns: int) -> dict[str, Any]:
    from glassbox.reporting import load_evidence, render_report

    with tempfile.TemporaryDirectory(prefix="glassbox-report-bench-") as temporary:
        evidence_path = Path(temporary) / "evidence.json"
        evidence_path.write_text(
            json.dumps(_bundle(columns), sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        started = time.perf_counter()
        evidence = load_evidence(evidence_path)
        loading_seconds = time.perf_counter() - started
        started = time.perf_counter()
        html = render_report(evidence)
        rendering_seconds = time.perf_counter() - started
    return {
        "columns": columns,
        "findings": columns,
        "decisions": columns,
        "chart_elements": html.count("<svg "),
        "loading_validation_seconds": loading_seconds,
        "rendering_seconds": rendering_seconds,
        "html_bytes": len(html.encode("utf-8")),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker-columns", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker_columns is not None:
        print(json.dumps(_worker(args.worker_columns), sort_keys=True))
        return 0
    results = []
    for columns in (50, 150, 500):
        measured = measure_subprocess(
            [
                sys.executable,
                "-m",
                "benchmarks.reporting",
                "--worker-columns",
                str(columns),
            ],
            cwd=ROOT,
        )
        if measured.exit_code != 0:
            results.append(
                {
                    "columns": columns,
                    "status": "failed",
                    "exit_code": measured.exit_code,
                    "stderr": measured.stderr_tail,
                }
            )
            continue
        worker = json.loads(measured.stdout_tail.strip().splitlines()[-1])
        results.append(
            {
                **worker,
                "status": "succeeded",
                "process_tree_wall_seconds": measured.wall_seconds,
                "process_tree_peak_rss_mb": measured.peak_rss_mb,
            }
        )
    result = {
        "schema_version": 1,
        "commit": _git(["rev-parse", "HEAD"]),
        "working_tree_dirty": bool(_git(["status", "--porcelain"])),
        "measured_at_utc": datetime.now(UTC).isoformat(),
        "host": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "total_ram_bytes": psutil.virtual_memory().total,
        },
        "evidence_generator": "deterministic synthetic quality bundle",
        "results": results,
    }
    output = (
        args.output
        or ROOT / "benchmarks" / "results" / "audit" / "m2p5_reporting" / "latest.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(output)
    return 0 if all(row["status"] == "succeeded" for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
