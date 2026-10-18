"""Authenticated split and pipeline evidence through durable training and scan jobs."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from tests.integration import test_postgres_jobs
from tests.unit.test_leakage_workspace_api import (
    _register_generated_plan_job,
    _request,
)
from typer.testing import CliRunner

from glassbox.api.app import create_app
from glassbox.api.config import ServiceConfig
from glassbox.cli.main import app
from glassbox.core.settings import Settings
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.orchestration.jobs import JobQueue, JobStatus
from glassbox.orchestration.leakage_artifacts import verify_scan_artifact
from glassbox.orchestration.metadata.postgres_store import PostgreSQLMetadataStore
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.postgres_jobs import PostgreSQLJobQueue
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import WorkerRuntime, validate_job_payload
from glassbox.plans.schema import load_plan, plan_identity
from glassbox.provenance.artifacts import verify_execution_provenance
from glassbox.storage.local import LocalDatasetStorage

postgres_url = test_postgres_jobs.postgres_url


def _require_training_admission_headroom() -> None:
    required = 512 * 1024**2
    available = int(psutil.virtual_memory().available)
    if available < required:
        pytest.skip(
            "generated training provenance acceptance requires the existing "
            f"Glassbox admission headroom of 0.50 GiB; currently available "
            f"{available / 1024**3:.2f} GiB"
        )


def _run_authenticated_training_and_scan(
    *,
    home: Path,
    metadata,
    queue: JobQueue,
    env: dict[str, str],
    settings: Settings,
    include_leaky_execution: bool = False,
) -> None:
    source = home.parent / "duplicate-rows.parquet"
    row_count = 120
    pq.write_table(
        pa.table(
            {
                # Repeated physical observations have identical features but
                # a small deterministic label-noise fraction keeps conflicting
                # duplicate evidence while leaving a strong learned signal.
                "feature": [(index // 2) % 10 for index in range(row_count)],
                "label": [
                    "yes"
                    if ((index // 2) % 10 >= 5) != (index % 40 in {0, 10})
                    else "no"
                    for index in range(row_count)
                ],
            }
        ),
        source,
    )
    fingerprint = dataset_hash(source)
    schema_fingerprint = schema_hash(parquet_schema(source))
    registered = LocalDatasetStorage(home).dataset_path(fingerprint)
    registered.mkdir(parents=True)
    shutil.copyfile(source, registered / "data.parquet")
    _, dataset_version_id, _ = metadata.register_dataset(
        name="duplicate-row-provenance-fixture",
        dataset_hash=fingerprint,
        schema_hash=schema_fingerprint,
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        rows=row_count,
        columns=2,
        size_bytes=source.stat().st_size,
        storage_uri=str(registered),
    )
    project = metadata.create_project(
        name="Authenticated provenance integration",
        dataset_version_id=dataset_version_id,
        target="label",
    )
    generated_plan_path = home.parent / "approved-plan.yaml"
    cli = CliRunner()
    planned = cli.invoke(
        app,
        [
            "plan",
            fingerprint[:12],
            "--target",
            "label",
            "--model",
            "logistic",
            "--seed",
            "714",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "5",
            "--output-yaml",
            str(generated_plan_path),
            "--quiet",
        ],
        env=env,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    approved = cli.invoke(
        app, ["plan-approve", str(generated_plan_path), "--quiet"], env=env
    )
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    plan = load_plan(generated_plan_path)
    identity = plan_identity(plan)
    plan_id = _register_generated_plan_job(
        home=home,
        queue=queue,
        dataset_fingerprint=fingerprint,
        plan_path=generated_plan_path,
    )
    plan_path = home / "plans" / f"{plan_id}.yaml"
    project_id = str(project["id"])
    workspace = create_app(
        ServiceConfig(settings=settings), queue=queue, metadata=metadata
    )
    root = f"/api/v1/projects/{project_id}"
    plan_options = _request(workspace, "GET", f"{root}/plans")
    assert plan_options.status_code == 200, plan_options.text
    plan_option = next(
        item for item in plan_options.json()["items"] if item["plan_id"] == plan_id
    )
    assert plan_option["plan_identity"] == identity
    selected = _request(
        workspace,
        "POST",
        f"{root}/plans/select",
        json={
            "plan_id": plan_id,
            "plan_identity": identity,
            "expected_current_identity": None,
        },
    )
    assert selected.status_code == 200, selected.text

    training = queue.submit(
        "training",
        validate_job_payload(
            "training", {"schema_version": 1, "plan_path": str(plan_path)}
        ),
        idempotency_key="authenticated-provenance-training",
        max_attempts=1,
        retry_safe=True,
    )
    trained = WorkerRuntime(queue, settings, worker_id="provenance-test-worker").once()
    assert trained["status"] == JobStatus.SUCCEEDED.value, trained
    training = queue.get(training.id)
    assert training is not None and training.status is JobStatus.SUCCEEDED
    assert training.result is not None
    manifest, events = verify_execution_provenance(
        Path(str(training.result["package_path"])),
        trusted_training_job_id=training.id,
        trusted_package_manifest_sha256=str(training.result["package_manifest_sha256"]),
        expected_dataset_fingerprint=fingerprint,
        expected_schema_fingerprint=schema_fingerprint,
        expected_plan_identity=identity,
    )
    assert manifest.split.row_count == row_count
    assert any(event.event_type == "preprocessing_fit_completed" for event in events)

    eligible_runs = _request(workspace, "GET", f"{root}/leakage/training-runs")
    assert eligible_runs.status_code == 200, eligible_runs.text
    assert training.id in {
        item["training_job_id"] for item in eligible_runs.json()["items"]
    }
    submitted_scan = _request(
        workspace,
        "POST",
        f"{root}/leakage/scans",
        headers={"Idempotency-Key": "authenticated-provenance-scan"},
        json={"training_job_id": training.id},
    )
    assert submitted_scan.status_code == 202, submitted_scan.text
    scan_job_id = submitted_scan.json()["id"]
    scanned = WorkerRuntime(queue, settings, worker_id="provenance-test-worker").once()
    assert scanned["status"] == JobStatus.SUCCEEDED.value, scanned
    scan_job = queue.get(scan_job_id)
    assert scan_job is not None and scan_job.status is JobStatus.SUCCEEDED
    assert scan_job.result is not None
    scan, provenance = verify_scan_artifact(
        home,
        scan_job.id,
        expected_project_id=project_id,
        expected_dataset_fingerprint=fingerprint,
        expected_manifest_sha256=str(scan_job.result["artifact_manifest_sha256"]),
    )
    scan_detail = _request(workspace, "GET", f"{root}/leakage/scans/{scan_job_id}")
    assert scan_detail.status_code == 200, scan_detail.text
    assert (
        scan_detail.json()["verification_provenance"]["execution_evidence"]["status"]
        == "verified_execution"
    )
    api_findings = _request(
        workspace, "GET", f"{root}/leakage/scans/{scan_job_id}/findings"
    )
    assert api_findings.status_code == 200, api_findings.text
    assert {item["finding_id"] for item in api_findings.json()["items"]} == {
        finding.finding_id for finding in scan.findings
    }
    assert provenance["execution_evidence"]["status"] == "verified_execution"
    assert provenance["execution_evidence"]["training_job_id"] == training.id
    contamination = next(
        item
        for item in scan.coverage
        if item.detector == "cross_partition_contamination"
    )
    assert contamination.status == "findings"
    assert any(
        finding.detector == "cross_partition_contamination"
        and finding.evidence["comparison"] == "feature_vector"
        and finding.evidence["conflicting_label_groups"] > 0
        for finding in scan.findings
    )
    pipeline = next(item for item in scan.coverage if item.detector == "pipeline_audit")
    assert pipeline.status == "passed"

    if include_leaky_execution:
        hook_dir = Path(__file__).parents[1] / "fixtures" / "provenance_leaky_test_hook"
        leaky_training = queue.submit(
            "training",
            validate_job_payload(
                "training", {"schema_version": 1, "plan_path": str(plan_path)}
            ),
            idempotency_key="authenticated-provenance-training-deliberately-leaky",
            max_attempts=1,
            retry_safe=True,
        )
        leaky_execution = _InstrumentedTestWorker(
            queue,
            settings,
            worker_id="provenance-leaky-test-worker",
            hook_dir=hook_dir,
        ).once()
        assert leaky_execution["status"] == JobStatus.SUCCEEDED.value, leaky_execution
        leaky_training = queue.get(leaky_training.id)
        assert leaky_training is not None
        assert leaky_training.status is JobStatus.SUCCEEDED
        assert leaky_training.result is not None
        leaky_package = Path(str(leaky_training.result["package_path"]))
        leaky_manifest, leaky_events = verify_execution_provenance(
            leaky_package,
            trusted_training_job_id=leaky_training.id,
            trusted_package_manifest_sha256=str(
                leaky_training.result["package_manifest_sha256"]
            ),
            expected_dataset_fingerprint=fingerprint,
            expected_schema_fingerprint=schema_fingerprint,
            expected_plan_identity=identity,
        )
        assert leaky_manifest.training_job_id == leaky_training.id
        assert leaky_manifest.dataset_fingerprint == fingerprint
        assert leaky_manifest.plan_identity == identity
        assert leaky_manifest.generated_script_sha256 == (
            leaky_manifest.executed_script_sha256
        )
        assert (
            leaky_manifest.generated_script_sha256
            == hashlib.sha256(
                (leaky_package / "source" / "training.py").read_bytes()
            ).hexdigest()
        )
        assert (
            leaky_package / "metadata" / "pipeline-events.jsonl"
        ).stat().st_size == (leaky_manifest.events_size_bytes)
        assert (
            hashlib.sha256(
                (leaky_package / "metadata" / "pipeline-events.jsonl").read_bytes()
            ).hexdigest()
            == leaky_manifest.events_sha256
        )
        packaged_config = json.loads(
            (leaky_package / "config" / "config.json").read_text(encoding="utf-8")
        )
        assert "feature" in packaged_config["preprocessing"]["numeric_standard_columns"]
        heldout_fit = [
            event
            for event in leaky_events
            if event.event_type == "preprocessing_fit_completed"
            and event.operation_id == "glassbox.column_transformer"
        ]
        assert len(heldout_fit) == 1
        assert heldout_fit[0].fit_partition == "train,validation"
        assert heldout_fit[0].input_partition == "train,validation"

        submitted_leaky_scan = _request(
            workspace,
            "POST",
            f"{root}/leakage/scans",
            headers={
                "Idempotency-Key": "authenticated-provenance-scan-deliberately-leaky"
            },
            json={"training_job_id": leaky_training.id},
        )
        assert submitted_leaky_scan.status_code == 202, submitted_leaky_scan.text
        leaky_scan_job_id = submitted_leaky_scan.json()["id"]
        leaky_scan_result = WorkerRuntime(
            queue, settings, worker_id="provenance-leaky-test-worker"
        ).once()
        assert leaky_scan_result["status"] == JobStatus.SUCCEEDED.value, (
            leaky_scan_result
        )
        leaky_scan_job = queue.get(leaky_scan_job_id)
        assert leaky_scan_job is not None
        assert leaky_scan_job.status is JobStatus.SUCCEEDED
        assert leaky_scan_job.result is not None
        leaky_scan, _ = verify_scan_artifact(
            home,
            leaky_scan_job.id,
            expected_project_id=project_id,
            expected_dataset_fingerprint=fingerprint,
            expected_manifest_sha256=str(
                leaky_scan_job.result["artifact_manifest_sha256"]
            ),
        )
        leaky_pipeline_coverage = next(
            item for item in leaky_scan.coverage if item.detector == "pipeline_audit"
        )
        assert leaky_pipeline_coverage.status == "findings"
        leaky_pipeline_findings = [
            finding
            for finding in leaky_scan.findings
            if finding.detector == "pipeline_audit"
        ]
        assert len(leaky_pipeline_findings) == 1
        assert leaky_pipeline_findings[0].evidence["violation"] == (
            "fit_outside_training_partition"
        )
        assert leaky_pipeline_findings[0].evidence["operation_id"] == (
            "glassbox.column_transformer"
        )
        assert leaky_pipeline_findings[0].evidence["fit_partition"] == (
            "train,validation"
        )
        assert leaky_pipeline_findings[0].evidence["source"] == (
            "verified_runtime_execution_event"
        )
        leaky_api_findings = _request(
            workspace,
            "GET",
            f"{root}/leakage/scans/{leaky_scan_job_id}/findings",
        )
        assert leaky_api_findings.status_code == 200, leaky_api_findings.text
        assert leaky_pipeline_findings[0].finding_id in {
            item["finding_id"] for item in leaky_api_findings.json()["items"]
        }


class _InstrumentedTestWorker(WorkerRuntime):
    """Inject an isolated startup hook for the deliberately leaky test run."""

    def __init__(self, *args, hook_dir: Path, **kwargs):
        super().__init__(*args, **kwargs)
        self.hook_dir = hook_dir

    def _child_environment(self, budget, *, job_id=None):
        environment = super()._child_environment(budget, job_id=job_id)
        environment["PYTHONPATH"] = os.pathsep.join(
            value
            for value in (str(self.hook_dir), os.environ.get("PYTHONPATH", ""))
            if value
        )
        return environment


@pytest.mark.slow
def test_sqlite_training_provenance_drives_leakage_scanner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_training_admission_headroom()
    monkeypatch.setenv("GLASSBOX_JOB_BACKEND", "sqlite")
    monkeypatch.delenv("GLASSBOX_DATABASE_URL", raising=False)
    home = tmp_path / "glassbox-home"
    home.mkdir()
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    settings = Settings(
        home=home,
        memory_gb=2,
        threads=1,
        time_minutes=5,
        job_backend="sqlite",
        database_url=None,
        _env_file=None,
    )
    try:
        _run_authenticated_training_and_scan(
            home=home,
            metadata=metadata,
            queue=SQLiteJobQueue(metadata.engine),
            env={
                "GLASSBOX_HOME": str(home),
                "GLASSBOX_JOB_BACKEND": "sqlite",
                "GLASSBOX_MEMORY_GB": "2",
                "GLASSBOX_THREADS": "1",
                "GLASSBOX_TIME_MINUTES": "5",
            },
            settings=settings,
            include_leaky_execution=True,
        )
    finally:
        metadata.close()


@pytest.mark.postgresql
@pytest.mark.slow
def test_postgres_training_provenance_drives_leakage_scanner(
    tmp_path: Path, postgres_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_training_admission_headroom()
    monkeypatch.setenv("GLASSBOX_JOB_BACKEND", "postgresql")
    monkeypatch.setenv("GLASSBOX_DATABASE_URL", postgres_url)
    home = tmp_path / "glassbox-home"
    home.mkdir()
    metadata = PostgreSQLMetadataStore.connect(postgres_url)
    queue = PostgreSQLJobQueue.connect(postgres_url, migrate=False)
    settings = Settings(
        home=home,
        memory_gb=2,
        threads=1,
        time_minutes=5,
        job_backend="postgresql",
        database_url=postgres_url,
        _env_file=None,
    )
    try:
        _run_authenticated_training_and_scan(
            home=home,
            metadata=metadata,
            queue=queue,
            env={
                "GLASSBOX_HOME": str(home),
                "GLASSBOX_JOB_BACKEND": "postgresql",
                "GLASSBOX_DATABASE_URL": postgres_url,
                "GLASSBOX_MEMORY_GB": "2",
                "GLASSBOX_THREADS": "1",
                "GLASSBOX_TIME_MINUTES": "5",
            },
            settings=settings,
            include_leaky_execution=True,
        )
    finally:
        queue.close()
        metadata.close()
