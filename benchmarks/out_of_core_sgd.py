"""Bounded CLI lifecycle and ordered ``partial_fit`` reference benchmark."""

from __future__ import annotations

import argparse
import gc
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
from sklearn.linear_model import (  # type: ignore[import-untyped]
    SGDClassifier,
    SGDRegressor,
)

from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]
SEED = 512
ROWS = 10_000


def _cli_run(root: Path, task: str) -> dict[str, Any]:
    from typer.testing import CliRunner

    from glassbox.artifacts.package import verify_manifest
    from glassbox.cli.main import app

    rng = np.random.default_rng(SEED)
    signal = rng.normal(size=ROWS)
    second = rng.normal(size=ROWS)
    if task == "classification":
        target: np.ndarray[Any, Any] = (signal + 0.6 * second > 0).astype(np.int8)
        model_name = "sgd_classifier"
    else:
        target = 1.7 * signal - 0.4 * second + rng.normal(scale=0.15, size=ROWS)
        model_name = "sgd_regressor"
    source = root / f"{task}-raw.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal, "second": second, "target": target}),
            preserve_index=False,
        ),
        source,
        row_group_size=2_048,
    )
    del signal, second, target
    gc.collect()

    home = root / f"home-{task}"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "20",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
    }
    runner = CliRunner()
    registered = runner.invoke(app, ["ingest", str(source)], env=environment)
    if registered.exit_code != 0:
        raise RuntimeError(registered.output + str(registered.exception))
    dataset_hash = str(json.loads(registered.stdout)["dataset_hash"])
    plan_path = root / f"{task}-plan.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--model",
            model_name,
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "20",
            "--seed",
            str(SEED),
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=environment,
    )
    if planned.exit_code != 0:
        raise RuntimeError(planned.output + str(planned.exception))
    for command in (
        ["plan-validate", str(plan_path)],
        ["plan-approve", str(plan_path)],
    ):
        result = runner.invoke(app, command, env=environment)
        if result.exit_code != 0:
            raise RuntimeError(result.output + str(result.exception))
    started = time.perf_counter()
    executed = runner.invoke(
        app,
        ["run", "--plan", str(plan_path), "--yes", "--quiet"],
        env=environment,
    )
    if executed.exit_code != 0:
        raise RuntimeError(executed.output + str(executed.exception))
    cli_run_seconds = time.perf_counter() - started

    package_paths = list(home.rglob("package/manifest.json"))
    candidates: list[Path] = []
    for manifest in package_paths:
        package = manifest.parent
        dataset_doc = json.loads(
            (package / "metadata" / "dataset.json").read_text(encoding="utf-8")
        )
        if dataset_doc.get("dataset_hash") == dataset_hash:
            candidates.append(package)
    if len(candidates) != 1:
        raise RuntimeError(f"expected one package for {task}, found {len(candidates)}")
    package = candidates[0]
    failures = verify_manifest(package)
    if failures:
        raise RuntimeError(f"package manifest failed: {failures}")
    experiment_dir = package.parent
    candidate_dir = experiment_dir / "runs" / model_name
    candidate_output = candidate_dir / "output"
    candidate_package = package
    package_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    if package_config["model"]["name"] != model_name:
        from glassbox.artifacts.package import build_package

        candidate_sources = {
            item.relative_to(candidate_dir).as_posix(): item.read_text(encoding="utf-8")
            for item in candidate_dir.rglob("*.py")
        }
        candidate_state = json.loads(
            (candidate_output / "incremental_preprocessing_state.json").read_text(
                encoding="utf-8"
            )
        )
        candidate_config_json = (candidate_dir / "config.json").read_text(
            encoding="utf-8"
        )
        candidate_config = json.loads(candidate_config_json)
        candidate_package = root / f"{task}-sgd-package"
        build_package(
            candidate_package,
            source_files=candidate_sources,
            config_json=candidate_config_json,
            model_dir=candidate_output / "model",
            metadata_files={
                "incremental-preprocessing.json": candidate_state,
                "plan.json": json.loads(
                    (package / "metadata" / "plan.json").read_text(encoding="utf-8")
                ),
                "dataset.json": json.loads(
                    (package / "metadata" / "dataset.json").read_text(encoding="utf-8")
                ),
                "model.json": {
                    "name": model_name,
                    "params": candidate_config["model"]["params"],
                    "task": candidate_config["problem"]["task"],
                },
                "features.json": json.loads(
                    (candidate_output / "features.json").read_text(encoding="utf-8")
                ),
            },
            comparison={},
            metrics=json.loads(
                (candidate_output / "metrics.json").read_text(encoding="utf-8")
            ),
            environment={"seed": SEED, "threads": 1},
            model_name=model_name,
        )
    run_info = json.loads(
        (candidate_output / "run_info.json").read_text(encoding="utf-8")
    )
    train_shards = experiment_dir / "out_of_core_partitions" / "train"
    validation_shards = experiment_dir / "out_of_core_partitions" / "validation"
    train_manifest = json.loads(
        (train_shards / "manifest.json").read_text(encoding="utf-8")
    )
    split_identity = train_manifest["split_identity"]
    plan_identity = json.loads(
        (candidate_package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )["plan_identity"]
    validation_metrics = json.loads(
        (candidate_package / "metrics.json").read_text(encoding="utf-8")
    )["validation"]
    if verify_manifest(candidate_package):
        raise RuntimeError("incremental candidate package manifest failed")

    prediction_path = root / f"{task}-predictions.parquet"
    predict_env = dict(os.environ)
    predict_env.pop("GLASSBOX_HOME", None)
    prediction_started = time.perf_counter()
    prediction = subprocess.run(
        [
            sys.executable,
            str(candidate_package / "source" / "predict.py"),
            "--input",
            str(source),
            "--model",
            str(candidate_package / "model" / "model.joblib"),
            "--output",
            str(prediction_path),
            "--chunk-rows",
            "512",
        ],
        cwd=root,
        env=predict_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if prediction.returncode != 0:
        raise RuntimeError(prediction.stderr)
    prediction_seconds = time.perf_counter() - prediction_started
    prediction_rows = pq.ParquetFile(prediction_path).metadata.num_rows
    if prediction_rows != ROWS:
        raise RuntimeError("raw-input prediction row count changed")

    # Replay only the generated package sources and copied shard inputs. The
    # child receives no Glassbox home and cannot consult the experiment store.
    isolated = root / f"isolated-{task}"
    isolated.mkdir()
    isolated_train = isolated / "train"
    isolated_validation = isolated / "validation"
    shutil.copytree(train_shards, isolated_train)
    shutil.copytree(validation_shards, isolated_validation)
    replay_output = isolated / "output"
    replay_started = time.perf_counter()
    replay = subprocess.run(
        [
            sys.executable,
            str(candidate_package / "source" / "training.py"),
            "--data",
            str(source),
            "--out",
            str(replay_output),
            "--threads",
            "1",
            "--skip-hash-check",
            "--runner-hash-verified",
            "--train-shards",
            str(isolated_train),
            "--validation-shards",
            str(isolated_validation),
            "--split-identity",
            split_identity,
            "--partition-identity",
            run_info["partition_identity"],
            "--plan-identity",
            plan_identity,
        ],
        cwd=isolated,
        env=predict_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if replay.returncode != 0:
        raise RuntimeError(replay.stderr)
    replay_seconds = time.perf_counter() - replay_started
    replay_metrics = json.loads(
        (replay_output / "metrics.json").read_text(encoding="utf-8")
    )["validation"]
    replay_state = json.loads(
        (replay_output / "incremental_preprocessing_state.json").read_text(
            encoding="utf-8"
        )
    )
    original_state = json.loads(
        (candidate_package / "metadata" / "incremental-preprocessing.json").read_text(
            encoding="utf-8"
        )
    )
    if replay_metrics != validation_metrics:
        raise RuntimeError("isolated replay validation metrics differ")
    if replay_state["state_identity"] != original_state["state_identity"]:
        raise RuntimeError("isolated replay fitted state identity differs")

    reference = _in_memory_reference(
        candidate_package, train_shards, validation_shards, task
    )
    model_bytes = sum(
        item.stat().st_size for item in candidate_package.rglob("*") if item.is_file()
    )
    return {
        "task": task,
        "dataset_fingerprint": dataset_hash,
        "split_identity": split_identity,
        "rows": ROWS,
        "feature_count": len(run_info["incremental_training"]["feature_names"]),
        "train_rows": train_manifest["row_count"],
        "batch_rows": run_info["incremental_training"]["batch_rows"],
        "epochs": run_info["incremental_training"]["epochs"],
        "updates": run_info["incremental_training"]["updates"],
        "fit_seconds": run_info["seconds"]["fit_model"],
        "preprocessing_fit_seconds": run_info["seconds"]["fit_preprocessor"],
        "cli_training_seconds": cli_run_seconds,
        "validation_metrics": validation_metrics,
        "reference": reference,
        "prediction_seconds": prediction_seconds,
        "prediction_rows": prediction_rows,
        "isolated_replay_seconds": replay_seconds,
        "package_bytes": model_bytes,
        "manifest_verified": True,
        "state_replay_equal": True,
    }


def _in_memory_reference(
    package: Path, train_shards: Path, validation_shards: Path, task: str
) -> dict[str, Any]:
    import joblib  # type: ignore[import-untyped]

    from glassbox.engine.batches import ParquetShardBatchSource
    from glassbox.modeling.evaluation import compute_metrics, tune_threshold
    from glassbox.modeling.incremental import IncrementalPreprocessor
    from glassbox.modeling.incremental_config import IncrementalTrainingConfig
    from glassbox.modeling.preprocessing.spec import PreprocessingSpec

    config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    state_doc = json.loads(
        (package / "metadata" / "incremental-preprocessing.json").read_text(
            encoding="utf-8"
        )
    )
    preprocessing = PreprocessingSpec.model_validate(config["preprocessing"])
    preprocessor = IncrementalPreprocessor.from_state_document(preprocessing, state_doc)
    settings = IncrementalTrainingConfig.model_validate(config["incremental_training"])
    batch_rows = settings.batch_rows
    train_source = ParquetShardBatchSource(train_shards)
    validation_source = ParquetShardBatchSource(validation_shards)
    columns = [*preprocessing.included_columns, preprocessing.target]
    train_batches = list(train_source.iter_batches(batch_rows, columns=columns))
    valid_batches = list(validation_source.iter_batches(batch_rows, columns=columns))
    train_batch_sizes = [batch.num_rows for batch in train_batches]
    train_frame = pd.concat(
        [batch.to_pandas() for batch in train_batches], ignore_index=True
    )
    valid_frame = pd.concat(
        [batch.to_pandas() for batch in valid_batches], ignore_index=True
    )
    names = list(preprocessing.included_columns)
    x_train = preprocessor.transform(train_frame.loc[:, names])
    x_valid = preprocessor.transform(valid_frame.loc[:, names])
    if task == "classification":
        classes = config["problem"]["classes"]
        mapping = {label: index for index, label in enumerate(classes)}
        y_train = np.asarray(
            [mapping[str(value)] for value in train_frame["target"]], dtype=np.int64
        )
        y_valid: np.ndarray[Any, Any] = np.asarray(
            [mapping[str(value)] for value in valid_frame["target"]], dtype=np.int64
        )
        estimator: Any = SGDClassifier(
            loss="log_loss",
            alpha=settings.alpha,
            penalty=settings.penalty,
            learning_rate=settings.learning_rate,
            eta0=settings.eta0,
            power_t=settings.power_t,
            random_state=int(config["seed"]),
            shuffle=False,
            n_jobs=1,
        )
    else:
        y_train = train_frame["target"].to_numpy(dtype=np.float64)
        y_valid = valid_frame["target"].to_numpy(dtype=np.float64)
        estimator = SGDRegressor(
            loss="squared_error",
            alpha=settings.alpha,
            penalty=settings.penalty,
            learning_rate=settings.learning_rate,
            eta0=settings.eta0,
            power_t=settings.power_t,
            random_state=int(config["seed"]),
            shuffle=False,
        )
    offset = 0
    x_train_batches: list[np.ndarray[Any, Any]] = []
    for batch_size in train_batch_sizes:
        x_train_batches.append(x_train[offset : offset + batch_size])
        offset += batch_size
    if offset != len(y_train):
        raise RuntimeError("in-memory reference training rows differ from shards")
    first_update = True
    for _ in range(settings.epochs):
        offset = 0
        for batch_size, x_batch in zip(train_batch_sizes, x_train_batches, strict=True):
            end = offset + batch_size
            if task == "classification" and first_update:
                estimator.partial_fit(
                    x_batch, y_train[offset:end], classes=np.array([0, 1])
                )
            else:
                estimator.partial_fit(x_batch, y_train[offset:end])
            first_update = False
            offset = end
    packaged_estimator = joblib.load(package / "model" / "model.joblib")
    coefficient_difference = float(
        np.max(np.abs(estimator.coef_ - packaged_estimator.coef_))
    )
    intercept_difference = float(
        np.max(np.abs(estimator.intercept_ - packaged_estimator.intercept_))
    )
    if coefficient_difference > 1e-10 or intercept_difference > 1e-10:
        raise RuntimeError("in-memory ordered partial_fit coefficient mismatch")
    reference_predictions = estimator.predict(x_valid)
    packaged_predictions = packaged_estimator.predict(x_valid)
    prediction_difference = float(
        np.max(np.abs(reference_predictions - packaged_predictions))
    )
    if prediction_difference > 1e-10:
        raise RuntimeError("in-memory ordered partial_fit predictions differ")
    probability_difference: float | None = None
    if task == "classification":
        classes = config["problem"]["classes"]
        positive_label = config["problem"].get("positive_class") or classes[-1]
        positive_index = classes.index(positive_label)
        scores = estimator.predict_proba(x_valid)[:, positive_index]
        packaged_scores = packaged_estimator.predict_proba(x_valid)[:, positive_index]
        probability_difference = float(np.max(np.abs(scores - packaged_scores)))
        if probability_difference > 1e-10:
            raise RuntimeError("in-memory ordered partial_fit probabilities differ")
        positive_targets = (y_valid == positive_index).astype(np.int64)
        threshold = tune_threshold(positive_targets, scores)
        predictions = np.where(scores >= threshold, positive_index, 1 - positive_index)
        reference_metrics = compute_metrics(
            "binary_classification",
            y_valid,
            predictions,
            estimator.predict_proba(x_valid),
            positive_class=positive_index,
            threshold=threshold,
        )
        clipped_scores = np.clip(
            scores, np.finfo(np.float64).eps, 1.0 - np.finfo(np.float64).eps
        )
        reference_metrics["log_loss"] = float(
            np.mean(
                -positive_targets * np.log(clipped_scores)
                - (1 - positive_targets) * np.log1p(-clipped_scores)
            )
        )
    else:
        predictions = estimator.predict(x_valid)
        reference_metrics = compute_metrics("regression", y_valid, predictions)
    packaged_metrics = json.loads(
        (package / "metrics.json").read_text(encoding="utf-8")
    )["validation"]
    metric_differences = {
        name: float(reference_metrics[name]) - float(packaged_metrics[name])
        for name, value in reference_metrics.items()
        if name in packaged_metrics
        and isinstance(value, (int, float))
        and isinstance(packaged_metrics[name], (int, float))
    }
    for name, difference in metric_differences.items():
        expected = float(packaged_metrics[name])
        if abs(difference) > 1e-12 + 1e-10 * abs(expected):
            raise RuntimeError(
                f"in-memory validation metric {name} exceeds frozen tolerance"
            )
    return {
        "max_coefficient_abs_difference": coefficient_difference,
        "max_intercept_abs_difference": intercept_difference,
        "max_prediction_abs_difference": prediction_difference,
        "max_probability_abs_difference": probability_difference,
        "validation_metric_differences": metric_differences,
        "reference_rows_materialized": len(train_frame) + len(valid_frame),
        "train_batch_sizes": train_batch_sizes,
        "comparison_scope": (
            "in-memory train and validation materialization with the same exact "
            "shard batch boundaries and ordered partial_fit schedule"
        ),
    }


def _worker(root: Path, rows: int) -> dict[str, Any]:
    global ROWS
    ROWS = rows
    result: dict[str, Any] = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="glassbox-m4-sgd-") as name:
        root = Path(name)
        for task in ("classification", "regression"):
            result[task] = _cli_run(root, task)
        result["temporary_disk_bytes"] = sum(
            path.stat().st_size for path in root.rglob("*") if path.is_file()
        )
    result["workflow_seconds"] = time.perf_counter() - started
    return result


def _git(*args: str) -> str:
    process = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return process.stdout.strip() if process.returncode == 0 else "unknown"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--rows", type=int, default=ROWS)
    args = parser.parse_args()
    if args.rows < 600:
        raise SystemExit("--rows must be at least 600 for stratified splits")
    if args.worker:
        print(json.dumps(_worker(ROOT, args.rows), sort_keys=True))
        return
    measured = measure_subprocess(
        [
            sys.executable,
            "-m",
            "benchmarks.out_of_core_sgd",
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
                "memory_accounting": measured.as_dict(),
                "worker": worker,
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
