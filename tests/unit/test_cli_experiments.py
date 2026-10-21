"""CLI surfaces for trainer discovery and experiment tracking."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from unittest.mock import Mock

from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore


def test_models_and_experiment_cli(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "glassbox"
    monkeypatch.setenv("GLASSBOX_HOME", str(home))
    runner = CliRunner()
    models = runner.invoke(app, ["models", "list"])
    assert models.exit_code == 0
    assert "lightgbm" in models.stdout and "logistic" in models.stdout
    empty = runner.invoke(app, ["experiments", "list"])
    assert empty.exit_code == 0 and empty.stdout.strip() == "[]"

    store = SQLiteMetadataStore(home / "glassbox.db")
    _, version, _ = store.register_dataset(
        name="dataset",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        source_sha256="c" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="opaque-uri",
    )
    run_id = store.create_run(
        kind="experiment", dataset_version_id=version, code_version="abc"
    )
    exp_id = store.create_experiment(
        run_id=run_id,
        dataset_version_id=version,
        task="binary_classification",
        config_json='{"primary_metric":"average_precision"}',
        config_hash="d" * 64,
        seed=42,
        code_version="abc",
    )
    store.add_experiment_run(
        experiment_id=exp_id,
        model="dummy",
        rung=None,
        params_json="{}",
        metrics_json='{"validation_metrics":{"average_precision":0.2}}',
        train_seconds=0.1,
        peak_rss_mb=15,
        status="succeeded",
    )
    store.close()

    listed = runner.invoke(app, ["experiments", "list", "aaaaaaaa"])
    assert listed.exit_code == 0 and exp_id in listed.stdout
    shown = runner.invoke(app, ["experiments", "show", exp_id])
    assert shown.exit_code == 0 and "average_precision" in shown.stdout
    missing = runner.invoke(app, ["experiments", "show", "EXP-2099-99999"])
    assert missing.exit_code == 2


def test_quiet_run_reports_failures(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "glassbox"
    monkeypatch.setenv("GLASSBOX_HOME", str(home))
    run_experiment_module = import_module("glassbox.experiments.run_experiment")
    monkeypatch.setattr(
        run_experiment_module,
        "run_experiment",
        Mock(side_effect=RuntimeError("training setup failed")),
    )

    result = CliRunner().invoke(
        app,
        ["run", "dataset", "--target", "label", "--yes", "--quiet", "--threads", "1"],
    )

    assert result.exit_code == 1
    assert "glassbox run failed: training setup failed" in result.output
