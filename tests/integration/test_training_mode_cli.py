"""Public plan/approval/generated execution for automatic mode resolution."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from tests.resource_requirements import require_generated_training_test_memory
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.plans import load_plan


@pytest.mark.parametrize(
    ("model", "family"), [("logistic", "linear"), ("lightgbm", "gbdt")]
)
def test_auto_mode_freezes_in_memory_choice_and_generated_execution(
    tmp_path: Path,
    model: str,
    family: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_generated_training_test_memory(
        purpose=f"{model} automatic-mode generated training lifecycle"
    )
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
    require_generated_training_test_memory(
        purpose=f"{model} generated model execution",
        estimated_peak_bytes=decision.estimated_in_memory_peak_bytes,
    )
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
    selected_package: Path | None = None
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
        if package_config["model"]["name"] == model:
            selected_package = package
    assert selected_package is not None
    assert (selected_package / "metadata" / "validation-predictions.parquet").is_file()
    report_path = tmp_path / "verify-t2.json"
    verified = runner.invoke(
        app,
        [
            "verify",
            str(selected_package),
            "--tier",
            "T2",
            "--dataset",
            dataset_hash[:12],
            "--output",
            str(report_path),
        ],
        env=env,
    )
    assert verified.exit_code == 0, verified.output + str(verified.exception)
    verification = json.loads(report_path.read_text(encoding="utf-8"))
    assert verification["requested_tier"] == "T2"
    assert verification["achieved_tier"] == "T2"
    assert verification["status"] == "passed"
    exact_report = tmp_path / "verify-t1.json"
    exact = runner.invoke(
        app,
        [
            "verify",
            str(selected_package),
            "--tier",
            "T1",
            "--dataset",
            dataset_hash[:12],
            "--output",
            str(exact_report),
            "--quiet",
        ],
        env=env,
    )
    assert exact.exit_code == 0, exact.output + str(exact.exception)
    exact_result = json.loads(exact_report.read_text(encoding="utf-8"))
    assert exact_result["status"] == "passed"
    assert exact_result["achieved_tier"] == "T1"
    assert exact_result["comparison"]["prediction_check"]["evidence"]["exact"]
    assert exact_result["comparison"]["prediction_check"]["evidence"]["rows"] > 0
    if model == "logistic":
        environment_path = selected_package / "environment.json"
        recorded = json.loads(environment_path.read_text(encoding="utf-8"))
        recorded["packages"]["numpy"] = "0.0.0-recorded-for-T3-fixture"
        environment_bytes = (
            json.dumps(recorded, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode()
        environment_path.write_bytes(environment_bytes)
        manifest_path = selected_package / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"]["environment.json"] = {
            "sha256": hashlib.sha256(environment_bytes).hexdigest(),
            "size_bytes": len(environment_bytes),
        }
        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
        approximate_report = tmp_path / "verify-t3.json"
        approximate = runner.invoke(
            app,
            [
                "verify",
                str(selected_package),
                "--tier",
                "T3",
                "--dataset",
                dataset_hash[:12],
                "--output",
                str(approximate_report),
                "--quiet",
            ],
            env=env,
        )
        assert approximate.exit_code == 0, approximate.output + str(
            approximate.exception
        )
        t3_report = json.loads(approximate_report.read_text(encoding="utf-8"))
        assert t3_report["achieved_tier"] == "T3"
        assert "packages" in t3_report["environment"]["differences"]
        recorded["packages"]["numpy"] = version("numpy")
        environment_bytes = (
            json.dumps(recorded, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode()
        environment_path.write_bytes(environment_bytes)
        manifest["files"]["environment.json"] = {
            "sha256": hashlib.sha256(environment_bytes).hexdigest(),
            "size_bytes": len(environment_bytes),
        }
        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )

    from glassbox.orchestration import verification
    from glassbox.orchestration.coordinator import CoordinationError

    @contextmanager
    def reject_admission(*args: object, **kwargs: object):
        del args, kwargs
        raise CoordinationError("test admission rejection")
        yield {}

    monkeypatch.setattr(verification, "coordinated_operation", reject_admission)
    rejected_report = tmp_path / "verify-resource-rejected.json"
    rejected = runner.invoke(
        app,
        [
            "verify",
            str(selected_package),
            "--tier",
            "T2",
            "--dataset",
            dataset_hash[:12],
            "--output",
            str(rejected_report),
            "--quiet",
        ],
        env=env,
    )
    assert rejected.exit_code == 5
    rejected_result = json.loads(rejected_report.read_text(encoding="utf-8"))
    assert rejected_result["status"] == "resource_rejected"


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
