"""Slow, full-path validation that production training is generated and isolated."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate

from glassbox.artifacts.package import verify_manifest
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import FailureReason
from glassbox.core.settings import Settings
from glassbox.experiments.run_experiment import run_experiment
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.orchestration.runner import RunnerFailure, RunnerResult, run_subprocess


@pytest.mark.slow
def test_generated_run_compares_models_packages_and_predicts(tmp_path: Path) -> None:
    source = tmp_path / "generated.parquet"
    generate(rows=20_000, cols=50, out=source, chunk_rows=10_000)
    settings = Settings(home=tmp_path / "home")
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=15)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        result = run_experiment(
            source,
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            excludes=["refund_status", "post_event_date"],
            seed=42,
        )
        assert result["winner"] != "dummy"
        package = Path(result["package_path"])
        assert verify_manifest(package) == []
        assert result["test_metrics"]
        assert len(metadata.list_experiments()) == 1
        assert len(metadata.list_runs(result["experiment_id"])) == 3

        def fail_logistic(command: list[str], **kwargs: object) -> RunnerResult:
            if Path(command[1]).parent.name == "logistic":
                empty = RunnerResult(1, 0.01, 100.0, "", "injected failure", ())
                raise RunnerFailure(
                    FailureReason.TRAINER_ERROR, "injected trainer failure", empty
                )
            return run_subprocess(command, **kwargs)  # type: ignore[arg-type]

        failed_model_result = run_experiment(
            result["dataset_hash"],
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=fail_logistic,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy", "logistic"],
            excludes=["refund_status", "post_event_date"],
            seed=42,
        )
        assert failed_model_result["winner"] == "dummy"
        assert (Path(failed_model_result["package_path"]) / "manifest.json").is_file()
        assert (
            next(
                row for row in failed_model_result["runs"] if row["model"] == "logistic"
            )["status"]
            == "failed"
        )

    csv_input = tmp_path / "prediction.csv"
    arrow_csv.write_csv(pq.read_table(source), csv_input)
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(csv_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(tmp_path / "predictions.parquet"),
            "--chunk-rows",
            "2000",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prediction.returncode == 0, prediction.stderr
    predictions = pq.read_table(tmp_path / "predictions.parquet")
    assert predictions.num_rows == 20_000
    assert {"prediction", "score"}.issubset(predictions.column_names)
    assert (
        json.loads((package / "manifest.json").read_text())["manifest_schema_version"]
        == 1
    )
