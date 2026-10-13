"""Measure bounded discovery using deterministic saved EDA evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _fixture(columns: int, rows: int) -> dict[str, Any]:
    names = [f"numeric_{index:04d}" for index in range(columns)]
    bundle = {
        "schema_version": 1,
        "dataset_hash": _digest(f"feature-discovery-{rows}-{columns}"),
        "config_hash": _digest("feature-discovery-config"),
        "results": [
            {
                "analyzer": "numerical",
                "version": "benchmark",
                "status": "SUCCESS",
                "mode": "EXACT",
                "columns": {
                    name: {
                        "dtype": "DOUBLE",
                        "null_pct": 0.08,
                        "skewness": 2.5,
                        "outliers_1_5_iqr": {"share": 0.02},
                    }
                    for name in names
                },
                "findings": [],
                "timings": {},
                "started_at": "2026-01-01T00:00:00Z",
                "columns_analyzed": columns,
            }
        ],
    }
    return {
        **bundle,
        "schema_fingerprint": _digest(f"schema-{columns}"),
        "target": "target",
        "dataset_profile": {"rows": rows, "columns": columns + 1},
        "classifications": {
            **{
                name: {
                    "name": name,
                    "role": "NUMERICAL",
                    "confidence": 0.9,
                    "reasons": ["synthetic numeric fixture"],
                    "evidence": {"dtype": "DOUBLE"},
                }
                for name in names
            },
            "target": {
                "name": "target",
                "role": "TARGET",
                "confidence": 0.99,
                "reasons": ["explicit target"],
                "evidence": {"dtype": "BOOLEAN"},
            },
        },
        "ledger": [],
    }


def _worker(columns: int, rows: int) -> dict[str, Any]:
    from glassbox.core.budget import ResourceBudget
    from glassbox.features import DiscoveryConfig, discover_features

    evidence = _fixture(columns, rows)
    dataset_hash = str(evidence["dataset_hash"])
    schema_hash = str(evidence["schema_fingerprint"])
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=10)
    config = DiscoveryConfig(max_recommendations=100, max_interactions=0)
    started = time.perf_counter()
    artifact = discover_features(
        evidence,
        dataset_fingerprint=dataset_hash,
        schema_fingerprint=schema_hash,
        budget=budget,
        config=config,
    )
    discovery_seconds = time.perf_counter() - started
    encoded = json.dumps(
        artifact.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    return {
        "rows": rows,
        "columns": columns,
        "recommendation_count": len(artifact.recommendations),
        "rejected_count": len(artifact.rejected_candidates),
        "estimated_feature_expansion": artifact.resource_estimates[
            "estimated_selected_width"
        ],
        "artifact_size_bytes": len(encoded),
        "discovery_seconds": discovery_seconds,
        "persisted_evidence_reused": True,
        "analyzers_rerun": False,
        "models_trained": False,
    }


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--columns", type=int)
    parser.add_argument("--rows", type=int, default=10_000)
    args = parser.parse_args()
    if args.worker:
        if args.columns is None:
            raise SystemExit("--columns is required in worker mode")
        print(json.dumps(_worker(args.columns, args.rows), sort_keys=True))
        return

    results: list[dict[str, Any]] = []
    for columns in (50, 150, 500):
        process = measure_subprocess(
            [
                sys.executable,
                "-m",
                "benchmarks.feature_discovery",
                "--worker",
                "--columns",
                str(columns),
                "--rows",
                str(args.rows),
            ],
            cwd=ROOT,
        )
        if process.exit_code != 0:
            raise RuntimeError(process.stderr_tail or process.stdout_tail)
        measured = json.loads(process.stdout_tail.strip().splitlines()[-1])
        results.append(
            {
                **measured,
                "process_wall_seconds": process.wall_seconds,
                "peak_process_tree_rss_mb": process.peak_rss_mb,
                "exit_code": process.exit_code,
            }
        )
    payload = {
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "platform": platform.platform(),
        "python": sys.version,
        "rows": args.rows,
        "budget_gb": 2,
        "threads": 1,
        "seed": 274,
        "evidence_kind": "deterministic synthetic saved EDA bundle",
        "feature_discovery_cache": (
            "none; runs reuse saved evidence without analyzer scans"
        ),
        "results": results,
    }
    output = ROOT / "benchmarks" / "results" / "audit" / "m3-feature-discovery.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(output)


if __name__ == "__main__":
    main()
