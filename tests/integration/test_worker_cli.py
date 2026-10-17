"""Public jobs/worker CLI exercised through real isolated child workflows."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import psutil
import pytest
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.orchestration.jobs import JobStatus
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue


def _write_payload(tmp_path: Path, name: str, payload: dict[str, object]) -> Path:
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_worker_cli_ingestion_and_eda_workflows(tmp_path: Path) -> None:
    available_bytes = int(psutil.virtual_memory().available)
    minimum_headroom = 768 * 1024**2
    if available_bytes < minimum_headroom:
        pytest.skip(
            "worker EDA lifecycle requires at least 0.75 GiB host headroom; "
            f"currently available {available_bytes / 1024**3:.2f} GiB. "
            "Resource-admission rejection is covered deterministically elsewhere."
        )
    home = tmp_path / "home"
    source = tmp_path / "tiny.csv"
    source.write_text(
        "feature,target\n" + "".join(f"{index},{index % 2}\n" for index in range(40)),
        encoding="utf-8",
    )
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "2",
    }
    runner = CliRunner()
    ingest_payload = _write_payload(
        tmp_path, "ingest", {"schema_version": 1, "input_path": str(source)}
    )
    submitted = runner.invoke(
        app,
        ["jobs", "submit", "ingest", "--payload", str(ingest_payload)],
        env=env,
    )
    assert submitted.exit_code == 0, submitted.output + str(submitted.exception)
    ingest_job_id = json.loads(submitted.stdout)["id"]
    worked = runner.invoke(app, ["worker", "once"], env=env)
    assert worked.exit_code == 0, worked.output + str(worked.exception)
    assert json.loads(worked.stdout)["status"] == JobStatus.SUCCEEDED.value

    metadata = SQLiteMetadataStore(home / "glassbox.db")
    dataset = metadata.list_datasets()[0]
    dataset_prefix = str(dataset["dataset_hash"])[:12]
    metadata.close()
    eda_payload = _write_payload(
        tmp_path,
        "eda",
        {
            "schema_version": 1,
            "dataset_prefix": dataset_prefix,
            "analyzers": ["numerical", "quality"],
            "memory_gb": 2,
            "threads": 1,
            "time_minutes": 2,
        },
    )
    eda_submit = runner.invoke(
        app, ["jobs", "submit", "eda", "--payload", str(eda_payload)], env=env
    )
    assert eda_submit.exit_code == 0, eda_submit.output + str(eda_submit.exception)
    eda_job_id = json.loads(eda_submit.stdout)["id"]
    eda_work = runner.invoke(app, ["worker", "once"], env=env)
    assert eda_work.exit_code == 0, eda_work.output + str(eda_work.exception)

    plan_file = tmp_path / "approved-plan.yaml"
    plan_result = runner.invoke(
        app,
        [
            "plan",
            dataset_prefix,
            "--target",
            "target",
            "--model",
            "logistic",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "3",
            "--output-yaml",
            str(plan_file),
            "--quiet",
        ],
        env=env,
    )
    assert plan_result.exit_code == 0, plan_result.output + str(plan_result.exception)
    for command in ("plan-validate", "plan-approve"):
        result = runner.invoke(app, [command, str(plan_file), "--quiet"], env=env)
        assert result.exit_code == 0, result.output + str(result.exception)

    training_payload = _write_payload(
        tmp_path, "training", {"schema_version": 1, "plan_path": str(plan_file)}
    )
    training_submit = runner.invoke(
        app,
        ["jobs", "submit", "training", "--payload", str(training_payload)],
        env=env,
    )
    assert training_submit.exit_code == 0, training_submit.output + str(
        training_submit.exception
    )
    training_id = json.loads(training_submit.stdout)["id"]
    training_work = runner.invoke(app, ["worker", "once"], env=env)
    assert training_work.exit_code == 0, training_work.output + str(
        training_work.exception
    )
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    jobs = SQLiteJobQueue(metadata.engine)
    training_job = jobs.get(training_id)
    assert training_job is not None and training_job.status is JobStatus.SUCCEEDED
    assert training_job.result is not None
    package_path = Path(training_job.result["package_path"])
    assert (package_path / "manifest.json").is_file()
    assert training_job.result["training_job_id"] == training_id
    package_manifest_sha256 = hashlib.sha256(
        (package_path / "manifest.json").read_bytes()
    ).hexdigest()
    assert training_job.result["package_manifest_sha256"] == package_manifest_sha256
    metadata.close()

    verification_payload = _write_payload(
        tmp_path,
        "verification",
        {"schema_version": 1, "package_path": str(package_path)},
    )
    verification_submit = runner.invoke(
        app,
        ["jobs", "submit", "verification", "--payload", str(verification_payload)],
        env=env,
    )
    assert verification_submit.exit_code == 0, verification_submit.output + str(
        verification_submit.exception
    )
    verification_id = json.loads(verification_submit.stdout)["id"]
    verification_work = runner.invoke(app, ["worker", "once"], env=env)
    assert verification_work.exit_code == 0, verification_work.output + str(
        verification_work.exception
    )

    prediction_output = tmp_path / "predictions.csv"
    prediction_payload = _write_payload(
        tmp_path,
        "prediction",
        {
            "schema_version": 1,
            "package_path": str(package_path),
            "input_path": str(source),
            "output_path": str(prediction_output),
        },
    )
    prediction_submit = runner.invoke(
        app,
        ["jobs", "submit", "prediction", "--payload", str(prediction_payload)],
        env=env,
    )
    assert prediction_submit.exit_code == 0, prediction_submit.output + str(
        prediction_submit.exception
    )
    prediction_id = json.loads(prediction_submit.stdout)["id"]
    prediction_work = runner.invoke(app, ["worker", "once"], env=env)
    assert prediction_work.exit_code == 0, prediction_work.output + str(
        prediction_work.exception
    )
    assert prediction_output.is_file()

    metadata = SQLiteMetadataStore(home / "glassbox.db")
    jobs = SQLiteJobQueue(metadata.engine)
    ingest_job = jobs.get(ingest_job_id)
    eda_job = jobs.get(eda_job_id)
    verification_job = jobs.get(verification_id)
    prediction_job = jobs.get(prediction_id)
    assert ingest_job is not None and ingest_job.status is JobStatus.SUCCEEDED
    assert eda_job is not None and eda_job.status is JobStatus.SUCCEEDED
    assert (
        eda_job.result is not None and Path(eda_job.result["evidence_path"]).is_file()
    )
    assert (
        verification_job is not None and verification_job.status is JobStatus.SUCCEEDED
    )
    assert prediction_job is not None and prediction_job.status is JobStatus.SUCCEEDED
    metadata.close()
