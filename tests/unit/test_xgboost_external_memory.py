"""Approved XGBoost CPU external-memory workflow tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.engine.batches import ParquetShardBatchSource
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.incremental import (
    IncrementalPreprocessor,
    _target_values,
)
from glassbox.modeling.incremental_config import XGBoostExternalMemoryConfig
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.xgboost_external_memory import (
    xgboost_external_memory_estimate,
)
from glassbox.plans import load_plan


@pytest.fixture
def xgb_backend() -> tuple[Any, Any]:
    pytest.importorskip("xgboost")
    import importlib

    return (
        importlib.import_module("xgboost"),
        importlib.import_module("glassbox.modeling.xgboost_external_memory"),
    )


@pytest.mark.parametrize("task", ["binary_classification", "regression"])
def test_approved_xgboost_external_memory_generated_lifecycle(
    tmp_path: Path, task: str, xgb_backend: tuple[Any, Any]
) -> None:
    xgb, backend = xgb_backend
    ShardDataIter = backend.ShardDataIter
    _validation_metrics = backend._validation_metrics
    seed = 512
    rng = np.random.default_rng(seed)
    rows = 720
    first = rng.normal(size=rows)
    second = rng.normal(size=rows)
    first[::23] = np.nan
    if task == "binary_classification":
        target = ((np.nan_to_num(first) + 0.6 * second) > 0).astype(np.int8)
    else:
        target = np.nan_to_num(first) + 0.6 * second + rng.normal(0, 0.05, rows)
    input_path = tmp_path / f"xgb-{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"first": first, "second": second, "target": target}),
            preserve_index=False,
        ),
        input_path,
        row_group_size=64,
    )
    # Keep Glassbox's identity-qualified internal plan paths below Windows
    # MAX_PATH even when pytest uses its default deeply nested temp directory.
    home = tmp_path / "h"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(input_path)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / f"approved-{task}.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--model",
            "xgboost",
            "--training-mode",
            "auto",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "10",
            "--seed",
            str(seed),
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    draft = load_plan(plan_path)
    config = draft.configurations["xgboost"]
    assert draft.approval.status == "pending"
    assert config.training_mode == "OUT_OF_CORE"
    assert config.training_mode_decision is not None
    assert config.training_mode_decision.requested_mode == "auto"
    assert config.training_mode_decision.resolved_mode == "OUT_OF_CORE"
    assert config.xgboost_external_memory is not None
    assert config.model.params["tree_method"] == "hist"
    assert config.model.early_stopping["enabled"] is False
    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output + str(validated.exception)
    approved = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    approved_plan = load_plan(plan_path)
    settings = config.xgboost_external_memory
    assert settings is not None
    feature_count = len(config.preprocessing.included_columns) + len(
        config.preprocessing.missing_indicator_columns
    )
    estimate = xgboost_external_memory_estimate(
        train_rows=int(config.sample_rows or 0),
        validation_rows=144,
        feature_count=feature_count,
        batch_rows=settings.batch_rows,
        threads=config.budget.threads,
        source_row_bytes=27,
        settings=settings,
        classification=task == "binary_classification",
        memory_gb=config.budget.memory_gb,
    )["estimated_peak_bytes"]
    required_with_test_reserve = estimate + 512 * 1024**2
    available = int(psutil.virtual_memory().available)
    if available < required_with_test_reserve:
        pytest.skip(
            "host-memory precondition unavailable for XGBoost lifecycle: "
            f"need {required_with_test_reserve / 1024**3:.2f} GiB available "
            f"including fixed test reserve; observed {available / 1024**3:.2f} GiB"
        )
    executed = runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert executed.exit_code == 0, executed.output + str(executed.exception)

    packages = list(home.rglob("package/manifest.json"))
    assert len(packages) == 1
    package = packages[0].parent
    assert verify_manifest(package) == []
    tampered_package = tmp_path / f"tampered-{task}"
    shutil.copytree(package, tampered_package)
    with (tampered_package / "model" / "model.ubj").open("ab") as stream:
        stream.write(b"corruption")
    assert "model/model.ubj" in verify_manifest(tampered_package)
    assert (package / "model" / "model.ubj").is_file()
    assert not (package / "model" / "model.joblib").exists()
    assert (
        package / "source" / "glassbox" / "modeling" / "xgboost_external_memory.py"
    ).is_file()
    assert "xgboost==3.1.1" in (package / "requirements.txt").read_text()
    assert (
        json.loads((package / "environment.json").read_text())["packages"]["xgboost"]
        == xgb.__version__
    )

    experiment_root = next(home.glob("experiments/EXP-*"))
    train_source = ParquetShardBatchSource(
        experiment_root / "out_of_core_partitions" / "train"
    )
    corrupted_shards = tmp_path / f"corrupted-shards-{task}"
    shutil.copytree(train_source.root, corrupted_shards)
    with (corrupted_shards / "part-000000.parquet").open("ab") as stream:
        stream.write(b"corruption")
    with pytest.raises(ValueError, match="integrity check failed"):
        ParquetShardBatchSource(corrupted_shards)
    validation_source = ParquetShardBatchSource(
        experiment_root / "out_of_core_partitions" / "validation"
    )
    run_info = json.loads(
        (experiment_root / "runs" / "xgboost" / "output" / "run_info.json").read_text()
    )
    evidence = run_info["xgboost_external_memory"]
    assert evidence["plan_identity"] == approved_plan.approval.executable_hash
    assert evidence["cache_cleanup"] is True
    assert evidence["cache_bytes_actual"] > 0
    assert (
        evidence["cache_bytes_actual"]
        <= config.xgboost_external_memory.max_cache_mb * 2**20
    )
    assert evidence["model_params"]["nthread"] == 1
    assert evidence["model_params"]["tree_method"] == "hist"
    assert (
        run_info["train_source_partition_identity"] == train_source.partition_identity
    )
    assert (
        run_info["validation_source_partition_identity"]
        == validation_source.partition_identity
    )
    assert not list((experiment_root / "runs" / "xgboost").glob("glassbox-xgb-*"))

    state_path = package / "metadata" / "incremental-preprocessing.json"
    state = json.loads(state_path.read_text())
    spec = PreprocessingSpec.model_validate(
        json.loads((package / "config" / "config.json").read_text())["preprocessing"]
    )
    preprocessor = IncrementalPreprocessor.from_state_document(spec, state)
    assert state["training_rows"] == train_source.row_count
    assert state["training_partition_identity"] == train_source.partition_identity
    assert state["plan_identity"] == approved_plan.approval.executable_hash
    with tempfile.TemporaryDirectory(prefix="xgb-iter-") as cache_dir:
        data_iter = ShardDataIter(
            train_source,
            preprocessor,
            features=list(spec.included_columns),
            target=spec.target,
            classes=config.problem.classes,
            task=task,
            batch_rows=128,
            cache_prefix=Path(cache_dir) / "iterator-cache",
        )

        def consume(iterator: ShardDataIter) -> tuple[np.ndarray, np.ndarray]:
            matrices: list[np.ndarray] = []
            labels: list[np.ndarray] = []

            def capture(*, data: np.ndarray, label: np.ndarray) -> None:
                matrices.append(data.copy())
                labels.append(label.copy())

            while iterator.next(capture):
                pass
            return np.concatenate(matrices), np.concatenate(labels)

        first_pass = consume(data_iter)
        data_iter.reset()
        second_pass = consume(data_iter)
        np.testing.assert_array_equal(first_pass[0], second_pass[0])
        np.testing.assert_array_equal(first_pass[1], second_pass[1])
        assert len(first_pass[1]) == train_source.row_count
    columns = [*spec.included_columns, "target"]
    train_batches = list(train_source.iter_batches(256, columns=columns))
    valid_batches = list(validation_source.iter_batches(256, columns=columns))
    X_train = np.concatenate(
        [
            preprocessor.transform(batch.select(spec.included_columns).to_pandas())
            for batch in train_batches
        ]
    )
    y_train = np.concatenate(
        [
            _target_values(batch, "target", config.problem.classes, task)
            for batch in train_batches
        ]
    )
    X_valid = np.concatenate(
        [
            preprocessor.transform(batch.select(spec.included_columns).to_pandas())
            for batch in valid_batches
        ]
    )
    raw_first = np.concatenate(
        [
            batch.column(batch.schema.get_field_index("first")).to_numpy(
                zero_copy_only=False
            )
            for batch in train_source.iter_batches(256, columns=["first"])
        ]
    )
    assert state["means"]["first"] == pytest.approx(
        float(np.nanmean(raw_first)), rel=1e-12, abs=1e-12
    )
    y_valid = np.concatenate(
        [
            _target_values(batch, "target", config.problem.classes, task)
            for batch in valid_batches
        ]
    )
    reference_matrix = xgb.DMatrix(X_train, label=y_train, nthread=1)
    reference = xgb.train(
        evidence["model_params"],
        reference_matrix,
        num_boost_round=evidence["num_boost_round"],
        verbose_eval=False,
    )
    external = xgb.Booster()
    external.load_model(package / "model" / "model.ubj")
    # Predeclared tolerance allows small differences in external vs in-memory
    # histogram page construction; no tolerance change is made after observing.
    np.testing.assert_allclose(
        external.predict(xgb.DMatrix(X_valid, nthread=1)),
        reference.predict(xgb.DMatrix(X_valid, nthread=1)),
        rtol=0.02,
        atol=0.06,
    )
    external_scores = external.predict(xgb.DMatrix(X_valid, nthread=1))
    reference_scores = reference.predict(xgb.DMatrix(X_valid, nthread=1))
    positive_index = (
        config.problem.classes.index(
            config.problem.positive_class or config.problem.classes[-1]
        )
        if task == "binary_classification"
        else 1
    )
    external_metrics = _validation_metrics(
        task, y_valid, external_scores, positive_index=positive_index
    )
    reference_metrics = _validation_metrics(
        task, y_valid, reference_scores, positive_index=positive_index
    )
    package_metrics = json.loads((package / "metrics.json").read_text())["validation"]
    for metric_name, reference_value in reference_metrics.items():
        assert external_metrics[metric_name] == pytest.approx(
            reference_value, rel=0.02, abs=0.06
        )
        assert package_metrics[metric_name] == pytest.approx(
            external_metrics[metric_name], rel=1e-7, abs=1e-7
        )

    prediction_input = tmp_path / f"raw-{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"first": first[:31], "second": second[:31]}),
            preserve_index=False,
        ),
        prediction_input,
    )
    prediction_output = tmp_path / f"predicted-{task}.parquet"
    predicted = runner.invoke(
        app,
        [
            "predict",
            str(package),
            "--input",
            str(prediction_input),
            "--output",
            str(prediction_output),
        ],
        env=env,
    )
    assert predicted.exit_code == 0, predicted.output + str(predicted.exception)
    assert pq.read_table(prediction_output).num_rows == 31
    replay_prediction = tmp_path / f"replay-prediction-{task}.parquet"
    isolated_predict_env = {
        key: value for key, value in os.environ.items() if key != "GLASSBOX_HOME"
    }
    isolated_predict = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(prediction_input),
            "--model",
            str(package / "model" / "model.ubj"),
            "--output",
            str(replay_prediction),
            "--chunk-rows",
            "16",
        ],
        cwd=tmp_path,
        env=isolated_predict_env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert isolated_predict.returncode == 0, isolated_predict.stderr
    cli_prediction_table = pq.read_table(prediction_output)
    isolated_prediction_table = pq.read_table(replay_prediction)
    assert cli_prediction_table.equals(isolated_prediction_table)

    # Isolated generated training replay: no Glassbox home and only copied
    # verified partitions are available to the child process.
    replay_dir = tmp_path / f"replay-{task}"
    replay_dir.mkdir()
    train_copy = replay_dir / "train"
    valid_copy = replay_dir / "validation"
    shutil.copytree(train_source.root, train_copy)
    shutil.copytree(validation_source.root, valid_copy)
    train_manifest = json.loads((train_copy / "manifest.json").read_text())
    valid_manifest = json.loads((valid_copy / "manifest.json").read_text())
    replay_env = {
        key: value for key, value in os.environ.items() if key != "GLASSBOX_HOME"
    }
    replay_output = replay_dir / "output"
    replay = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "training.py"),
            "--data",
            str(input_path),
            "--out",
            str(replay_output),
            "--threads",
            "1",
            "--skip-hash-check",
            "--runner-hash-verified",
            "--train-shards",
            str(train_copy),
            "--validation-shards",
            str(valid_copy),
            "--split-identity",
            train_manifest["split_identity"],
            "--partition-identity",
            valid_manifest["partition_identity"],
            "--plan-identity",
            approved_plan.approval.executable_hash,
        ],
        cwd=replay_dir,
        env=replay_env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert replay.returncode == 0, replay.stdout + replay.stderr
    replay_state = json.loads(
        (replay_output / "incremental_preprocessing_state.json").read_text()
    )
    assert replay_state["state_identity"] == state["state_identity"]
    replay_info = json.loads((replay_output / "run_info.json").read_text())
    assert (
        replay_info["xgboost_external_memory"]["model_params"]
        == evidence["model_params"]
    )
    replay_model = xgb.Booster()
    replay_model.load_model(replay_output / "model" / "model.ubj")
    np.testing.assert_allclose(
        replay_model.predict(xgb.DMatrix(X_valid, nthread=1)),
        external.predict(xgb.DMatrix(X_valid, nthread=1)),
        rtol=0,
        atol=1e-7,
    )


def test_xgboost_parameters_and_resource_admission_are_explicit(
    xgb_backend: tuple[Any, Any],
) -> None:
    _, backend = xgb_backend
    xgboost_external_memory_estimate = backend.xgboost_external_memory_estimate
    xgboost_parameters = backend.xgboost_parameters
    params, rounds = xgboost_parameters(
        ModelSpec(
            name="xgboost",
            params={"task": "regression", "tree_method": "hist", "max_depth": 4},
        ),
        task="regression",
        threads=1,
        seed=512,
    )
    assert params["objective"] == "reg:squarederror"
    assert params["device"] == "cpu"
    assert rounds == 100
    with pytest.raises(ValueError, match="unsupported XGBoost"):
        xgboost_parameters(
            ModelSpec(name="xgboost", params={"gpu_id": 0}),
            task="regression",
            threads=1,
            seed=512,
        )
    with pytest.raises(ValueError, match="max_depth"):
        xgboost_parameters(
            ModelSpec(name="xgboost", params={"max_depth": True}),
            task="regression",
            threads=1,
            seed=512,
        )
    with pytest.raises(ValueError, match="seed must be an integer"):
        xgboost_parameters(
            ModelSpec(name="xgboost", params={"seed": 512.0}),
            task="regression",
            threads=1,
            seed=512,
        )
    with pytest.raises(MemoryError, match="70% admission"):
        xgboost_external_memory_estimate(
            train_rows=10_000,
            validation_rows=500,
            feature_count=2,
            batch_rows=16,
            threads=1,
            source_row_bytes=24,
            settings=XGBoostExternalMemoryConfig(),
            classification=False,
            memory_gb=0.1,
        )
    with pytest.raises(OSError, match="scratch cap"):
        xgboost_external_memory_estimate(
            train_rows=1_000_000,
            validation_rows=10,
            feature_count=2,
            batch_rows=16,
            threads=1,
            source_row_bytes=24,
            settings=XGBoostExternalMemoryConfig(max_cache_mb=16),
            classification=False,
            memory_gb=100,
        )
