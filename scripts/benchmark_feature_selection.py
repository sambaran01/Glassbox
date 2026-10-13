"""Small deterministic transform-plus-selection benchmark and replay check."""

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
from glassbox.features import (
    FeaturePipeline,
    SelectionConfig,
    TransformOperation,
    TransformSpec,
    load_selection_artifact,
    select_features,
)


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


def run(rows: int = 7500, seed: int = 913) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=rows).astype(np.float32)
    target = (signal + rng.normal(0, 0.8, rows) > 0).astype(int)
    dates = pd.date_range("2024-01-01", periods=rows, freq="h", tz="UTC")
    frame = pd.DataFrame(
        {
            "signal": signal,
            "signal_copy": signal.copy(),
            "amount": rng.lognormal(3, 1, rows).astype(np.float32),
            "income": rng.normal(60_000, 15_000, rows).astype(np.float32),
            "region": rng.choice(["north", "south", "east", "west"], rows),
            "account": [f"account-{i % 700}" for i in range(rows)],
            "created": dates.astype(str),
            "constant": np.ones(rows, dtype=np.float32),
            "rare": (rng.random(rows) < 0.003).astype(np.float32),
            "label": target,
        }
    )
    frame.loc[::19, "income"] = np.nan
    frame.loc[::997, "region"] = None
    train_end = int(rows * 0.7)
    valid_end = int(rows * 0.85)
    train = frame.iloc[:train_end].copy()
    validation = frame.iloc[train_end:valid_end].copy()
    test = frame.iloc[valid_end:].copy()
    validation.loc[validation.index[0], "amount"] = 1e8
    validation.loc[validation.index[1], "region"] = "validation-only"
    source_columns = [column for column in frame.columns if column != "label"]
    spec = TransformSpec(
        target="label",
        dataset_fingerprint="c" * 64,
        schema_fingerprint="d" * 64,
        split_identity=f"selection-benchmark-{seed}-70-15-15",
        operations=[
            TransformOperation(
                operation_id="signal", type="signed_log1p", sources=["signal"]
            ),
            TransformOperation(
                operation_id="signal_copy",
                type="signed_log1p",
                sources=["signal_copy"],
            ),
            TransformOperation(operation_id="amount", type="log1p", sources=["amount"]),
            TransformOperation(
                operation_id="income_scale",
                type="robust_scale",
                sources=["income"],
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
                params={"n_features": 32, "seed": seed},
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
            TransformOperation(
                operation_id="constant",
                type="signed_log1p",
                sources=["constant"],
            ),
            TransformOperation(
                operation_id="rare",
                type="signed_log1p",
                sources=["rare"],
            ),
        ],
    )
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
    config = SelectionConfig(
        max_features=100,
        max_pairs=1000,
        max_samples=5000,
        random_seed=seed,
        near_constant_prevalence_threshold=0.99,
        non_finite_policy="zero",
    )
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
    pipeline = FeaturePipeline(spec, resource_budget=budget).fit(train[source_columns])
    train_matrix = pipeline.transform(train[source_columns])
    validation_matrix = pipeline.transform(validation[source_columns])
    test_matrix = pipeline.transform(test[source_columns])
    transform_seconds = time.perf_counter() - started
    started = time.perf_counter()
    artifact = select_features(
        train_matrix,
        train["label"].to_numpy(),
        feature_names=pipeline.output_names,
        lineage=pipeline.lineage,
        dataset_fingerprint=str(spec.dataset_fingerprint),
        transformation_state_identity=pipeline.state_identity,
        partition_identity=str(spec.split_identity),
        target_column="label",
        problem_type="binary_classification",
        config=config,
        resource_budget=budget,
    )
    selection_seconds = time.perf_counter() - started
    serialized = json.dumps(artifact.model_dump(mode="json"), sort_keys=True)
    restored_artifact = load_selection_artifact(serialized)
    started = time.perf_counter()
    replay = select_features(
        train_matrix,
        train["label"].to_numpy(),
        feature_names=pipeline.output_names,
        lineage=pipeline.lineage,
        dataset_fingerprint=str(spec.dataset_fingerprint),
        transformation_state_identity=pipeline.state_identity,
        partition_identity=str(spec.split_identity),
        target_column="label",
        problem_type="binary_classification",
        config=config,
        resource_budget=budget,
    )
    repeat_seconds = time.perf_counter() - started
    deterministic = artifact.artifact_identity == replay.artifact_identity
    del validation_matrix, test_matrix, train_matrix
    sampling = False
    monitor.join(timeout=1)
    return {
        "rows": rows,
        "train_rows": len(train),
        "validation_rows": len(validation),
        "test_rows": len(test),
        "raw_columns": len(source_columns),
        "seed": seed,
        "budget_gb": budget.memory_gb,
        "threads": budget.threads,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "transform_train_validation_test_seconds": transform_seconds,
        "selection_seconds": selection_seconds,
        "repeat_selection_seconds": repeat_seconds,
        "peak_tree_rss_bytes": peak,
        "incremental_peak_tree_rss_bytes": max(0, peak - baseline),
        "estimated_peak_bytes": artifact.resource_estimates["estimated_peak_bytes"],
        "transformed_width": len(pipeline.output_names),
        "sparse_output": pipeline.sparse_output,
        "evaluated_features": len(artifact.evaluated_features),
        "redundancy_groups": len(artifact.redundancy_groups),
        "evaluated_pairs": artifact.resource_estimates["evaluated_pairs"],
        "accepted_retain_count": sum(
            result.recommendation == "retain" for result in artifact.feature_results
        ),
        "advisory_review_or_remove_count": sum(
            result.recommendation in {"review", "remove"}
            for result in artifact.feature_results
        ),
        "skipped_methods": [
            item.model_dump(mode="json") for item in artifact.skipped_methods
        ],
        "artifact_bytes": len(serialized.encode()),
        "artifact_restore_valid": (
            restored_artifact.artifact_identity == artifact.artifact_identity
        ),
        "repeat_identity_equal": deterministic,
    }


def main() -> None:
    result = run()
    destination = Path("benchmarks/results/audit/m3-feature-selection.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
