"""Review, approval and generated execution integration for YAML plans."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
from glassbox.features.execution import (
    ExplicitFeatureSelection,
    FeatureEngineeringConfig,
)
from glassbox.features.specs import TransformOperation, TransformSpec
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import load_plan, plan_identity


@pytest.mark.slow
def test_plan_lifecycle_executes_exact_approved_configuration(tmp_path: Path) -> None:
    workflow_started = time.perf_counter()
    source = tmp_path / "plan-fixture.parquet"
    rng = np.random.default_rng(407)
    feature = rng.normal(size=5_000).astype(np.float32)
    target = (feature + rng.normal(scale=0.8, size=5_000) > 0).astype(np.int8)
    pq.write_table(
        pa.table(
            {
                "feature": feature,
                "category": pa.array(np.where(feature > 0, "high", "low")),
                "churn": target,
            }
        ),
        source,
    )
    home = tmp_path / "home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "15",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    eda_evidence = tmp_path / "eda-evidence.json"
    eda = runner.invoke(
        app,
        [
            "eda",
            dataset_hash[:12],
            "--target",
            "churn",
            "--preset",
            "thorough",
            "--analyzers",
            "target,quality,leakage",
            "--save-evidence",
            str(eda_evidence),
            "--format",
            "json",
        ],
        env=env,
    )
    assert eda.exit_code == 0, eda.output + str(eda.exception)
    eda_bundle = json.loads(eda.stdout)
    assert eda_bundle["dataset_hash"] == dataset_hash
    assert eda_bundle["metadata"]["preset"] == "thorough"
    assert [item["analyzer"] for item in eda_bundle["results"]] == [
        "target",
        "quality",
        "leakage",
    ]
    saved_eda = json.loads(eda_evidence.read_text(encoding="utf-8"))
    assert any(
        item["stage"] == "analysis_configuration" for item in saved_eda["ledger"]
    )
    eda_report_path = tmp_path / "eda-report.html"
    eda_report = runner.invoke(
        app,
        [
            "report",
            "--evidence",
            str(eda_evidence),
            "--output",
            str(eda_report_path),
        ],
        env=env,
    )
    assert eda_report.exit_code == 0, eda_report.output + str(eda_report.exception)
    assert "suspicious_leakage_signal" in eda_report_path.read_text(encoding="utf-8")
    plan_path = tmp_path / "plan.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "churn",
            "--family",
            "linear",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "15",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    plan = load_plan(plan_path)
    assert plan.approval.status == "pending"
    assert set(plan.configurations) == {"dummy", "logistic"}

    pending_run = runner.invoke(
        app, ["run", "--plan", str(plan_path), "--yes", "--quiet"], env=env
    )
    assert pending_run.exit_code != 0
    assert "pending" in pending_run.output

    changed = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "split.strategy",
            "--value",
            '"random"',
            "--reason",
            "Reviewed random split for this synthetic fixture.",
        ],
        env=env,
    )
    assert changed.exit_code == 0, changed.output + str(changed.exception)
    plan = load_plan(plan_path)
    assert plan.approval.status == "pending"
    assert plan.overrides[0].previous_value == "stratified"
    assert plan.configurations["dummy"].split.strategy == "random"
    assert plan.configurations["logistic"].split.strategy == "random"
    assert {override.field for override in plan.overrides} == {
        "configurations.dummy.split.strategy",
        "configurations.logistic.split.strategy",
    }

    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="feature_signed_log",
                    type="standard_scale",
                    sources=["feature"],
                )
            ],
            target="churn",
        ),
        selection=ExplicitFeatureSelection(
            mode="explicit", retained_features=["feature__standard_scale"]
        ),
    )
    feature_override = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "configurations.logistic.feature_engineering",
            "--value",
            json.dumps(feature_config.model_dump(mode="json")),
            "--reason",
            "Approve the explicit training-only feature transform for this fixture.",
        ],
        env=env,
    )
    assert feature_override.exit_code == 0, feature_override.output
    cleaning_config = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="feature", kind="numeric", imputation="numeric_median"
            )
        ]
    )
    cleaning_override = runner.invoke(
        app,
        [
            "plan-override",
            str(plan_path),
            "--field",
            "configurations.logistic.cleaning",
            "--value",
            json.dumps(cleaning_config.model_dump(mode="json")),
            "--reason",
            "Fit explicit numeric imputation on each permitted training subset.",
        ],
        env=env,
    )
    assert cleaning_override.exit_code == 0, cleaning_override.output
    for field, value in (
        ("search.strategy", '"successive_halving"'),
        ("search.initial_fraction", "0.5"),
        ("search.reduction_factor", "2"),
        ("search.max_rounds", "2"),
    ):
        search_override = runner.invoke(
            app,
            [
                "plan-override",
                str(plan_path),
                "--field",
                field,
                "--value",
                value,
                "--reason",
                "Use a bounded two-round feature-engineering search in this fixture.",
            ],
            env=env,
        )
        assert search_override.exit_code == 0, search_override.output

    approved_result = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved_result.exit_code == 0, approved_result.output
    plan = load_plan(plan_path)
    approved_identity = plan_identity(plan)
    assert plan.approval.status == "approved"
    assert plan.approval.ledger_run_id is not None
    assert plan.overrides[0].ledger_sequence is not None

    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output
    assert json.loads(validated.stdout)["plan_identity"] == approved_identity

    utility_path = tmp_path / "feature-utility.json"
    utility = runner.invoke(
        app,
        [
            "features",
            "evaluate",
            "--plan",
            str(plan_path),
            "--dataset",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--model",
            "logistic",
            "--output",
            str(utility_path),
        ],
        env=env,
    )
    assert utility.exit_code == 0, utility.output + str(utility.exception)
    utility_result = json.loads(utility_path.read_text(encoding="utf-8"))
    assert utility_result["comparable"] is True
    assert utility_result["test_partition_accessed"] is False
    assert (
        utility_result["arms"]["baseline"]["partition_identity"]
        == (utility_result["arms"]["engineered"]["partition_identity"])
    )
    assert utility_result["arms"]["baseline"]["manifest_verified"] is True
    assert utility_result["arms"]["engineered"]["manifest_verified"] is True
    from glassbox.experiments.feature_utility import verify_utility_comparison

    assert verify_utility_comparison(utility_path) == []
    utility_seconds = utility_result["elapsed_seconds"]
    utility_delta = utility_result["metric_difference_engineered_minus_baseline"]

    result = runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert result.exit_code == 0, result.output + str(result.exception)
    artifact = re.search(r"Artifact: (.+?) \(\d+ bytes;", result.stdout)
    assert artifact is not None, result.stdout
    package = Path(artifact.group(1))
    assert verify_manifest(package) == []
    plan_metadata = json.loads(
        (package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )
    assert plan_metadata["plan_identity"] == approved_identity
    assert plan_metadata["approval_identity"] == plan.approval.approval_identity
    assert {override["field"] for override in plan_metadata["overrides"]} == {
        "configurations.dummy.split.strategy",
        "configurations.logistic.split.strategy",
        "configurations.logistic.feature_engineering",
        "configurations.logistic.cleaning",
        "configurations.dummy.search.strategy",
        "configurations.logistic.search.strategy",
        "configurations.dummy.search.initial_fraction",
        "configurations.logistic.search.initial_fraction",
        "configurations.dummy.search.reduction_factor",
        "configurations.logistic.search.reduction_factor",
        "configurations.dummy.search.max_rounds",
        "configurations.logistic.search.max_rounds",
    }
    assert (
        plan_metadata["executed_winner_configuration_hash"]
        == (plan_metadata["resolved_configuration_hashes"][plan_metadata["winner"]])
    )
    winner = plan_metadata["winner"]
    executed_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    approved_config = plan.configurations[winner]
    assert executed_config["split"] == approved_config.split.model_dump(mode="json")
    assert executed_config["preprocessing"]["included_columns"] == (
        approved_config.preprocessing.included_columns
    )
    assert executed_config["preprocessing"]["excluded_columns"] == [
        item.model_dump(mode="json")
        for item in approved_config.preprocessing.excluded_columns
    ]
    assert executed_config["feature_engineering"] == feature_config.model_dump(
        mode="json"
    )
    assert executed_config["cleaning"] == cleaning_config.model_dump(mode="json")
    feature_state = json.loads(
        (package / "metadata" / "feature-engineering.json").read_text(encoding="utf-8")
    )
    assert feature_state["approved_config_identity"] == feature_config.identity
    assert feature_state["selected_feature_names"] == ["feature__standard_scale"]
    search_results = json.loads(
        (package / "metadata" / "search-results.json").read_text(encoding="utf-8")
    )
    assert [item["training_fraction"] for item in search_results["rounds"]] == [
        0.5,
        1.0,
    ]
    logistic_outcomes = [
        item["candidates"]["logistic"] for item in search_results["rounds"]
    ]
    assert (
        len(
            {item["run_info"]["training_subset_identity"] for item in logistic_outcomes}
        )
        == 2
    )
    assert (
        len(
            {
                item["run_info"]["feature_engineering"]["transformation_state_identity"]
                for item in logistic_outcomes
            }
        )
        == 2
    )
    assert all(
        item["run_info"]["cleaning"]["state_identity"] for item in logistic_outcomes
    )
    assert (
        len(
            {
                item["run_info"]["cleaning"]["state_identity"]
                for item in logistic_outcomes
            }
        )
        == 2
    )
    fitted_cleaning_values = []
    for outcome in logistic_outcomes:
        rung_output = (
            package.parent
            / "search_output"
            / outcome["output_directory"]
            / "feature_engineering_state.json"
        )
        rung_state = json.loads(rung_output.read_text(encoding="utf-8"))
        fitted_cleaning_values.append(
            rung_state["cleaning_state"]["state"]["columns"]["feature"][
                "imputation_value"
            ]
        )
    # Each rung learned its median from its own nested training subset.
    assert len(set(fitted_cleaning_values)) == 2
    package_ledger = json.loads(
        (package / "metadata" / "ledger.json").read_text(encoding="utf-8")
    )
    feature_decisions = [
        item for item in package_ledger if item["stage"] == "feature_engineering"
    ]
    assert {item["subject"] for item in feature_decisions} >= {
        "logistic:round_1",
        "logistic:round_2",
    }
    assert any(item["stage"] == "cleaning" for item in package_ledger)
    replay_dir = tmp_path / "isolated-replay"
    replay_started = time.perf_counter()
    replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "training.py"),
            "--data",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--out",
            str(replay_dir),
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=120,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
    )
    assert replay.exit_code == 0, replay.stdout_tail + replay.stderr_tail
    replay_seconds = time.perf_counter() - replay_started
    original_dir = (
        package.parent / "search_output" / logistic_outcomes[-1]["output_directory"]
    )
    replay_metrics = json.loads(
        (replay_dir / "metrics.json").read_text(encoding="utf-8")
    )
    original_metrics = json.loads(
        (original_dir / "metrics.json").read_text(encoding="utf-8")
    )
    assert replay_metrics["validation"] == original_metrics["validation"]
    assert pq.read_table(replay_dir / "predictions_validation_sample.parquet").equals(
        pq.read_table(original_dir / "predictions_validation_sample.parquet")
    )
    replay_info = json.loads((replay_dir / "run_info.json").read_text(encoding="utf-8"))
    original_info = json.loads(
        (original_dir / "run_info.json").read_text(encoding="utf-8")
    )
    assert replay_info["partition_identity"] == original_info["partition_identity"]
    assert verify_manifest(package) == []

    search_replay_dir = tmp_path / "isolated-search-replay"
    search_replay_started = time.perf_counter()
    search_replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "search.py"),
            "--data",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--out",
            str(search_replay_dir),
            "--memory-gb",
            "2",
            "--time-minutes",
            "15",
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=180,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=15),
    )
    assert search_replay.exit_code == 0, (
        search_replay.stdout_tail + search_replay.stderr_tail
    )
    search_replay_seconds = time.perf_counter() - search_replay_started
    replay_search_results = json.loads(
        (search_replay_dir / "search-results.json").read_text(encoding="utf-8")
    )
    assert (
        replay_search_results["selected_candidate"]
        == search_results["selected_candidate"]
    )
    for original_round, replay_round in zip(
        search_results["rounds"], replay_search_results["rounds"], strict=True
    ):
        original_candidate = original_round["candidates"]["logistic"]
        replay_candidate = replay_round["candidates"]["logistic"]
        assert (
            replay_candidate["validation_metrics"]
            == original_candidate["validation_metrics"]
        )
        assert (
            replay_candidate["run_info"]["training_subset_identity"]
            == (original_candidate["run_info"]["training_subset_identity"])
        )
        assert (
            replay_candidate["run_info"]["feature_engineering"]
            == (original_candidate["run_info"]["feature_engineering"])
        )
    assert verify_manifest(package) == []

    report_path = tmp_path / "approved-experiment.html"
    report = runner.invoke(
        app,
        [
            "report",
            "--experiment",
            package.parent.name,
            "--output",
            str(report_path),
        ],
        env=env,
    )
    assert report.exit_code == 0, report.output + str(report.exception)
    rendered = report_path.read_text(encoding="utf-8")
    assert "Review plan and approval" in rendered
    assert approved_identity in rendered
    assert "Reviewed random split for this synthetic fixture." in rendered
    assert "Feature engineering execution" in rendered
    assert feature_config.identity in rendered
    assert "feature__standard_scale" in rendered
    export_dir = tmp_path / "transformed-export"
    export_started = time.perf_counter()
    exported = runner.invoke(
        app,
        [
            "features",
            "export",
            "--package",
            str(package),
            "--input",
            str(home / "datasets" / dataset_hash / "data.parquet"),
            "--output",
            str(export_dir),
            "--chunk-rows",
            "1000",
        ],
        env=env,
    )
    assert exported.exit_code == 0, exported.output + str(exported.exception)
    from glassbox.artifacts.feature_export import verify_export

    assert verify_export(export_dir) == []
    export_seconds = time.perf_counter() - export_started
    integrated_report_path = tmp_path / "feature-evidence-report.html"
    integrated_report = runner.invoke(
        app,
        [
            "report",
            "--experiment",
            package.parent.name,
            "--utility-comparison",
            str(utility_path),
            "--feature-export",
            str(export_dir),
            "--output",
            str(integrated_report_path),
        ],
        env=env,
    )
    assert integrated_report.exit_code == 0, integrated_report.output + str(
        integrated_report.exception
    )
    integrated_html = integrated_report_path.read_text(encoding="utf-8")
    assert "Recorded baseline versus engineered validation comparison" in (
        integrated_html
    )
    assert "Transformed-data export" in integrated_html
    final_logistic_info = logistic_outcomes[-1]["run_info"]
    experiment_workspace = package.parent
    workspace_bytes = sum(
        path.stat().st_size
        for path in experiment_workspace.rglob("*")
        if path.is_file()
    )
    measured = {
        "dataset_rows": 5000,
        "budget_gb": 2,
        "threads": 1,
        "workflow_wall_seconds": time.perf_counter() - workflow_started,
        "feature_fit_seconds": final_logistic_info["seconds"]["fit_preprocessor"],
        "feature_transform_seconds": final_logistic_info["seconds"]["transform"],
        "training_wall_seconds": logistic_outcomes[-1]["wall_seconds"],
        "candidate_peak_rss_mb": logistic_outcomes[-1]["peak_rss_bytes"] / 1024**2,
        "output_width": len(feature_state["generated_feature_names"]),
        "selected_width": len(feature_state["selected_feature_names"]),
        "fitted_state_bytes": (package / "metadata" / "feature-engineering.json")
        .stat()
        .st_size,
        "package_bytes": sum(
            path.stat().st_size for path in package.rglob("*") if path.is_file()
        ),
        "experiment_workspace_bytes": workspace_bytes,
        "training_replay_seconds": replay_seconds,
        "search_replay_seconds": search_replay_seconds,
        "utility_comparison_seconds": utility_seconds,
        "utility_metric_delta": utility_delta,
        "export_seconds": export_seconds,
        "export_bytes": sum(
            path.stat().st_size for path in export_dir.rglob("*") if path.is_file()
        ),
        "feature_evidence_report_bytes": integrated_report_path.stat().st_size,
        "search_round_count": len(search_results["rounds"]),
        "winner": search_results["selected_candidate"],
        "metric_replay_identical": True,
        "manifest_valid": True,
    }
    print("M3_PART4_APPROVED_FEATURE_RUN " + json.dumps(measured, sort_keys=True))
