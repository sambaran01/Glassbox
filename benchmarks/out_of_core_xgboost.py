"""Approved XGBoost external-memory lifecycle and bounded reference check."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import xgboost as xgb

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]
SEED = 512
PREDICTION_RTOL = 0.02
PREDICTION_ATOL = 0.06


def _cli_task(root: Path, rows: int, task: str) -> dict[str, Any]:
    from typer.testing import CliRunner

    from glassbox.artifacts.package import verify_manifest
    from glassbox.cli.main import app
    from glassbox.engine.batches import ParquetShardBatchSource
    from glassbox.modeling.incremental import IncrementalPreprocessor, _target_values
    from glassbox.modeling.preprocessing.spec import PreprocessingSpec
    from glassbox.modeling.xgboost_external_memory import _validation_metrics
    from glassbox.plans import load_plan

    rng = np.random.default_rng(SEED)
    signal = rng.normal(size=rows)
    secondary = rng.normal(size=rows)
    signal[::31] = np.nan
    if task == "binary_classification":
        target = (np.nan_to_num(signal) + 0.6 * secondary > 0).astype(np.int8)
    else:
        target = np.nan_to_num(signal) + 0.6 * secondary + rng.normal(0, 0.05, rows)
    source = root / f"{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal, "secondary": secondary, "target": target}),
            preserve_index=False,
        ),
        source,
        row_group_size=2_048,
    )
    del signal, secondary, target

    home = root / f"h-{task}"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "30",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
    }
    runner = CliRunner()
    result = runner.invoke(app, ["ingest", str(source)], env=env)
    if result.exit_code:
        raise RuntimeError(result.output + str(result.exception))
    dataset_identity = str(json.loads(result.stdout)["dataset_hash"])
    plan_path = root / f"{task}.yaml"
    result = runner.invoke(
        app,
        [
            "plan",
            dataset_identity[:12],
            "--target",
            "target",
            "--model",
            "xgboost",
            "--out-of-core",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "30",
            "--seed",
            str(SEED),
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    if result.exit_code:
        raise RuntimeError(result.output + str(result.exception))
    for command in (
        ["plan-validate", str(plan_path)],
        ["plan-approve", str(plan_path)],
    ):
        result = runner.invoke(app, command, env=env)
        if result.exit_code:
            raise RuntimeError(result.output + str(result.exception))
    plan = load_plan(plan_path)
    started = time.perf_counter()
    result = runner.invoke(
        app, ["run", "--plan", str(plan_path), "--yes", "--quiet"], env=env
    )
    cli_run_seconds = time.perf_counter() - started
    if result.exit_code:
        raise RuntimeError(result.output + str(result.exception))

    package_docs = list(home.rglob("package/manifest.json"))
    if len(package_docs) != 1:
        raise RuntimeError(f"expected one model package, got {len(package_docs)}")
    package = package_docs[0].parent
    manifest_failures = verify_manifest(package)
    if manifest_failures:
        raise RuntimeError(f"package manifest failed: {manifest_failures}")
    experiment_root = next(home.glob("experiments/EXP-*"))
    output = experiment_root / "runs" / "xgboost" / "output"
    run_info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
    train_dir = experiment_root / "out_of_core_partitions" / "train"
    validation_dir = experiment_root / "out_of_core_partitions" / "validation"
    train = ParquetShardBatchSource(train_dir)
    validation = ParquetShardBatchSource(validation_dir)
    config = json.loads((package / "config" / "config.json").read_text())
    state = json.loads(
        (package / "metadata" / "incremental-preprocessing.json").read_text()
    )
    spec = PreprocessingSpec.model_validate(config["preprocessing"])
    preprocessor = IncrementalPreprocessor.from_state_document(spec, state)
    columns = [*spec.included_columns, spec.target]
    train_batches = list(train.iter_batches(2048, columns=columns))
    validation_batches = list(validation.iter_batches(2048, columns=columns))
    x_train = np.concatenate(
        [
            preprocessor.transform(batch.select(spec.included_columns).to_pandas())
            for batch in train_batches
        ]
    )
    y_train = np.concatenate(
        [
            _target_values(batch, spec.target, config["problem"]["classes"], task)
            for batch in train_batches
        ]
    )
    x_validation = np.concatenate(
        [
            preprocessor.transform(batch.select(spec.included_columns).to_pandas())
            for batch in validation_batches
        ]
    )
    y_validation = np.concatenate(
        [
            _target_values(batch, spec.target, config["problem"]["classes"], task)
            for batch in validation_batches
        ]
    )
    evidence = run_info["xgboost_external_memory"]
    reference = xgb.train(
        evidence["model_params"],
        xgb.DMatrix(x_train, label=y_train, nthread=1),
        num_boost_round=evidence["num_boost_round"],
        verbose_eval=False,
    )
    external = xgb.Booster()
    external.load_model(package / "model" / "model.ubj")
    ext_scores = external.predict(xgb.DMatrix(x_validation, nthread=1))
    ref_scores = reference.predict(xgb.DMatrix(x_validation, nthread=1))
    max_abs_difference = float(np.max(np.abs(ext_scores - ref_scores)))
    if not np.allclose(
        ext_scores, ref_scores, rtol=PREDICTION_RTOL, atol=PREDICTION_ATOL
    ):
        raise RuntimeError(
            "XGBoost external-memory and in-memory predictions exceeded "
            f"predeclared tolerance: {max_abs_difference}"
        )
    positive_index = (
        config["problem"]["classes"].index(
            config["problem"].get("positive_class") or config["problem"]["classes"][-1]
        )
        if task == "binary_classification"
        else 1
    )
    external_metrics = _validation_metrics(
        task, y_validation, ext_scores, positive_index=positive_index
    )
    reference_metrics = _validation_metrics(
        task, y_validation, ref_scores, positive_index=positive_index
    )

    replay_root = root / f"replay-{task}"
    replay_root.mkdir()
    train_copy = replay_root / "train"
    validation_copy = replay_root / "validation"
    shutil.copytree(train_dir, train_copy)
    shutil.copytree(validation_dir, validation_copy)
    manifest = json.loads((train_copy / "manifest.json").read_text())
    replay_env = {key: val for key, val in os.environ.items() if key != "GLASSBOX_HOME"}
    replay_started = time.perf_counter()
    replay = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "training.py"),
            "--data",
            str(source),
            "--out",
            str(replay_root / "output"),
            "--threads",
            "1",
            "--skip-hash-check",
            "--runner-hash-verified",
            "--train-shards",
            str(train_copy),
            "--validation-shards",
            str(validation_copy),
            "--split-identity",
            manifest["split_identity"],
            "--partition-identity",
            run_info["partition_identity"],
            "--plan-identity",
            plan.approval.executable_hash,
        ],
        cwd=replay_root,
        env=replay_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    if replay.returncode:
        raise RuntimeError(replay.stderr)
    replay_seconds = time.perf_counter() - replay_started
    replay_state = json.loads(
        (replay_root / "output" / "incremental_preprocessing_state.json").read_text()
    )
    if replay_state["state_identity"] != state["state_identity"]:
        raise RuntimeError("isolated replay state identity differs")

    prediction_path = root / f"prediction-{task}.parquet"
    prediction_started = time.perf_counter()
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(source),
            "--model",
            str(package / "model" / "model.ubj"),
            "--output",
            str(prediction_path),
            "--chunk-rows",
            "1024",
        ],
        cwd=root,
        env=replay_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    if prediction.returncode:
        raise RuntimeError(prediction.stderr)
    package_bytes = sum(
        path.stat().st_size for path in package.rglob("*") if path.is_file()
    )
    return {
        "task": task,
        "rows": rows,
        "train_rows": train.row_count,
        "validation_rows": validation.row_count,
        "dataset_fingerprint": train.manifest.dataset_fingerprint,
        "split_identity": train.manifest.split_identity,
        "train_partition_identity": train.partition_identity,
        "validation_partition_identity": validation.partition_identity,
        "xgboost_version": xgb.__version__,
        "cli_run_seconds": cli_run_seconds,
        "stage_seconds": run_info["seconds"],
        "resource_estimate_bytes": evidence["resource_estimate_bytes"],
        "estimated_cache_bytes": evidence["cache_bytes_estimated"],
        "observed_cache_bytes": evidence["cache_bytes_actual"],
        "cache_cleanup": evidence["cache_cleanup"],
        "feature_count": len(evidence["feature_names"]),
        "num_boost_round": evidence["num_boost_round"],
        "validation_metrics": external_metrics,
        "reference_metrics": reference_metrics,
        "max_prediction_abs_difference": max_abs_difference,
        "prediction_tolerance": {"rtol": PREDICTION_RTOL, "atol": PREDICTION_ATOL},
        "prediction_seconds": time.perf_counter() - prediction_started,
        "prediction_rows": pq.ParquetFile(prediction_path).metadata.num_rows,
        "isolated_replay_seconds": replay_seconds,
        "replay_state_identity_equal": True,
        "package_bytes": package_bytes,
        "manifest_verified": True,
    }


def _worker(rows: int) -> dict[str, Any]:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="glassbox-m4-xgboost-") as name:
        root = Path(name)
        results = {
            task: _cli_task(root, rows, task)
            for task in ("binary_classification", "regression")
        }
        workspace_bytes = sum(
            path.stat().st_size for path in root.rglob("*") if path.is_file()
        )
    return {
        "worker_seconds": time.perf_counter() - started,
        "workspace_bytes_before_cleanup": workspace_bytes,
        "tasks": results,
    }


def _git(*args: str) -> str:
    process = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return process.stdout.strip() if process.returncode == 0 else "unknown"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--rows", type=int, default=10_000)
    args = parser.parse_args()
    if args.rows < 600:
        raise SystemExit("--rows must be at least 600 for stratified partitions")
    if args.worker:
        print(json.dumps(_worker(args.rows), sort_keys=True))
        return
    measured = measure_subprocess(
        [
            sys.executable,
            "-m",
            "benchmarks.out_of_core_xgboost",
            "--worker",
            "--rows",
            str(args.rows),
        ],
        cwd=ROOT,
    )
    if measured.exit_code:
        raise RuntimeError(measured.stderr_tail or measured.stdout_tail)
    worker = json.loads(measured.stdout_tail.strip().splitlines()[-1])
    print(
        json.dumps(
            {
                "commit": _git("rev-parse", "HEAD"),
                "dirty": bool(_git("status", "--porcelain")),
                "platform": platform.platform(),
                "python": sys.version,
                "seed": SEED,
                "resource_budget_gb": 2,
                "threads": 1,
                "process_tree_wall_seconds": measured.wall_seconds,
                "peak_process_tree_rss_mb": measured.peak_rss_mb,
                "windows_aggregate_peak_working_set_mb": measured.peak_rss_mb_os,
                "worker": worker,
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
