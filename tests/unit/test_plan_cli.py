"""Review, approval and generated execution integration for YAML plans."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import load_plan, plan_identity


@pytest.mark.slow
def test_plan_lifecycle_executes_exact_approved_configuration(tmp_path: Path) -> None:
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
    replay_dir = tmp_path / "isolated-replay"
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
    original_dir = package.parent / "runs" / winner / "output"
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
