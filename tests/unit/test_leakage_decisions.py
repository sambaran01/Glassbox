"""Verified scan decisions preserve approved plans and ledger history."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy import update as sql_update
from sqlalchemy.engine import make_url

from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
from glassbox.leakage.scan_models import CheckStatus
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.split import SplitSpec
from glassbox.orchestration.jobs import JobQueue, JobStatus
from glassbox.orchestration.leakage_artifacts import (
    scan_artifact_path,
    verify_scan_artifact,
)
from glassbox.orchestration.leakage_decisions import (
    LeakageDecisionRequest,
    StaleLeakageScanError,
    leakage_revision_state,
    list_leakage_decisions,
    record_leakage_decision,
)
from glassbox.orchestration.leakage_job import LeakageScanPayload
from glassbox.orchestration.metadata.models import Project
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.postgres_jobs import (
    PostgreSQLJobQueue,
    normalize_postgresql_url,
)
from glassbox.orchestration.sqlite_jobs import SQLiteJobQueue
from glassbox.orchestration.worker import WorkerRuntime, validate_job_payload
from glassbox.plans.schema import (
    PlanDataset,
    PlanDocument,
    apply_plan_override,
    approve_plan,
    load_plan,
    plan_identity,
    propose_feature_exclusions,
    save_plan,
    validate_approved_plan,
)


def _workflow(
    tmp_path: Path,
    *,
    table: pa.Table | None = None,
    target: str = "target",
    active: tuple[str, ...] = ("left", "right", "context"),
    queue: JobQueue | None = None,
) -> tuple[Path, SQLiteMetadataStore, JobQueue, str, str, str]:
    home = tmp_path / "home"
    home.mkdir()
    raw = tmp_path / "rows.parquet"
    if table is None:
        table = pa.table(
            {
                "left": list(range(40)),
                "right": [index % 5 + 1 for index in range(40)],
                "context": [index % 7 for index in range(40)],
                "target": [index + index % 5 + 1 for index in range(40)],
            }
        )
    pq.write_table(table, raw)
    inactive = sorted(set(table.column_names) - set(active) - {target})
    fingerprint = dataset_hash(raw)
    schema_identity = schema_hash(parquet_schema(raw))
    stored = home / "datasets" / fingerprint
    stored.mkdir(parents=True)
    shutil.copyfile(raw, stored / "data.parquet")
    metadata = SQLiteMetadataStore(home / "glassbox.db")
    _, version_id, _ = metadata.register_dataset(
        name="synthetic",
        dataset_hash=fingerprint,
        schema_hash=schema_identity,
        source_sha256="a" * 64,
        rows=table.num_rows,
        columns=table.num_columns,
        size_bytes=raw.stat().st_size,
        storage_uri=str(stored),
    )
    project = metadata.create_project(
        name="Decision test", dataset_version_id=version_id, target=target
    )
    preprocessing = PreprocessingSpec(
        model_family="gbdt",
        included_columns=list(active),
        excluded_columns=[
            ExcludedColumn(name=name, reason="inactive") for name in inactive
        ],
        numeric_columns=list(active),
        boolean_columns=[],
        categorical_low_columns=[],
        categorical_high_columns=[],
        datetime_columns=[],
        gbdt_categorical_columns=[],
        target=target,
        numeric_impute_strategy="median",
        scale_numeric=False,
        log_transform_numeric=False,
        min_frequency=10,
        frequency_smoothing=1.0,
        missing_indicator_columns=[],
        nan_policy="impute_and_indicate",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
    )
    config = ExperimentConfig(
        dataset_hash=fingerprint,
        schema_hash=schema_identity,
        problem=ProblemSpec(
            target=target,
            task="regression",
            primary_metric="rmse",
            metric_direction="minimize",
            n_target_rows_dropped=0,
        ),
        split=SplitSpec(seed=7),
        preprocessing=preprocessing,
        training_mode="IN_MEMORY",
        model=ModelSpec(name="random_forest"),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
        primary_metric="rmse",
    )
    dummy_preprocessing = preprocessing.model_copy(
        update={
            "included_columns": [],
            "numeric_columns": [],
            "excluded_columns": [
                ExcludedColumn(name=name, reason="baseline")
                for name in table.column_names
                if name != target
            ],
            "feature_use_reason": "Dummy baseline uses no predictors",
        }
    )
    dummy = config.model_copy(
        update={"model": ModelSpec(name="dummy"), "preprocessing": dummy_preprocessing}
    )
    plan = PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference=fingerprint[:12],
            fingerprint=fingerprint,
            schema_fingerprint=schema_identity,
            columns=table.column_names,
        ),
        configurations={"dummy": dummy, "random_forest": config},
        suggested_configurations={"dummy": dummy, "random_forest": config},
    ).validate_consistency()
    approved = approve_plan(plan)
    plan_id = "c" * 32
    plan_path = home / "plans" / f"{plan_id}.yaml"
    save_plan(approved, plan_path)
    queue = queue or SQLiteJobQueue(metadata.engine)
    payload = LeakageScanPayload(
        project_id=str(project["id"]),
        dataset_fingerprint=fingerprint,
        schema_fingerprint=schema_identity,
        target=target,
        task="regression",
        plan_job_id=plan_id,
        plan_identity=plan_identity(approved),
        excluded_predictors=tuple(inactive),
    )
    job = queue.submit(
        "leakage_scan",
        validate_job_payload("leakage_scan", payload.model_dump(mode="json")),
        max_attempts=1,
    )
    worker = WorkerRuntime(
        queue,
        Settings(home=home, memory_gb=2, threads=1, time_minutes=2, _env_file=None),
    )
    assert worker.once()["status"] == JobStatus.SUCCEEDED.value
    return home, metadata, queue, str(project["id"]), job.id, plan_id


def _finding(home: Path, scan_id: str) -> str:
    scan, _ = verify_scan_artifact(home, scan_id)
    return next(
        finding.finding_id
        for finding in scan.findings
        if set(finding.columns) == {"left", "right"}
        and finding.detector == "target_arithmetic_identity"
    )


def _request(
    home: Path, project_id: str, scan_id: str, plan_id: str, **changes: object
) -> LeakageDecisionRequest:
    base = load_plan(home / "plans" / f"{plan_id}.yaml")
    raw: dict[str, object] = {
        "project_id": project_id,
        "scan_id": scan_id,
        "finding_id": _finding(home, scan_id),
        "base_plan_id": plan_id,
        "base_plan_identity": plan_identity(base),
        "decision": "exclude_features",
        "selected_columns": ["left", "right"],
        "reason": "Unavailable at prediction",
        "idempotency_key": "review-one",
    }
    raw.update(changes)
    return LeakageDecisionRequest.model_validate(raw)


def _approve_with_existing_cli(home: Path, path: str) -> PlanDocument:
    subprocess.run(
        [sys.executable, "-m", "glassbox", "plan-approve", path, "--quiet"],
        env={
            **os.environ,
            "GLASSBOX_HOME": str(home),
            "GLASSBOX_THREADS": "1",
        },
        check=True,
        capture_output=True,
        text=True,
    )
    return load_plan(path)


def test_exclusion_proposes_pending_plan_and_appends_ledger(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    base_path = home / "plans" / f"{plan_id}.yaml"
    original = base_path.read_bytes()
    request = _request(home, project_id, scan_id, plan_id)
    result = record_leakage_decision(
        home=home, jobs=queue, metadata=metadata, request=request
    )
    assert result == record_leakage_decision(
        home=home, jobs=queue, metadata=metadata, request=request
    )
    assert base_path.read_bytes() == original
    assert result.proposed_plan_path is not None
    assert leakage_revision_state(home, result).approval_status == "pending"
    proposed = load_plan(result.proposed_plan_path)
    assert proposed.approval.status == "pending"
    assert proposed.configurations["random_forest"].preprocessing.included_columns == [
        "context"
    ]
    assert set(result.added_exclusions) == {"left", "right"}
    assert any(
        change["path"]
        == "plan.configurations.random_forest.preprocessing.included_columns"
        and change["after"] == ["context"]
        for change in result.plan_changes
    )
    entries = metadata.ledger_store_for(scan_id).list_for_run(scan_id)
    assert len(entries) == 1
    assert entries[0].evidence["finding_id"] == request.finding_id
    scan, _ = verify_scan_artifact(home, scan_id)
    assert any(item.status == CheckStatus.UNSUPPORTED for item in scan.coverage)
    with pytest.raises(ValueError, match="pending"):
        validate_approved_plan(proposed)
    approved = _approve_with_existing_cli(home, result.proposed_plan_path)
    assert approved.approval.status == "approved"
    assert approved.approval.ledger_run_id is not None
    revision = leakage_revision_state(home, result)
    assert revision.approval_status == "approved"
    assert revision.approval_ledger_run_id == approved.approval.ledger_run_id
    assert [
        item.decision_id for item in list_leakage_decisions(metadata, project_id)
    ] == [result.decision_id]
    assert compile_training_ir(approved, "random_forest").approval_identity
    metadata.close()


def test_non_exclusion_decisions_append_without_plan_change(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    original = (home / "plans" / f"{plan_id}.yaml").read_bytes()
    for index, choice in enumerate(("dismiss", "acknowledge", "expected")):
        request = _request(
            home,
            project_id,
            scan_id,
            plan_id,
            decision=choice,
            selected_columns=[],
            idempotency_key=f"choice-{index}",
        )
        result = record_leakage_decision(
            home=home, jobs=queue, metadata=metadata, request=request
        )
        assert result.proposed_plan_path is None
        assert result.plan_changes == ()
    entries = metadata.ledger_store_for(scan_id).list_for_run(scan_id)
    assert [item.decision for item in entries] == ["dismiss", "acknowledge", "expected"]
    assert (home / "plans" / f"{plan_id}.yaml").read_bytes() == original
    assert not list((home / "plans").glob("*.yaml"))[1:]
    metadata.close()


def test_failed_plan_write_rolls_back_decision_and_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    request = _request(home, project_id, scan_id, plan_id)
    from glassbox.orchestration import leakage_decisions

    def fail_save(*_args: object, **_kwargs: object) -> None:
        raise OSError("injected plan write failure")

    with monkeypatch.context() as patch:
        patch.setattr(leakage_decisions, "save_plan", fail_save)
        with pytest.raises(OSError, match="injected"):
            record_leakage_decision(
                home=home, jobs=queue, metadata=metadata, request=request
            )
    assert metadata.get_run(scan_id) is None
    result = record_leakage_decision(
        home=home, jobs=queue, metadata=metadata, request=request
    )
    assert result.ledger_sequence == 1
    metadata.close()


def test_competing_revisions_allow_one_winner(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    requests = [
        _request(home, project_id, scan_id, plan_id, idempotency_key=f"race-{index}")
        for index in range(2)
    ]

    def submit(request: LeakageDecisionRequest) -> str:
        try:
            return record_leakage_decision(
                home=home, jobs=queue, metadata=metadata, request=request
            ).decision_id
        except StaleLeakageScanError:
            return "stale"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(submit, requests))
    assert outcomes.count("stale") == 1
    assert len(metadata.ledger_store_for(scan_id).list_for_run(scan_id)) == 1
    metadata.close()


def test_invalid_selection_and_reason_validation(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    request = _request(home, project_id, scan_id, plan_id)
    for selected in (("target",), ("context",), ("left", "left"), ()):
        with pytest.raises(ValueError):
            record_leakage_decision(
                home=home,
                jobs=queue,
                metadata=metadata,
                request=request.model_copy(update={"selected_columns": selected}),
            )
    with pytest.raises(ValueError):
        LeakageDecisionRequest.model_validate(
            {**request.model_dump(mode="json"), "reason": "x" * 4001}
        )
    with pytest.raises(ValueError):
        LeakageDecisionRequest.model_validate(
            {**request.model_dump(mode="json"), "decision": "ignore"}
        )
    assert metadata.get_run(scan_id) is None
    metadata.close()


def test_exclusion_rejects_dependent_cleaning(tmp_path: Path) -> None:
    home, metadata, _queue, _project_id, _scan_id, plan_id = _workflow(tmp_path)
    base = load_plan(home / "plans" / f"{plan_id}.yaml")
    cleaning = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="left", kind="numeric", imputation="numeric_median"
            )
        ]
    )
    dependent = apply_plan_override(
        base,
        field="configurations.random_forest.cleaning",
        new_value=cleaning.model_dump(mode="json"),
        reason="Reviewed cleaning",
    )
    with pytest.raises(ValueError, match="excluded|cleaning"):
        propose_feature_exclusions(dependent, ("left",), reason="Leakage review")
    metadata.close()


def test_stale_project_target_and_dataset_rejected(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    request = _request(home, project_id, scan_id, plan_id)
    metadata.update_project(project_id, name="Decision test", target="context")
    with pytest.raises(StaleLeakageScanError, match="target"):
        record_leakage_decision(
            home=home, jobs=queue, metadata=metadata, request=request
        )
    metadata.update_project(project_id, name="Decision test", target="target")
    _, other_version, _ = metadata.register_dataset(
        name="other",
        dataset_hash="f" * 64,
        schema_hash="e" * 64,
        source_sha256="d" * 64,
        rows=1,
        columns=1,
        size_bytes=1,
        storage_uri="registered-test-version",
    )
    with metadata.engine.begin() as connection:
        connection.execute(
            sql_update(Project)
            .where(Project.id == project_id)
            .values(dataset_version_id=other_version)
        )
    with pytest.raises(StaleLeakageScanError, match="dataset"):
        record_leakage_decision(
            home=home, jobs=queue, metadata=metadata, request=request
        )
    assert metadata.get_run(scan_id) is None
    metadata.close()


def test_unicode_columns_and_maximum_reason(tmp_path: Path) -> None:
    table = pa.table(
        {
            "左": list(range(40)),
            "右": [index % 5 + 1 for index in range(40)],
            "context": [index % 7 for index in range(40)],
            "target": [index + index % 5 + 1 for index in range(40)],
        }
    )
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(
        tmp_path, table=table, active=("左", "右", "context")
    )
    scan, _ = verify_scan_artifact(home, scan_id)
    finding = next(item for item in scan.findings if set(item.columns) == {"左", "右"})
    base = load_plan(home / "plans" / f"{plan_id}.yaml")
    result = record_leakage_decision(
        home=home,
        jobs=queue,
        metadata=metadata,
        request=LeakageDecisionRequest(
            project_id=project_id,
            scan_id=scan_id,
            finding_id=finding.finding_id,
            base_plan_id=plan_id,
            base_plan_identity=plan_identity(base),
            decision="exclude_features",
            selected_columns=("左", "右"),
            reason="因" * 4000,
            idempotency_key="unicode",
        ),
    )
    assert result.selected_columns == ("左", "右")
    assert result.reason == "因" * 4000
    metadata.close()


def test_forged_stale_and_tampered_reviews_fail(tmp_path: Path) -> None:
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(tmp_path)
    valid = _request(home, project_id, scan_id, plan_id)
    with pytest.raises(ValueError, match="finding does not exist"):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=valid.model_copy(update={"finding_id": "0" * 64}),
        )
    with pytest.raises(ValueError, match="another project"):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=valid.model_copy(update={"project_id": "a" * 32}),
        )
    record_leakage_decision(home=home, jobs=queue, metadata=metadata, request=valid)
    with pytest.raises(ValueError, match="idempotency key"):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=valid.model_copy(
                update={"decision": "dismiss", "selected_columns": ()}
            ),
        )
    with pytest.raises(StaleLeakageScanError):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=valid.model_copy(update={"idempotency_key": "second"}),
        )
    (scan_artifact_path(home, scan_id) / "scan.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="checksum"):
        record_leakage_decision(
            home=home,
            jobs=queue,
            metadata=metadata,
            request=valid.model_copy(update={"idempotency_key": "third"}),
        )
    metadata.close()


def test_local_bike_sharing_backend_acceptance(tmp_path: Path) -> None:
    source = os.environ.get("GLASSBOX_BIKE_HOUR_CSV")
    if source is None or not Path(source).is_file():
        pytest.skip("set GLASSBOX_BIKE_HOUR_CSV for local real-data acceptance")
    table = pacsv.read_csv(source)
    home, metadata, queue, project_id, scan_id, plan_id = _workflow(
        tmp_path, table=table, target="cnt", active=("casual", "registered", "hr")
    )
    scan, _ = verify_scan_artifact(home, scan_id)
    finding = next(
        item
        for item in scan.findings
        if item.detector == "target_arithmetic_identity"
        and set(item.columns) == {"casual", "registered"}
    )
    assert finding.evidence["rows_eligible"] == 17_379
    assert finding.evidence["rows_matching"] == 17_379
    base_path = home / "plans" / f"{plan_id}.yaml"
    original = base_path.read_bytes()
    request = LeakageDecisionRequest(
        project_id=project_id,
        scan_id=scan_id,
        finding_id=finding.finding_id,
        base_plan_id=plan_id,
        base_plan_identity=plan_identity(load_plan(base_path)),
        decision="exclude_features",
        selected_columns=("casual", "registered"),
        reason="Components unavailable at prediction time",
        idempotency_key="bike-review",
    )
    result = record_leakage_decision(
        home=home, jobs=queue, metadata=metadata, request=request
    )
    assert base_path.read_bytes() == original
    assert result.proposed_plan_path is not None
    proposed = load_plan(result.proposed_plan_path)
    assert proposed.configurations["random_forest"].preprocessing.included_columns == [
        "hr"
    ]
    assert proposed.approval.status == "pending"
    approved = _approve_with_existing_cli(home, result.proposed_plan_path)
    assert approved.approval.status == "approved"
    assert compile_training_ir(approved, "random_forest")
    assert (
        metadata.ledger_store_for(scan_id).list_for_run(scan_id)[0].decision
        == "exclude_features"
    )
    print(
        f"bike dataset={scan.dataset_fingerprint} scan={scan_id} "
        f"finding={finding.finding_id} rows={finding.evidence['rows_matching']} "
        f"plan={result.proposed_plan_identity}"
    )
    metadata.close()


@pytest.mark.postgresql
def test_postgresql_queue_with_sqlite_decision_transaction(tmp_path: Path) -> None:
    configured = os.environ.get("GLASSBOX_TEST_POSTGRES_URL")
    if not configured:
        pytest.skip("set GLASSBOX_TEST_POSTGRES_URL for PostgreSQL acceptance")
    admin_url = make_url(normalize_postgresql_url(configured))
    schema = f"glassbox_leakage_{uuid4().hex}"
    admin = create_engine(admin_url, connect_args={"connect_timeout": 5})
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = admin_url.update_query_dict({"options": f"-csearch_path={schema}"})
    queue: PostgreSQLJobQueue | None = None
    try:
        queue = PostgreSQLJobQueue.connect(
            isolated.render_as_string(hide_password=False)
        )
        home, metadata, jobs, project_id, scan_id, plan_id = _workflow(
            tmp_path, queue=queue
        )
        result = record_leakage_decision(
            home=home,
            jobs=jobs,
            metadata=metadata,
            request=_request(home, project_id, scan_id, plan_id),
        )
        assert result.proposed_plan_path is not None
        assert result.ledger_sequence == 1
        metadata.close()
    finally:
        if queue is not None:
            queue.close()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
