"""Approved generated search lifecycles for supported OOC backends."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from tests.resource_requirements import (
    require_generated_training_test_memory,
    require_lightgbm_sequence_test_memory,
)
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import load_plan


@pytest.mark.parametrize(
    ("model_name", "task"),
    [
        ("sgd_classifier", "binary_classification"),
        ("sgd_regressor", "regression"),
        ("lightgbm", "binary_classification"),
        ("lightgbm", "regression"),
        ("xgboost", "binary_classification"),
        ("xgboost", "regression"),
    ],
)
def test_approved_ooc_search_runs_generated_trials_and_replays(
    tmp_path: Path, model_name: str, task: str
) -> None:
    if model_name == "lightgbm":
        pytest.importorskip("lightgbm")
        require_lightgbm_sequence_test_memory(
            train_rows=288, validation_rows=96, feature_count=1
        )
    else:
        # These workflows create a registered dataset, plan, generated
        # subprocesses, model package, and replay. Keep a separate test-runner
        # reserve above the planner's production estimate.
        require_generated_training_test_memory(
            purpose=f"{model_name} out-of-core search lifecycle"
        )
    if model_name == "xgboost":
        pytest.importorskip("xgboost")
    rng = np.random.default_rng(512)
    rows = 480
    signal = rng.normal(size=rows)
    target = (
        (signal + rng.normal(scale=0.4, size=rows) > 0).astype(np.int8)
        if task == "binary_classification"
        else signal + rng.normal(scale=0.4, size=rows)
    )
    source = tmp_path / f"{model_name}-{task}-search.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal, "target": target}),
            preserve_index=False,
        ),
        source,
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
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / f"{model_name}-{task}-search.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--model",
            model_name,
            "--training-mode",
            "out_of_core",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "10",
            "--seed",
            "512",
            "--search",
            "--search-max-candidates",
            "2",
            "--search-max-rounds",
            "2",
            "--search-reduction-factor",
            "2",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    plan = load_plan(plan_path)
    config = plan.configurations[model_name]
    assert config.training_mode == "OUT_OF_CORE"
    assert config.search.strategy == "successive_halving"
    assert config.search.max_candidates == 2
    assert config.search.out_of_core_parameter_space is not None
    decision = config.training_mode_decision
    assert decision is not None
    require_generated_training_test_memory(
        purpose=f"{model_name} generated search execution",
        estimated_peak_bytes=decision.estimated_out_of_core_peak_bytes,
    )
    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output + str(validated.exception)
    approved = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    plan = load_plan(plan_path)
    executed = runner.invoke(
        app,
        ["run", "--plan", str(plan_path), "--yes"],
        env=env,
    )
    assert executed.exit_code == 0, executed.output + str(executed.exception)

    packages = list(home.rglob("package/manifest.json"))
    assert len(packages) == 1
    package = packages[0].parent
    assert verify_manifest(package) == []
    assert (package / "source" / "search.py").is_file()
    search_plan = json.loads(
        (package / "source" / "search-plan.json").read_text(encoding="utf-8")
    )
    assert search_plan["search_spec"]["out_of_core_parameter_space"] is not None
    assert search_plan["out_of_core_sources"] is None
    search_results = json.loads(
        (package / "metadata" / "search-results.json").read_text(encoding="utf-8")
    )
    assert search_results["status"] == "succeeded"
    assert search_results["selected_candidate"].startswith("t")
    assert [item["round"] for item in search_results["rounds"]] == [0, 1]
    assert all(
        result["status"] == "succeeded"
        for round_result in search_results["rounds"]
        for result in round_result["candidates"].values()
        if round_result["round"] == 0
    )
    for round_result in search_results["rounds"]:
        for trial in round_result["candidates"].values():
            if trial["status"] != "succeeded":
                continue
            budget = trial["training_budget"]
            run_info = trial["run_info"]
            if model_name.startswith("sgd_"):
                assert run_info["incremental_training"]["epochs"] == budget["epochs"]
            else:
                info_key = (
                    "lightgbm_sequence"
                    if model_name == "lightgbm"
                    else "xgboost_external_memory"
                )
                assert (
                    run_info[info_key]["num_boost_round"] == budget["boosting_rounds"]
                )

    prediction_input = tmp_path / f"{model_name}-{task}-raw-input.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"signal": signal[:20]}), preserve_index=False
        ),
        prediction_input,
    )
    prediction_output = tmp_path / f"{model_name}-{task}-predictions.parquet"
    predicted = runner.invoke(
        app,
        [
            "predict",
            str(package),
            "--input",
            str(prediction_input),
            "--output",
            str(prediction_output),
            "--quiet",
        ],
        env=env,
    )
    assert predicted.exit_code == 0, predicted.output + str(predicted.exception)
    assert prediction_output.is_file()
    assert pq.read_table(prediction_output).num_rows == 20

    experiment_dir = package.parent
    train_shards = experiment_dir / "out_of_core_partitions" / "train"
    validation_shards = experiment_dir / "out_of_core_partitions" / "validation"
    data_path = home / "datasets" / dataset_hash / "data.parquet"
    replay_dir = tmp_path / f"{model_name}-{task}-isolated-search-replay"
    replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "search.py"),
            "--data",
            str(data_path),
            "--out",
            str(replay_dir),
            "--memory-gb",
            "2",
            "--time-minutes",
            "10",
            "--threads",
            "1",
            "--train-shards",
            str(train_shards),
            "--validation-shards",
            str(validation_shards),
        ],
        cwd=package,
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=600,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
    )
    assert replay.exit_code == 0, replay.stdout_tail + replay.stderr_tail
    replay_results = json.loads(
        (replay_dir / "search-results.json").read_text(encoding="utf-8")
    )
    assert replay_results["selected_candidate"] == search_results["selected_candidate"]
    assert replay_results["candidate_order"] == search_results["candidate_order"]
    for original_round, replay_round in zip(
        search_results["rounds"], replay_results["rounds"], strict=True
    ):
        assert replay_round["promoted"] == original_round["promoted"]
        for candidate_id, original in original_round["candidates"].items():
            replay_candidate = replay_round["candidates"][candidate_id]
            assert replay_candidate["status"] == original["status"]
            if original["status"] == "succeeded":
                metric_name = search_plan["metric"]
                assert replay_candidate["validation_metrics"][
                    metric_name
                ] == pytest.approx(
                    original["validation_metrics"][metric_name], abs=1e-10
                )

    reference_rounds: list[dict[str, object]] = []
    active = list(search_plan["candidate_order"])
    reference_output = tmp_path / f"{model_name}-{task}-sequential-reference"
    for rung in range(len(search_plan["fractions"])):
        reference_candidates: dict[str, dict[str, object]] = {}
        for candidate_id in active:
            stage = search_plan["candidates"][candidate_id]["stages"][rung]
            stage_source = package / "source" / stage["directory"]
            candidate_output = reference_output / f"rung_{rung}" / candidate_id
            reference = run_subprocess(
                [
                    sys.executable,
                    "-B",
                    str(stage_source / "training.py"),
                    "--data",
                    str(data_path),
                    "--out",
                    str(candidate_output),
                    "--threads",
                    "1",
                    "--skip-hash-check",
                    "--runner-hash-verified",
                    "--train-shards",
                    str(train_shards),
                    "--validation-shards",
                    str(validation_shards),
                    "--split-identity",
                    search_plan["split_identity"],
                    "--partition-identity",
                    search_plan["validation_partition_identity"],
                    "--plan-identity",
                    search_plan["plan_identity"],
                ],
                cwd=stage_source,
                env={"PYTHONDONTWRITEBYTECODE": "1"},
                timeout=600,
                budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
            )
            assert reference.exit_code == 0, (
                reference.stdout_tail + reference.stderr_tail
            )
            reference_metrics = json.loads(
                (candidate_output / "metrics.json").read_text(encoding="utf-8")
            )["validation"]
            reference_candidates[candidate_id] = {
                "validation_metrics": reference_metrics
            }
            recorded = search_results["rounds"][rung]["candidates"][candidate_id]
            assert reference_metrics[search_plan["metric"]] == pytest.approx(
                recorded["validation_metrics"][search_plan["metric"]], abs=1e-10
            )
        metric = search_plan["metric"]
        direction = search_plan["direction"]
        ranked = sorted(
            reference_candidates,
            key=lambda candidate_id: (
                -reference_candidates[candidate_id]["validation_metrics"][metric]
                if direction == "maximize"
                else reference_candidates[candidate_id]["validation_metrics"][metric],
                candidate_id,
            ),
        )
        promoted = (
            ranked[: max(1, math.ceil(len(ranked) / search_plan["reduction_factor"]))]
            if rung < len(search_plan["fractions"]) - 1
            else []
        )
        reference_rounds.append(
            {"candidates": reference_candidates, "promoted": promoted}
        )
        assert promoted == search_results["rounds"][rung]["promoted"]
        if promoted:
            active = promoted
    terminal_metrics = reference_rounds[-1]["candidates"]
    metric = search_plan["metric"]
    reference_winner = sorted(
        terminal_metrics,
        key=lambda candidate_id: (
            -terminal_metrics[candidate_id]["validation_metrics"][metric]
            if search_plan["direction"] == "maximize"
            else terminal_metrics[candidate_id]["validation_metrics"][metric],
            candidate_id,
        ),
    )[0]
    assert reference_winner == search_results["selected_candidate"]
