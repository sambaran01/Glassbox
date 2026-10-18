"""Approved CLI execution for out-of-core SGD training."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from tests.resource_requirements import require_generated_training_test_memory
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.plans import load_plan
from glassbox.provenance.artifacts import verify_execution_event_file
from glassbox.provenance.models import (
    ExecutionProvenanceManifest,
    SplitArtifactReference,
)
from glassbox.provenance.runtime import verify_split_assignment_file


def test_approved_sgd_plan_runs_generated_out_of_core_training(
    tmp_path: Path,
) -> None:
    require_generated_training_test_memory(
        purpose="SGD out-of-core generated training lifecycle"
    )
    rng = np.random.default_rng(512)
    rows = 600
    signal = rng.normal(size=rows)
    target = (signal + rng.normal(scale=0.35, size=rows) > 0).astype(np.int8)
    source = tmp_path / "registered-sgd.parquet"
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
    dataset_identity = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / "approved-sgd.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_identity[:12],
            "--target",
            "target",
            "--model",
            "sgd_classifier",
            "--training-mode",
            "auto",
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
    assert set(draft.configurations) == {"sgd_classifier"}
    assert all(
        config.training_mode == "OUT_OF_CORE"
        for config in draft.configurations.values()
    )
    decision = draft.configurations["sgd_classifier"].training_mode_decision
    assert decision is not None
    require_generated_training_test_memory(
        purpose="SGD out-of-core generated execution",
        estimated_peak_bytes=decision.estimated_out_of_core_peak_bytes,
    )
    assert decision.requested_mode == "auto"
    assert decision.resolved_mode == "OUT_OF_CORE"
    assert decision.selected_model == "sgd_classifier"
    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output + str(validated.exception)
    approved = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    approved_plan = load_plan(plan_path)
    assert approved_plan.approval.status == "approved"
    assert list(approved_plan.configurations) == ["sgd_classifier"]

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
    assert (package / "source" / "out_of_core.py").is_file()
    split_reference = SplitArtifactReference.model_validate_json(
        (package / "metadata" / "split-provenance.json").read_bytes()
    )
    assert split_reference.dataset_fingerprint == dataset_identity
    assert split_reference.split_strategy == "stratified"
    assert split_reference.row_count == rows
    assert split_reference.partition_counts == verify_split_assignment_file(
        package / "metadata" / "split-assignments.bin", expected_rows=rows
    )
    execution_manifest = ExecutionProvenanceManifest.model_validate_json(
        (package / "metadata" / "execution-provenance.json").read_bytes()
    )
    events = verify_execution_event_file(
        package / "metadata" / "pipeline-events.jsonl", execution_manifest
    )
    assert execution_manifest.generator_backend == "legacy-v1"
    assert any(event.event_type == "split_established" for event in events)
    assert any(
        event.event_type == "preprocessing_fit_completed"
        and event.fit_partition == "train"
        for event in events
    )
    assert any(event.event_type == "model_fit_completed" for event in events)
    assert sum(split_reference.partition_counts.values()) == rows
    package_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    assert package_config["training_mode"] == "OUT_OF_CORE"
    assert package_config["model"]["name"] == "sgd_classifier"
    plan_evidence = json.loads(
        (package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )
    assert plan_evidence["plan_identity"] == approved_plan.approval.executable_hash
    state = json.loads(
        (package / "metadata" / "incremental-preprocessing.json").read_text(
            encoding="utf-8"
        )
    )
    assert state["plan_identity"] == plan_evidence["plan_identity"]
    assert (
        state["training_rows"]
        == approved_plan.configurations["sgd_classifier"].sample_rows
    )
    assert state["training_rows"] < rows
    verification_path = tmp_path / "sgd-verification.json"
    verified = runner.invoke(
        app,
        [
            "verify",
            str(package),
            "--tier",
            "T2",
            "--dataset",
            dataset_identity[:12],
            "--output",
            str(verification_path),
            "--quiet",
        ],
        env=env,
    )
    assert verified.exit_code == 0, verified.output + str(verified.exception)
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    assert verification["status"] == "passed"
    assert verification["achieved_tier"] == "T2"
