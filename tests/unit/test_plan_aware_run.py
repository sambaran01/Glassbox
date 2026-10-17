"""Approved-run integration for plan-aware source persistence and packaging."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.orchestration import runner as runner_module
from glassbox.provenance.artifacts import verify_execution_event_file
from glassbox.provenance.models import (
    ExecutionProvenanceManifest,
    SplitArtifactReference,
)
from glassbox.provenance.runtime import verify_split_assignment_file


@pytest.mark.slow
def test_approved_cli_run_executes_and_packages_the_ir_generated_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = np.random.default_rng(14031)
    feature = rng.normal(size=360)
    target = np.where(feature + rng.normal(scale=0.5, size=360) > 0, "yes", "no")
    dataset_path = tmp_path / "approved-run.parquet"
    pq.write_table(pa.Table.from_pydict({"x": feature, "y": target}), dataset_path)
    home = tmp_path / "glassbox-home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "5",
    }
    cli = CliRunner()
    ingested = cli.invoke(app, ["ingest", str(dataset_path)], env=env)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_hash = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / "approved-plan.yaml"
    planned = cli.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "y",
            "--model",
            "logistic",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "5",
            "--seed",
            "14031",
            "--output-yaml",
            str(plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    approved = cli.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)

    executed_sources: list[bytes] = []
    executed_configs: dict[bytes, bytes] = {}
    real_runner = runner_module.run_subprocess

    def recording_runner(command, **kwargs):
        script_path = Path(command[2]) if len(command) > 2 else None
        source = (
            script_path.read_bytes()
            if script_path is not None and script_path.name == "training.py"
            else None
        )
        runtime_config = (
            script_path.with_name("config.json").read_bytes()
            if script_path is not None and source is not None
            else None
        )
        result = real_runner(command, **kwargs)
        if source is not None:
            assert script_path is not None
            assert script_path.read_bytes() == source
            executed_sources.append(source)
            assert runtime_config is not None
            executed_configs[source] = runtime_config
        return result

    monkeypatch.setattr(runner_module, "run_subprocess", recording_runner)
    trained = cli.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert trained.exit_code == 0, trained.output + str(trained.exception)
    artifact_match = re.search(r"Artifact: (.+?) \(\d+ bytes;", trained.stdout)
    assert artifact_match is not None, trained.stdout
    package = Path(artifact_match.group(1))
    assert verify_manifest(package) == []

    generator = json.loads(
        (package / "metadata" / "generator.json").read_text(encoding="utf-8")
    )
    split_reference = SplitArtifactReference.model_validate_json(
        (package / "metadata" / "split-provenance.json").read_bytes()
    )
    assert split_reference.dataset_fingerprint == dataset_hash
    assert split_reference.plan_identity == generator["plan_identity"]
    assert split_reference.row_count == 360
    assert split_reference.partition_counts == verify_split_assignment_file(
        package / "metadata" / "split-assignments.bin", expected_rows=360
    )
    execution_manifest = ExecutionProvenanceManifest.model_validate_json(
        (package / "metadata" / "execution-provenance.json").read_bytes()
    )
    events = verify_execution_event_file(
        package / "metadata" / "pipeline-events.jsonl", execution_manifest
    )
    assert execution_manifest.generator_backend == "plan-aware-v2"
    assert execution_manifest.plan_identity == split_reference.plan_identity
    assert (
        execution_manifest.generated_script_sha256
        == hashlib.sha256((package / "source" / "training.py").read_bytes()).hexdigest()
    )
    assert execution_manifest.executed_script_sha256 == (
        execution_manifest.generated_script_sha256
    )
    assert any(event.event_type == "split_established" for event in events)
    assert any(
        event.event_type == "preprocessing_fit_completed"
        and event.fit_partition == "train"
        for event in events
    )
    assert any(event.event_type == "model_fit_completed" for event in events)
    assert any(event.event_type == "evaluation_completed" for event in events)
    assert sum(split_reference.partition_counts.values()) == 360
    packaged_script = (package / "source" / "training.py").read_bytes()
    assert generator["backend"] == "plan-aware-v2"
    assert executed_sources
    assert packaged_script in executed_sources
    assert all(source for source in executed_sources)
    assert hashlib.sha256(packaged_script).hexdigest() == generator["training_sha256"]
    assert "# Generator: plan-aware-v2" in packaged_script.decode("utf-8")

    # The package runtime config must preserve the exact normalized config
    # used with the executed script. Only validation_threshold is added after
    # training, and the generated source deliberately excludes that value from
    # its approved config identity.
    runtime_config = json.loads(executed_configs[packaged_script])
    package_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    runtime_config.pop("validation_threshold", None)
    package_config.pop("validation_threshold", None)
    assert package_config == runtime_config
    runtime_config_identity = hashlib.sha256(
        json.dumps(
            runtime_config,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    assert runtime_config_identity in packaged_script.decode("utf-8")
    plan_evidence = json.loads(
        (package / "metadata" / "plan.json").read_text(encoding="utf-8")
    )
    assert generator["plan_identity"] == plan_evidence["plan_identity"]
    assert generator["approval_identity"] == plan_evidence["approval_identity"]
