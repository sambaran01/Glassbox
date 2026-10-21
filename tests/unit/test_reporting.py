"""Offline HTML report rendering, schema and security regression tests."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from glassbox import __version__
from glassbox.artifacts.package import build_package
from glassbox.cli.main import app
from glassbox.ledger.ledger import Ledger
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.reporting import evidence_from_payload, load_evidence, render_report
from glassbox.reporting.view_model import build_view_model

FIXTURE = Path("tests/fixtures/eda_bundle_20k_seed42.json")


def test_eda_report_is_deterministic_and_offline() -> None:
    evidence = load_evidence(FIXTURE)
    first = render_report(evidence)
    second = render_report(evidence)
    assert first == second
    assert 'href="#ledger"' in first
    assert "No test-set evaluation recorded" in first
    assert "No external" not in first
    assert "innerHTML" not in first
    assert "https://" not in first
    assert "<script src=" not in first
    assert "Highest recorded missingness" in first


def test_regression_report_shows_ridge_and_preserves_candidate_identity() -> None:
    evidence = evidence_from_payload(
        {
            "experiment": {"winner": "logistic"},
            "model": {
                "name": "logistic",
                "candidate_identity": "logistic",
                "display_name": "Ridge",
                "estimator_class": "sklearn.linear_model._ridge.Ridge",
                "task": "regression",
            },
            "comparison": {
                "selected_model": "logistic",
                "ranking": [{"model": "logistic", "rank": 1}],
                "runs": [
                    {
                        "model": "logistic",
                        "status": "succeeded",
                        "validation_metrics": {"rmse": 0.25},
                    }
                ],
            },
            "metrics": {"validation": {"rmse": 0.25}},
        },
        kind="experiment",
    )

    report = build_view_model(evidence)
    html = render_report(evidence)

    assert report["overview"]["selected_model"] == "Ridge (candidate: logistic)"
    assert report["models"][0]["model"] == "Ridge (candidate: logistic)"
    assert "Ridge (candidate: logistic)" in html


def test_html_and_json_script_escape_hostile_evidence() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    hostile_column = '<img src=x onerror="alert(1)">'
    hostile_message = '</script><script>alert("x")</script>'
    payload["dataset_hash"] = hostile_column
    payload["results"][0]["columns"][hostile_column] = {
        "dtype": "VARCHAR",
        "null_pct": 0.0,
        "sample_values": [hostile_message],
    }
    payload["results"][0]["findings"] = [
        {
            "severity": "WARNING",
            "code": "hostile_fixture",
            "message": hostile_message,
            "columns": [hostile_column],
            "evidence": {"value": hostile_message},
            "recommendation": hostile_message,
        }
    ]
    evidence = evidence_from_payload(payload, kind="eda")
    html = render_report(evidence)
    assert hostile_column not in html
    assert hostile_message not in html
    assert "&lt;img" in html
    assert "&lt;/script&gt;" in html
    assert "\\u003c/script\\u003e" in html
    assert "innerHTML" not in html


def test_credential_like_metadata_is_redacted() -> None:
    evidence = evidence_from_payload(
        {
            "metrics": {},
            "environment": {"api_key": "do-not-render-this", "threads": 2},
        },
        kind="experiment",
    )
    html = render_report(evidence)
    assert "do-not-render-this" not in html
    assert "[redacted]" in html


def test_partial_older_package_renders_without_inventing_metrics(
    tmp_path: Path,
) -> None:
    (tmp_path / "metrics.json").write_text(
        json.dumps({"test": {"accuracy": 0.75}}), encoding="utf-8"
    )
    evidence = load_evidence(tmp_path)
    html = render_report(evidence)
    assert "No model comparison was recorded" in html
    assert "No search rounds were recorded" in html
    assert "Validation results unavailable" in html
    assert "No test-set evaluation recorded" not in html
    assert "0.75" in html


def test_eda_save_evidence_and_report_cli_smoke(tmp_path: Path) -> None:
    from benchmarks.generate import generate

    dataset = tmp_path / "tiny-report.parquet"
    generate(rows=300, cols=10, out=dataset, chunk_rows=100)
    home = tmp_path / "home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "3",
        "GLASSBOX_THREADS": "1",
    }
    ingested = CliRunner().invoke(app, ["ingest", str(dataset)], env=env)
    assert ingested.exit_code == 0, ingested.output
    prefix = json.loads(ingested.stdout)["dataset_hash"][:8]
    bundle = tmp_path / "saved-eda.json"
    eda = CliRunner().invoke(
        app,
        [
            "eda",
            prefix,
            "--target",
            "churn",
            "--analyzers",
            "numerical,categorical,target,quality",
            "--save-evidence",
            str(bundle),
            "--quiet",
        ],
        env=env,
    )
    assert eda.exit_code == 0, eda.output + str(eda.exception)
    saved = json.loads(bundle.read_text(encoding="utf-8"))
    assert saved["dataset_profile"]["rows"] == 300
    assert saved["ledger"]
    output = tmp_path / "report.html"
    result = CliRunner().invoke(
        app,
        ["report", "--evidence", str(bundle), "--output", str(output)],
        env=env,
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    html = output.read_text(encoding="utf-8")
    assert "GLASSBOX · EDA EVIDENCE REPORT" in html
    assert "300" in html
    assert "Decision Ledger" in html
    assert json.loads(result.stdout)["bytes"] == output.stat().st_size
    overwrite = CliRunner().invoke(
        app,
        ["report", "--evidence", str(bundle), "--output", str(output)],
        env=env,
    )
    assert overwrite.exit_code != 0


def test_oversized_evidence_is_rejected(tmp_path: Path) -> None:
    from glassbox.reporting.evidence import MAX_EVIDENCE_BYTES

    path = tmp_path / "oversized.json"
    path.write_bytes(b" " * (MAX_EVIDENCE_BYTES + 1))
    try:
        load_evidence(path)
    except ValueError as exc:
        assert "report input limit" in str(exc)
    else:
        raise AssertionError("Oversized evidence unexpectedly loaded")


def test_experiment_report_uses_saved_package_and_manifest(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    db_path = home / "glassbox.db"
    with SQLiteMetadataStore(db_path) as metadata:
        _, version_id, _ = metadata.register_dataset(
            name="report-fixture",
            dataset_hash="a" * 64,
            schema_hash="b" * 64,
            source_sha256="c" * 64,
            rows=100,
            columns=2,
            size_bytes=123,
            storage_uri="fixture://report",
        )
        run_id = metadata.create_run(
            kind="experiment", dataset_version_id=version_id, code_version=__version__
        )
        experiment_id = metadata.create_experiment(
            run_id=run_id,
            dataset_version_id=version_id,
            task="binary_classification",
            config_json=json.dumps({"seed": 17}),
            config_hash="d" * 64,
            seed=17,
            code_version=__version__,
        )
        Ledger(metadata.ledger_store_for(run_id), run_id).record(
            stage="model_selection",
            subject="dummy",
            decision="selected",
            reasons=["Fixture selection"],
            evidence={"severity": "INFO"},
            confidence=1.0,
        )
        metadata.update_experiment(experiment_id, status="succeeded")
        metadata.finish_run(run_id, "succeeded")
    model_dir = tmp_path / "model-source"
    model_dir.mkdir()
    (model_dir / "model.joblib").write_bytes(b"trusted fixture model bytes")
    package = home / "experiments" / experiment_id / "package"
    partial_path = tmp_path / "partial-experiment.html"
    partial = CliRunner().invoke(
        app,
        ["report", "--experiment", experiment_id, "--output", str(partial_path)],
        env={"GLASSBOX_HOME": str(home)},
    )
    assert partial.exit_code == 0, partial.output + str(partial.exception)
    partial_html = partial_path.read_text(encoding="utf-8")
    assert "package unavailable; using persisted metadata" in partial_html
    assert "No model comparison was recorded" in partial_html
    build_package(
        package,
        source_files={"training.py": "# generated evidence fixture\n"},
        config_json=json.dumps(
            {
                "problem": {"target": "label", "task": "binary_classification"},
                "seed": 17,
            }
        ),
        model_dir=model_dir,
        metadata_files={
            "dataset.json": {
                "dataset_hash": "a" * 64,
                "rows": 100,
                "columns": 2,
            },
            "experiment.json": {
                "experiment_id": experiment_id,
                "config_hash": "d" * 64,
                "winner": "dummy",
                "status": "succeeded",
            },
            "model.json": {"name": "dummy"},
            "features.json": {"input": ["x"], "output": ["x"]},
            "ledger.json": [],
            "plan.json": {
                "approval_status": "approved",
                "plan_identity": "e" * 64,
                "approval_identity": "f" * 64,
                "resolved_configuration_hashes": {"dummy": "d" * 64},
                "winner": "dummy",
                "executed_winner_configuration_hash": "d" * 64,
                "overrides": [
                    {
                        "field": "split.strategy",
                        "previous_value": "stratified",
                        "new_value": "random",
                        "reason": "Reviewed fixture override",
                        "ledger_run_id": "run-fixture",
                        "ledger_sequence": 2,
                    }
                ],
                "decisions": [],
                "resolved_configurations": {"dummy": {"split": "random"}},
            },
        },
        comparison={
            "selected_model": "dummy",
            "ranking": [{"model": "dummy", "rank": 1, "reasons": ["best"]}],
            "runs": [
                {
                    "model": "dummy",
                    "status": "succeeded",
                    "validation_metrics": {"accuracy": 0.8},
                }
            ],
        },
        metrics={
            "validation": {"accuracy": 0.8},
            "test": {"accuracy": 0.75},
        },
        environment={"seed": 17, "threads": 1},
        model_name="dummy",
    )
    report_path = tmp_path / "experiment-report.html"
    result = CliRunner().invoke(
        app,
        ["report", "--experiment", experiment_id, "--output", str(report_path)],
        env={"GLASSBOX_HOME": str(home)},
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    html = report_path.read_text(encoding="utf-8")
    assert "Package manifest" in html
    assert "verified" in html
    assert "0.8" in html
    assert "0.75" in html
    assert "dummy" in html
    assert "source/training.py" in html
    assert "scikit-learn==" in html
    assert "Review plan and approval" in html
    assert "e" * 64 in html
    assert "Reviewed fixture override" in html
