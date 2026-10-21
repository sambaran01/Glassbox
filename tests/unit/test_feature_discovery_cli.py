"""CLI lifecycle coverage for saved-evidence feature discovery."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.core.staging import publish_file_no_replace
from glassbox.features.execution import FeatureEngineeringConfig
from glassbox.orchestration.runner import run_subprocess
from glassbox.plans import load_plan, plan_identity


def test_recommendation_publication_is_atomic_and_never_replaces(
    tmp_path: Path,
) -> None:
    source = tmp_path / "recommendations.tmp"
    destination = tmp_path / "recommendations.json"
    source.write_text('{"value":"new"}\n', encoding="utf-8")

    publish_file_no_replace(source, destination)

    assert destination.read_text(encoding="utf-8") == '{"value":"new"}\n'
    source.unlink(missing_ok=True)

    source.write_text('{"value":"replacement"}\n', encoding="utf-8")
    with pytest.raises(FileExistsError):
        publish_file_no_replace(source, destination)

    assert destination.read_text(encoding="utf-8") == '{"value":"new"}\n'
    assert source.read_text(encoding="utf-8") == '{"value":"replacement"}\n'


def test_eda_export_then_feature_discovery_cli(tmp_path: Path) -> None:
    rows = 5000
    rng = np.random.default_rng(274)
    skewed = rng.lognormal(mean=1.0, sigma=1.1, size=rows).astype(np.float32)
    skewed[::17] = np.nan
    category = np.where(np.arange(rows) % 7, "common", "rare")
    date_values = [datetime(2020, 1, 1) + timedelta(days=i % 365) for i in range(rows)]
    leakage = (skewed > np.nanmedian(skewed)).astype(np.int8)
    label = np.where(leakage, "yes", "no")
    source = tmp_path / "features.parquet"
    pq.write_table(
        pa.table(
            {
                "amount": pa.array(skewed, type=pa.float32()),
                "category": pa.array(category),
                "opened": pa.array(date_values, type=pa.timestamp("us")),
                "post_outcome": pa.array(leakage),
                "label": pa.array(label),
            }
        ),
        source,
    )
    home = tmp_path / "home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    evidence_path = tmp_path / "eda-evidence.json"
    analyzed = runner.invoke(
        app,
        [
            "eda",
            dataset_hash[:10],
            "--target",
            "label",
            "--analyzers",
            "numerical,categorical,datetime,quality,correlation,leakage",
            "--leakage-pattern",
            "post_outcome",
            "--save-evidence",
            str(evidence_path),
            "--quiet",
        ],
        env=env,
    )
    assert analyzed.exit_code == 0, analyzed.output + str(analyzed.exception)
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence["schema_fingerprint"]
    assert evidence["target"] == "label"

    output = tmp_path / "feature_recommendations.json"
    discovered = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:10],
            "--evidence",
            str(evidence_path),
            "--output",
            str(output),
            "--quiet",
        ],
        env=env,
    )
    assert discovered.exit_code == 0, discovered.output + str(discovered.exception)
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["dataset_fingerprint"] == dataset_hash
    assert artifact["provenance"]["models_trained"] is False
    assert artifact["provenance"]["validation_or_test_accessed"] is False
    assert "label" not in {
        name for rec in artifact["recommendations"] for name in rec["source_columns"]
    }
    suspected = [
        rec
        for rec in artifact["recommendations"]
        if "post_outcome" in rec["source_columns"]
    ]
    assert suspected
    assert all(rec["leakage_risk"] == "inherited" for rec in suspected)
    repeat_path = tmp_path / "repeat.json"
    repeated = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:10],
            "--evidence",
            str(evidence_path),
            "--output",
            str(repeat_path),
            "--quiet",
        ],
        env=env,
    )
    assert repeated.exit_code == 0, repeated.output + str(repeated.exception)
    assert json.loads(repeat_path.read_text(encoding="utf-8")) == artifact

    ledger = runner.invoke(
        app,
        [
            "ledger",
            "show",
            dataset_hash[:10],
            "--stage",
            "feature_discovery",
            "--format",
            "json",
        ],
        env=env,
    )
    assert ledger.exit_code == 0, ledger.output + str(ledger.exception)
    decisions = json.loads(ledger.stdout)
    assert decisions
    assert all(item["stage"] == "feature_discovery" for item in decisions)


def test_recommendation_import_requires_approval_before_generated_execution(
    tmp_path: Path,
) -> None:
    rows = 800
    rng = np.random.default_rng(512)
    predictor = rng.normal(size=rows).astype(np.float32)
    labels = np.where(predictor + rng.normal(scale=0.8, size=rows) > 0, "yes", "no")
    source = tmp_path / "recommendation-import.parquet"
    pq.write_table(pa.table({"signal": predictor, "target": labels}), source)
    env = {
        "GLASSBOX_HOME": str(tmp_path / "home"),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    runner = CliRunner()
    ingested = runner.invoke(app, ["ingest", str(source)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    evidence_path = tmp_path / "eda.json"
    analyzed = runner.invoke(
        app,
        [
            "eda",
            dataset_hash[:12],
            "--target",
            "target",
            "--analyzers",
            "numerical,quality",
            "--save-evidence",
            str(evidence_path),
            "--quiet",
        ],
        env=env,
    )
    assert analyzed.exit_code == 0, analyzed.output + str(analyzed.exception)
    recommendation_path = tmp_path / "recommendations.json"
    discovered = runner.invoke(
        app,
        [
            "features",
            "discover",
            dataset_hash[:12],
            "--evidence",
            str(evidence_path),
            "--output",
            str(recommendation_path),
            "--quiet",
        ],
        env=env,
    )
    assert discovered.exit_code == 0, discovered.output + str(discovered.exception)
    artifact = json.loads(recommendation_path.read_text(encoding="utf-8"))
    selected = next(
        item["recommendation_id"]
        for item in artifact["recommendations"]
        if item["transformation"] == "standard_scaling"
    )

    source_plan_path = tmp_path / "source-plan.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--family",
            "linear",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "10",
            "--output-yaml",
            str(source_plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    original_bytes = source_plan_path.read_bytes()
    original_identity = plan_identity(load_plan(source_plan_path))

    listing = runner.invoke(
        app,
        [
            "features",
            "recommendations",
            "list",
            "--recommendations",
            str(recommendation_path),
            "--evidence",
            str(evidence_path),
            "--plan",
            str(source_plan_path),
        ],
        env=env,
    )
    assert listing.exit_code == 0, listing.output + str(listing.exception)
    review = json.loads(listing.stdout)
    assert review["selection_required"] is True
    assert (
        next(
            item
            for item in review["recommendations"]
            if item["recommendation_id"] == selected
        )["importability"]
        == "importable"
    )
    selected_review = next(
        item
        for item in review["recommendations"]
        if item["recommendation_id"] == selected
    )
    assert selected_review["explanation"]
    assert selected_review["evidence_references"]
    assert selected_review["expected_benefit_hypothesis"]

    draft_path = tmp_path / "draft-plan.yaml"
    imported = runner.invoke(
        app,
        [
            "features",
            "recommendations",
            "import",
            "--recommendations",
            str(recommendation_path),
            "--evidence",
            str(evidence_path),
            "--plan",
            str(source_plan_path),
            "--select",
            selected,
            "--output",
            str(draft_path),
        ],
        env=env,
    )
    assert imported.exit_code == 0, imported.output + str(imported.exception)
    summary = json.loads(imported.stdout)
    draft = load_plan(draft_path)
    assert source_plan_path.read_bytes() == original_bytes
    assert plan_identity(load_plan(source_plan_path)) == original_identity
    assert draft.approval.status == "pending"
    assert summary["approval_status"] == "pending"
    assert draft.configurations["logistic"].feature_engineering is not None

    unapproved = runner.invoke(
        app,
        ["run", "--plan", str(draft_path), "--yes", "--quiet"],
        env=env,
    )
    assert unapproved.exit_code != 0
    assert "pending" in unapproved.output

    approved = runner.invoke(app, ["plan-approve", str(draft_path), "--quiet"], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    approved_plan = load_plan(draft_path)
    approved_identity = plan_identity(approved_plan)
    execution = runner.invoke(
        app,
        ["run", "--plan", str(draft_path), "--yes"],
        env=env,
    )
    assert execution.exit_code == 0, execution.output + str(execution.exception)
    package_match = re.search(r"Artifact: (.+?) \(\d+ bytes;", execution.stdout)
    assert package_match is not None, execution.stdout
    package = Path(package_match.group(1))
    assert verify_manifest(package) == []
    plan_metadata = json.loads(
        (package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )
    assert plan_metadata["plan_identity"] == approved_identity
    feature_config = approved_plan.configurations["logistic"].feature_engineering
    assert feature_config is not None
    feature_state = json.loads(
        (package / "metadata" / "feature-engineering.json").read_text(encoding="utf-8")
    )
    assert feature_state["approved_config_identity"] == (
        FeatureEngineeringConfig.model_validate(feature_config).identity
    )
    assert any(
        item.get("recommendation_id") == selected
        for item in feature_state["feature_lineage"]
    )
    prediction_path = tmp_path / "raw-predictions.parquet"
    prediction = runner.invoke(
        app,
        [
            "predict",
            str(package),
            "--input",
            str(source),
            "--output",
            str(prediction_path),
        ],
        env=env,
    )
    assert prediction.exit_code == 0, prediction.output + str(prediction.exception)
    prediction_table = pq.read_table(prediction_path)
    assert prediction_table.num_rows == rows
    assert "target" not in prediction_table.column_names

    replay_dir = tmp_path / "isolated-import-replay"
    replay = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "training.py"),
            "--data",
            str(tmp_path / "home" / "datasets" / dataset_hash / "data.parquet"),
            "--out",
            str(replay_dir),
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=120,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
    )
    assert replay.exit_code == 0, replay.stdout_tail + replay.stderr_tail
    replay_state = json.loads(
        (replay_dir / "feature_engineering_state.json").read_text(encoding="utf-8")
    )
    assert (
        replay_state["approved_config_identity"]
        == feature_state["approved_config_identity"]
    )
    assert (
        replay_state["transformation_state_identity"]
        == feature_state["transformation_state_identity"]
    )
