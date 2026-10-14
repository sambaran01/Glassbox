"""Public generated LightGBM Sequence lifecycle and bounded reference check."""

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

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]
SEED = 512


def _cli_task(root: Path, rows: int, task: str) -> dict[str, Any]:
    from typer.testing import CliRunner

    from glassbox.artifacts.package import verify_manifest
    from glassbox.cli.main import app
    from glassbox.engine.batches import ParquetShardBatchSource
    from glassbox.modeling.incremental import IncrementalPreprocessor, _target_values
    from glassbox.modeling.preprocessing.spec import PreprocessingSpec
    from glassbox.plans import load_plan

    rng = np.random.default_rng(SEED)
    signal = rng.normal(size=rows)
    secondary = rng.normal(size=rows)
    if task == "binary_classification":
        target = (signal + 0.5 * secondary > 0).astype(np.int8)
    else:
        target = 1.5 * signal - 0.3 * secondary + rng.normal(scale=0.2, size=rows)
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

    home = root / f"home-{task}"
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
    if result.exit_code != 0:
        raise RuntimeError(result.output + str(result.exception))
    dataset_hash = str(json.loads(result.stdout)["dataset_hash"])
    plan_path = root / f"{task}.yaml"
    result = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--model",
            "lightgbm",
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
    if result.exit_code != 0:
        raise RuntimeError(result.output + str(result.exception))
    for command in (
        ["plan-validate", str(plan_path)],
        ["plan-approve", str(plan_path)],
    ):
        result = runner.invoke(app, command, env=env)
        if result.exit_code != 0:
            raise RuntimeError(result.output + str(result.exception))
    plan = load_plan(plan_path)
    training_started = time.perf_counter()
    result = runner.invoke(
        app, ["run", "--plan", str(plan_path), "--yes", "--quiet"], env=env
    )
    if result.exit_code != 0:
        raise RuntimeError(result.output + str(result.exception))
    cli_training_seconds = time.perf_counter() - training_started

    packages = list(home.rglob("package/manifest.json"))
    if len(packages) != 1:
        raise RuntimeError(f"expected one package, got {len(packages)}")
    package = packages[0].parent
    failures = verify_manifest(package)
    if failures:
        raise RuntimeError(f"package manifest failed: {failures}")
    candidate_dir = package.parent / "runs" / "lightgbm" / "output"
    run_info = json.loads((candidate_dir / "run_info.json").read_text())
    train_dir = package.parent / "out_of_core_partitions" / "train"
    validation_dir = package.parent / "out_of_core_partitions" / "validation"
    train_source = ParquetShardBatchSource(train_dir)
    valid_source = ParquetShardBatchSource(validation_dir)

    # Small, deliberately in-memory reference: same approved fitted state,
    # ordered rows, parameters, seed and feature schema.
    config_payload = json.loads((package / "config" / "config.json").read_text())
    state = json.loads(
        (package / "metadata" / "incremental-preprocessing.json").read_text()
    )
    spec = PreprocessingSpec.model_validate(config_payload["preprocessing"])
    preprocessor = IncrementalPreprocessor.from_state_document(spec, state)
    columns = [*spec.included_columns, spec.target]
    train_frame = pd.concat(
        [b.to_pandas() for b in train_source.iter_batches(2048, columns=columns)],
        ignore_index=True,
    )
    valid_frame = pd.concat(
        [b.to_pandas() for b in valid_source.iter_batches(2048, columns=columns)],
        ignore_index=True,
    )
    x_train = preprocessor.transform(train_frame.loc[:, spec.included_columns])
    x_valid = preprocessor.transform(valid_frame.loc[:, spec.included_columns])
    problem = config_payload["problem"]
    y_train = np.concatenate(
        [
            _target_values(b, spec.target, problem["classes"], task)
            for b in train_source.iter_batches(2048, columns=[spec.target])
        ]
    )
    params = run_info["lightgbm_sequence"]["model_params"]
    reference_set = lgb.Dataset(
        np.asarray(x_train, dtype=np.float64),
        label=y_train,
        feature_name=run_info["lightgbm_sequence"]["feature_names"],
        params=params,
    )
    reference = lgb.train(
        params,
        reference_set,
        num_boost_round=run_info["lightgbm_sequence"]["num_boost_round"],
    )
    import joblib

    package_model = joblib.load(package / "model" / "model.joblib")
    actual = (
        package_model.predict_proba(x_valid)[:, 1]
        if task == "binary_classification"
        else package_model.predict(x_valid)
    )
    expected = reference.predict(x_valid)
    difference = float(np.max(np.abs(actual - expected)))
    if not np.allclose(actual, expected, rtol=1e-8, atol=1e-8):
        raise RuntimeError(f"in-memory prediction difference too large: {difference}")

    replay_root = root / f"replay-{task}"
    replay_root.mkdir()
    train_copy = replay_root / "train"
    validation_copy = replay_root / "validation"
    shutil.copytree(train_dir, train_copy)
    shutil.copytree(validation_dir, validation_copy)
    train_manifest = json.loads((train_copy / "manifest.json").read_text())
    replay_env = {
        key: value for key, value in os.environ.items() if key != "GLASSBOX_HOME"
    }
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
            str(train_manifest["split_identity"]),
            "--partition-identity",
            str(run_info["partition_identity"]),
            "--plan-identity",
            str(plan.approval.executable_hash),
        ],
        cwd=replay_root,
        env=replay_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    if replay.returncode != 0:
        raise RuntimeError(replay.stderr)
    replay_seconds = time.perf_counter() - replay_started
    replay_state = json.loads(
        (replay_root / "output" / "incremental_preprocessing_state.json").read_text()
    )
    if replay_state["state_identity"] != state["state_identity"]:
        raise RuntimeError("isolated replay fitted-state identity differs")

    prediction_path = root / f"prediction-{task}.parquet"
    prediction_started = time.perf_counter()
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(source),
            "--model",
            str(package / "model" / "model.joblib"),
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
    if prediction.returncode != 0:
        raise RuntimeError(prediction.stderr)
    prediction_seconds = time.perf_counter() - prediction_started
    package_bytes = sum(p.stat().st_size for p in package.rglob("*") if p.is_file())
    metrics = json.loads((candidate_dir / "metrics.json").read_text())["validation"]
    return {
        "task": task,
        "dataset_fingerprint": dataset_hash,
        "split_identity": train_source.manifest.split_identity,
        "train_partition_identity": train_source.partition_identity,
        "validation_partition_identity": valid_source.partition_identity,
        "rows": rows,
        "train_rows": train_source.row_count,
        "validation_rows": valid_source.row_count,
        "features": len(run_info["lightgbm_sequence"]["feature_names"]),
        "lightgbm_version": lgb.__version__,
        "cli_training_seconds": cli_training_seconds,
        "stage_seconds": run_info["seconds"],
        "sequence_cache_peak_bytes": run_info["lightgbm_sequence"][
            "sequence_cache_peak_bytes"
        ],
        "metrics": metrics,
        "in_memory_reference_max_prediction_abs_difference": difference,
        "in_memory_reference_tolerance": {"rtol": 1e-8, "atol": 1e-8},
        "package_bytes": package_bytes,
        "prediction_seconds": prediction_seconds,
        "prediction_rows": pq.ParquetFile(prediction_path).metadata.num_rows,
        "isolated_replay_seconds": replay_seconds,
        "replay_state_identity_equal": True,
        "manifest_verified": True,
    }


def _worker(rows: int) -> dict[str, Any]:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="glassbox-m4-lightgbm-") as name:
        root = Path(name)
        tasks = {
            task: _cli_task(root, rows, task)
            for task in ("binary_classification", "regression")
        }
        temporary_disk_bytes = sum(
            p.stat().st_size for p in root.rglob("*") if p.is_file()
        )
    return {
        "workflow_seconds": time.perf_counter() - started,
        "temporary_disk_bytes": temporary_disk_bytes,
        "tasks": tasks,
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
            "benchmarks.out_of_core_lightgbm",
            "--worker",
            "--rows",
            str(args.rows),
        ],
        cwd=ROOT,
    )
    if measured.exit_code != 0:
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
                "peak_process_tree_rss_mb_os": measured.peak_rss_mb_os,
                "worker": worker,
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
