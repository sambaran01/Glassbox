"""Approved generated LightGBM Sequence workflow and portable prediction."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from tests.resource_requirements import require_lightgbm_sequence_test_memory
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.engine.batches import ParquetShardBatchSource
from glassbox.modeling.incremental import IncrementalPreprocessor, _target_values
from glassbox.modeling.lightgbm_sequence import lightgbm_sequence_memory_estimate
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.plans import load_plan
from glassbox.provenance.artifacts import verify_execution_event_file
from glassbox.provenance.models import ExecutionProvenanceManifest


@pytest.mark.parametrize("task", ["binary_classification", "regression"])
def test_approved_lightgbm_sequence_plan_runs_generated_training_and_prediction(
    tmp_path: Path, task: str
) -> None:
    # The planner itself requires about 1.2 GiB for the default native cache
    # settings, and this integration adds a 512 MiB runner reserve. Check that
    # prerequisite before asking the production planner to admit the plan.
    require_lightgbm_sequence_test_memory(
        train_rows=432, validation_rows=144, feature_count=3
    )
    rng = np.random.default_rng(27)
    rows = 720
    signal = rng.normal(size=rows)
    signal[::19] = np.nan
    secondary = rng.normal(size=rows)
    if task == "binary_classification":
        target = (np.nan_to_num(signal) + secondary * 0.4 > 0).astype(np.int8)
    else:
        target = np.nan_to_num(signal) + secondary * 0.4
    source = tmp_path / "registered-lightgbm-sequence.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal, "secondary": secondary, "target": target}),
            preserve_index=False,
        ),
        source,
        row_group_size=64,
    )
    home = tmp_path / "glassbox-home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_identity = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / "approved-lightgbm-sequence.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_identity[:12],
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
            "10",
            "--seed",
            "512",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    draft = load_plan(plan_path)
    assert draft.approval.status == "pending"
    config = draft.configurations["lightgbm"]
    assert config.training_mode == "OUT_OF_CORE"
    assert config.lightgbm_sequence is not None
    assert config.incremental_training is None
    assert config.model.params["n_estimators"] == 100
    assert config.model.early_stopping["enabled"] is False
    assert config.preprocessing.included_columns == ["signal", "secondary"]

    # This integration test exercises native Dataset construction and package
    # replay. Keep it deterministic under a shared host: if the host cannot
    # satisfy the production estimate plus a fixed test-runner reserve, skip
    # before generated work begins. Separate tests exercise real rejection;
    # production admission and configured budgets are unchanged.
    estimate = sum(
        lightgbm_sequence_memory_estimate(
            train_rows=int(config.sample_rows or 0),
            validation_rows=144,
            feature_count=len(config.preprocessing.included_columns)
            + len(config.preprocessing.missing_indicator_columns),
            target_row_bytes=16,
            settings=config.lightgbm_sequence,
        ).values()
    )
    required_with_test_reserve = estimate + 512 * 1024**2
    available = int(psutil.virtual_memory().available)
    if available < required_with_test_reserve:
        pytest.skip(
            "host-memory precondition unavailable for LightGBM lifecycle: "
            f"need {required_with_test_reserve / 1024**3:.2f} GiB available "
            f"including fixed test reserve; observed {available / 1024**3:.2f} GiB"
        )

    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output + str(validated.exception)
    approved = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    approved_plan = load_plan(plan_path)
    assert approved_plan.approval.status == "approved"
    executed = runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert executed.exit_code == 0, executed.output + str(executed.exception)

    manifests = list(home.rglob("package/manifest.json"))
    assert len(manifests) == 1
    package = manifests[0].parent
    assert verify_manifest(package) == []
    execution_manifest = ExecutionProvenanceManifest.model_validate_json(
        (package / "metadata" / "execution-provenance.json").read_bytes()
    )
    events = verify_execution_event_file(
        package / "metadata" / "pipeline-events.jsonl", execution_manifest
    )
    assert execution_manifest.generator_backend == "legacy-v1"
    assert any(
        event.event_type == "preprocessing_fit_completed"
        and event.fit_partition == "train"
        for event in events
    )
    assert any(
        event.event_type == "model_fit_completed"
        and event.operation_id == "model:lightgbm"
        for event in events
    )
    assert (
        package / "source" / "glassbox" / "modeling" / "lightgbm_sequence.py"
    ).is_file()
    model_evidence = json.loads(
        (package / "metadata" / "model.json").read_text(encoding="utf-8")
    )
    assert model_evidence["lightgbm_sequence"] == config.lightgbm_sequence.model_dump(
        mode="json"
    )
    environment = json.loads((package / "environment.json").read_text(encoding="utf-8"))
    assert environment["packages"]["lightgbm"] == lgb.__version__
    state = json.loads(
        (package / "metadata" / "incremental-preprocessing.json").read_text(
            encoding="utf-8"
        )
    )
    assert state["training_rows"] == config.sample_rows
    run_info_path = next(home.rglob("run_info.json"))
    run_info = json.loads(run_info_path.read_text(encoding="utf-8"))
    assert run_info["lightgbm_sequence"]["plan_identity"] == (
        approved_plan.approval.executable_hash
    )
    assert run_info["lightgbm_sequence"]["sequence_cache_peak_bytes"] <= (
        2 * config.lightgbm_sequence.sequence_cache_mb * 1024**2
    )
    assert run_info["lightgbm_sequence"]["model_params"]["num_threads"] == 1
    assert run_info["libraries"]["lightgbm"] == lgb.__version__
    assert run_info["seconds"]["sequence_initialization"] >= 0

    # Compare to ordinary in-memory LightGBM Dataset construction using exactly
    # the same fitted training-only transform state and ordered rows. This test
    # declares a strict prediction tolerance before observing the outputs.
    experiment_root = next(home.glob("experiments/EXP-*"))
    train_source = ParquetShardBatchSource(
        experiment_root / "out_of_core_partitions" / "train"
    )
    validation_source = ParquetShardBatchSource(
        experiment_root / "out_of_core_partitions" / "validation"
    )
    preprocessing = IncrementalPreprocessor.from_state_document(
        PreprocessingSpec.model_validate(
            json.loads((package / "config" / "config.json").read_text())[
                "preprocessing"
            ]
        ),
        state,
    )
    train_frames = [
        batch.to_pandas()
        for batch in train_source.iter_batches(
            128, columns=["signal", "secondary", "target"]
        )
    ]
    valid_frames = [
        batch.to_pandas()
        for batch in validation_source.iter_batches(
            128, columns=["signal", "secondary", "target"]
        )
    ]
    train_frame = pd.concat(train_frames, ignore_index=True)
    valid_frame = pd.concat(valid_frames, ignore_index=True)
    X_train = preprocessing.transform(train_frame)
    X_valid = preprocessing.transform(valid_frame)
    y_train = np.concatenate(
        [
            _target_values(batch, "target", config.problem.classes, task)
            for batch in train_source.iter_batches(128, columns=["target"])
        ]
    )
    model_params = run_info["lightgbm_sequence"]["model_params"]
    reference_train = lgb.Dataset(
        np.asarray(X_train, dtype=np.float64),
        label=y_train,
        feature_name=run_info["lightgbm_sequence"]["feature_names"],
        params=model_params,
    )
    reference = lgb.train(
        model_params,
        reference_train,
        num_boost_round=run_info["lightgbm_sequence"]["num_boost_round"],
    )
    sequence_model = __import__("joblib").load(package / "model" / "model.joblib")
    if task == "binary_classification":
        reference_predictions = reference.predict(X_valid)
        sequence_predictions = sequence_model.predict_proba(X_valid)[:, 1]
    else:
        reference_predictions = reference.predict(X_valid)
        sequence_predictions = sequence_model.predict(X_valid)
    np.testing.assert_allclose(
        sequence_predictions,
        reference_predictions,
        rtol=1e-8,
        atol=1e-8,
    )

    # Re-execute packaged training with copied shards and without the Glassbox
    # home in the child environment. Verify fitted state and prediction sample.
    isolated = tmp_path / "isolated-replay"
    isolated.mkdir()
    train_copy = isolated / "train-shards"
    validation_copy = isolated / "validation-shards"
    shutil.copytree(train_source.root, train_copy)
    shutil.copytree(validation_source.root, validation_copy)
    replay_output = isolated / "output"
    train_manifest = json.loads((train_copy / "manifest.json").read_text())
    validation_manifest = json.loads((validation_copy / "manifest.json").read_text())
    replay_env = {
        key: value for key, value in os.environ.items() if key != "GLASSBOX_HOME"
    }
    replay = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "training.py"),
            "--data",
            str(source),
            "--out",
            str(replay_output),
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
            str(validation_manifest["partition_identity"]),
            "--plan-identity",
            str(approved_plan.approval.executable_hash),
        ],
        cwd=isolated,
        env=replay_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    assert replay.returncode == 0, replay.stdout + replay.stderr
    replay_state = json.loads(
        (replay_output / "incremental_preprocessing_state.json").read_text()
    )
    assert replay_state["state_identity"] == state["state_identity"]
    replay_metrics = json.loads((replay_output / "metrics.json").read_text())[
        "validation"
    ]
    original_metrics = json.loads(
        (run_info_path.parent / "metrics.json").read_text(encoding="utf-8")
    )
    for metric in (
        "roc_auc",
        "average_precision",
        "log_loss",
        "accuracy",
        "rmse",
        "mae",
        "r2",
    ):
        if metric in replay_metrics and replay_metrics[metric] is not None:
            assert replay_metrics[metric] == pytest.approx(
                original_metrics["validation"][metric], abs=1e-12
            )

    package_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    assert package_config["model"]["name"] == "lightgbm"
    assert package_config["training_mode"] == "OUT_OF_CORE"
    prediction_input = tmp_path / "prediction.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal[:25], "secondary": secondary[:25]}),
            preserve_index=False,
        ),
        prediction_input,
    )
    prediction_output = tmp_path / "prediction-output.parquet"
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
    assert pq.read_table(prediction_output).num_rows == 25
    isolated_prediction = tmp_path / "isolated-prediction.parquet"
    isolated_env = {
        key: value for key, value in os.environ.items() if key != "GLASSBOX_HOME"
    }
    isolated_result = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(prediction_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(isolated_prediction),
            "--chunk-rows",
            "8",
        ],
        cwd=tmp_path,
        env=isolated_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert isolated_result.returncode == 0, (
        isolated_result.stdout + isolated_result.stderr
    )
    first_predictions = pq.read_table(prediction_output).to_pydict()
    replay_predictions = pq.read_table(isolated_prediction).to_pydict()
    assert first_predictions == replay_predictions
