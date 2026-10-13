"""Reproducible small feature-pipeline fit/transform/replay benchmark."""

from __future__ import annotations

import json
import platform
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd
import psutil

from glassbox.core.budget import ResourceBudget
from glassbox.features import FeaturePipeline, TransformOperation, TransformSpec


def _tree_rss() -> int:
    process = psutil.Process()
    total = cast(int, process.memory_info().rss)
    for child in process.children(recursive=True):
        try:
            total += cast(int, child.memory_info().rss)
        except psutil.Error:
            continue
    return total


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def run(rows: int = 7500, seed: int = 321) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2022-01-01", periods=rows, freq="h", tz="UTC")
    frame = pd.DataFrame(
        {
            "amount": rng.lognormal(3, 1, rows).astype(np.float32),
            "income": rng.normal(60_000, 15_000, rows).astype(np.float32),
            "region": rng.choice(["north", "south", "west", "east"], rows),
            "account": [f"account-{i % 1200}" for i in range(rows)],
            "created": dates.astype(str),
            "target": rng.integers(0, 2, rows),
        }
    )
    frame.loc[::17, "income"] = np.nan
    train_end = int(rows * 0.7)
    valid_end = int(rows * 0.85)
    X_train = frame.iloc[:train_end].drop(columns="target")
    X_valid = frame.iloc[train_end:valid_end].drop(columns="target").copy()
    X_test = frame.iloc[valid_end:].drop(columns="target")
    X_valid.at[X_valid.index[0], "amount"] = 1e9
    X_valid.at[X_valid.index[1], "region"] = "validation-only"
    spec = TransformSpec(
        split_identity=f"seed-{seed}-70-15-15",
        operations=[
            TransformOperation(
                operation_id="amount_log", type="log1p", sources=["amount"]
            ),
            TransformOperation(
                operation_id="income_robust", type="robust_scale", sources=["income"]
            ),
            TransformOperation(
                operation_id="income_missing",
                type="missing_indicator",
                sources=["income"],
            ),
            TransformOperation(
                operation_id="region_ohe",
                type="one_hot",
                sources=["region"],
                params={"max_categories": 10},
            ),
            TransformOperation(
                operation_id="account_hash",
                type="hashing",
                sources=["account"],
                params={"n_features": 128, "seed": seed},
            ),
            TransformOperation(
                operation_id="created_parts",
                type="datetime_parts",
                sources=["created"],
                params={
                    "parts": ["month", "hour", "weekend"],
                    "format": "%Y-%m-%d %H:%M:%S%z",
                    "timezone": "utc",
                },
            ),
        ],
    )
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
    baseline = _tree_rss()
    peak = baseline
    sampling = True

    def sample() -> None:
        nonlocal peak
        while sampling:
            peak = max(peak, _tree_rss())
            time.sleep(0.02)

    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    started = time.perf_counter()
    pipeline = FeaturePipeline(spec, resource_budget=budget).fit(X_train)
    fit_seconds = time.perf_counter() - started
    started = time.perf_counter()
    train_matrix = pipeline.transform(X_train)
    valid_matrix = pipeline.transform(X_valid)
    test_matrix = pipeline.transform(X_test)
    transform_seconds = time.perf_counter() - started
    state = pipeline.state_document()
    state_bytes = len(json.dumps(state, sort_keys=True, allow_nan=False).encode())
    started = time.perf_counter()
    restored = FeaturePipeline.from_state_document(state, resource_budget=budget)
    replay = restored.transform(X_valid)
    restore_seconds = time.perf_counter() - started
    if hasattr(valid_matrix, "toarray"):
        equal = np.array_equal(
            cast(Any, valid_matrix).toarray(),
            cast(Any, replay).toarray(),
            equal_nan=True,
        )
    else:
        equal = np.array_equal(
            valid_matrix.to_numpy(), replay.to_numpy(), equal_nan=True
        )
    del train_matrix, valid_matrix, test_matrix, replay
    sampling = False
    monitor.join(timeout=1)
    return {
        "rows": rows,
        "columns": int(frame.shape[1] - 1),
        "seed": seed,
        "budget_gb": budget.memory_gb,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "fit_seconds": fit_seconds,
        "transform_train_validation_test_seconds": transform_seconds,
        "restore_and_validation_replay_seconds": restore_seconds,
        "peak_tree_rss_bytes": peak,
        "incremental_peak_tree_rss_bytes": max(0, peak - baseline),
        "estimated_peak_bytes": pipeline.estimated_peak_bytes,
        "output_width": len(pipeline.output_names),
        "sparse_output": pipeline.sparse_output,
        "fitted_state_bytes": state_bytes,
        "replay_equal_with_nan": bool(equal),
    }


def main() -> None:
    result = run()
    destination = Path("benchmarks/results/audit/m3-feature-transform.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
