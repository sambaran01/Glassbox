"""Public plan/approval/generated execution for automatic mode resolution."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.plans import load_plan


@pytest.mark.parametrize(
    ("model", "family"), [("logistic", "linear"), ("lightgbm", "gbdt")]
)
def test_auto_mode_freezes_in_memory_choice_and_generated_execution(
    tmp_path: Path, model: str, family: str
) -> None:
    rng = np.random.default_rng(531)
    rows = 420
    signal = rng.normal(size=rows)
    target = (signal + rng.normal(scale=0.4, size=rows) > 0).astype(np.int8)
    source = tmp_path / "registered-auto-memory.parquet"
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
    plan_path = tmp_path / "auto-memory.yaml"
    planned = runner.invoke(
        app,
        [
            "plan",
            dataset_hash[:12],
            "--target",
            "target",
            "--model",
            model,
            "--family",
            family,
            "--training-mode",
            "auto",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "10",
            "--output-yaml",
            str(plan_path),
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    assert "Requested mode: auto; resolved: IN_MEMORY" in planned.output
    assert "Mode estimates: IN_MEMORY" in planned.output
    assert "Planning snapshots: host available RAM" in planned.output
    assert "Rejected alternatives:" in planned.output
    draft = load_plan(plan_path)
    assert draft.approval.status == "pending"
    assert set(draft.configurations) == {"dummy", model}
    decision = draft.configurations[model].training_mode_decision
    assert decision is not None
    assert decision.requested_mode == "auto"
    assert decision.resolved_mode == "IN_MEMORY"
    assert decision.estimated_in_memory_peak_bytes is not None
    assert decision.planning_host_available_bytes > 0
    assert decision.decision_identity

    validated = runner.invoke(app, ["plan-validate", str(plan_path)], env=env)
    assert validated.exit_code == 0, validated.output + str(validated.exception)
    approved = runner.invoke(app, ["plan-approve", str(plan_path)], env=env)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    approved_plan = load_plan(plan_path)
    executed = runner.invoke(app, ["run", "--plan", str(plan_path), "--yes"], env=env)
    assert executed.exit_code == 0, executed.output + str(executed.exception)

    packages = list(home.rglob("package/manifest.json"))
    assert packages
    for manifest_path in packages:
        package = manifest_path.parent
        assert verify_manifest(package) == []
        package_config = json.loads(
            (package / "config" / "config.json").read_text(encoding="utf-8")
        )
        assert package_config["training_mode"] == "IN_MEMORY"
        package_decision = package_config["training_mode_decision"]
        assert package_decision["decision_identity"] == decision.decision_identity
        plan_evidence = json.loads(
            (package / "metadata" / "plan.json").read_text(encoding="utf-8")
        )
        assert plan_evidence["plan_identity"] == approved_plan.approval.executable_hash


def test_training_mode_cli_rejects_conflicting_legacy_flag() -> None:
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "plan",
            "12345678",
            "--target",
            "y",
            "--model",
            "lightgbm",
            "--out-of-core",
            "--training-mode",
            "auto",
        ],
    )
    assert result.exit_code != 0
    assert "conflicts" in result.output
