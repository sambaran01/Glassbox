"""Versioned HTTP API over the existing durable job queue."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC
from pathlib import Path
from typing import Annotated, Any, Literal, cast

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from glassbox.api.artifacts import (
    ArtifactAccessError,
    create_package_archive,
    get_job_artifact,
    list_job_artifacts,
)
from glassbox.api.config import ServiceConfig
from glassbox.core.settings import Settings
from glassbox.core.staging import publish_file_no_replace
from glassbox.ingest.formats import detect_format
from glassbox.leakage.models import ScanLimits
from glassbox.orchestration.jobs import Job, JobQueue, JobStatus
from glassbox.orchestration.leakage_artifacts import verify_scan_artifact
from glassbox.orchestration.leakage_decisions import (
    LeakageDecisionRequest,
    StaleLeakageScanError,
    leakage_revision_state,
    list_leakage_decisions,
    preview_leakage_plan_revision,
    record_leakage_decision,
)
from glassbox.orchestration.leakage_job import (
    LeakageScanPayload,
    verify_training_job_execution,
)
from glassbox.orchestration.leakage_workspace import (
    StaleProjectPlanError,
    current_project_plan,
    select_project_plan,
    validate_project_plan,
)
from glassbox.orchestration.metadata.factory import open_metadata_store
from glassbox.orchestration.metadata.protocol import MetadataStore
from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.orchestration.queue_factory import QueueHandle, open_job_queue
from glassbox.orchestration.worker import validate_job_payload

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_DATASET_ID = re.compile(r"^[0-9a-fA-F]{8,64}$")
_EXPERIMENT_ID = re.compile(r"^EXP-\d{4}-\d{5}$")
_PROJECT_ID = re.compile(r"^[0-9a-f]{32}$")
_SAFE_RESULT_FIELDS = {
    "schema_version",
    "operation",
    "status",
    "attempt",
    "wall_seconds",
    "peak_rss_mb",
    "verification_status",
    "achieved_tier",
}
_SAFE_SCHEMA_BYTES = 1024 * 1024


class _BodyLimitExceeded(Exception):
    pass


class _BodyLimitMiddleware:
    """Reject oversized bodies while the ASGI server is still streaming them."""

    def __init__(
        self,
        app: Any,
        *,
        request_limit: int,
        upload_limit: int,
    ) -> None:
        self.app = app
        self.request_limit = request_limit
        self.upload_limit = upload_limit

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        maximum = (
            self.upload_limit + 64 * 1024
            if path == "/api/v1/datasets/upload"
            else self.request_limit
        )
        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > maximum:
                    await self._reject(send)
                    return
            except ValueError:
                await self._reject(send)
                return
        received = 0

        async def bounded_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > maximum:
                    raise _BodyLimitExceeded
            return cast(dict[str, Any], message)

        try:
            await self.app(scope, bounded_receive, send)
        except _BodyLimitExceeded:
            await self._reject(send)

    @staticmethod
    async def _reject(send: Any) -> None:
        payload = json.dumps(
            _error("request_too_large", "Request body exceeds the configured limit.")
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": payload})


class JobSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=1, max_length=80)
    payload: dict[str, Any]
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    max_attempts: int = Field(default=1, ge=1, le=5)


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_prefix: str = Field(pattern=r"^[0-9a-fA-F]{8,64}$")
    target: str = Field(min_length=1, max_length=256)
    exclude_columns: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=128
    )

    @model_validator(mode="after")
    def validate_exclusions(self) -> PlanRequest:
        if len(set(self.exclude_columns)) != len(self.exclude_columns):
            raise ValueError("exclude_columns must not contain duplicates")
        if self.target in self.exclude_columns:
            raise ValueError("the target cannot be excluded")
        return self


class PlanApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_identity: str = Field(pattern=r"^[0-9a-f]{64}$")


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    dataset_hash: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    target: str | None = Field(default=None, min_length=1, max_length=256)


class ProjectUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    target: str | None = Field(default=None, min_length=1, max_length=256)


class ProjectPlanSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    plan_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_current_identity: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )


class ProjectLeakageScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limits: ScanLimits = Field(default_factory=ScanLimits)
    training_job_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class LeakageReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["exclude_features", "dismiss", "acknowledge", "expected"]
    selected_columns: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=128
    )
    reason: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def validate_action(self) -> LeakageReviewRequest:
        if self.decision == "exclude_features":
            if not self.selected_columns or len(self.selected_columns) != len(
                set(self.selected_columns)
            ):
                raise ValueError("select one or more unique predictor columns")
        elif self.selected_columns:
            raise ValueError("only feature exclusion may select columns")
        if self.reason is not None and not self.reason.strip():
            raise ValueError("reason cannot be blank")
        return self


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: str | None = Field(default=None, pattern=r"^(T1|T2|T3)$")
    execute_generated_code: bool = False
    dataset: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{8,64}$")


def _error(code: str, message: str, details: object | None = None) -> dict[str, object]:
    body: dict[str, object] = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return {"error": body}


def _job_document(job: Job) -> dict[str, object]:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status.value,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
        "attempts": job.attempts,
        "progress": job.progress,
        "failure_reason": job.failure_reason,
        "cancel_requested": job.cancel_requested,
    }


def _verified_project_scan(
    *, home: Path, jobs: JobQueue, project_id: str, scan_id: str
) -> tuple[Job, LeakageScanPayload, Any, dict[str, Any]]:
    """Resolve one completed project scan and verify its immutable artifact."""
    if not _PROJECT_ID.fullmatch(project_id) or not _JOB_ID.fullmatch(scan_id):
        raise LookupError("scan was not found")
    job = jobs.get(scan_id)
    if job is None or job.kind != "leakage_scan":
        raise LookupError("scan was not found")
    payload = LeakageScanPayload.model_validate(job.payload)
    if payload.project_id != project_id:
        raise LookupError("scan was not found")
    if job.status is not JobStatus.SUCCEEDED:
        raise RuntimeError("scan has not completed successfully")
    manifest_hash = (job.result or {}).get("artifact_manifest_sha256")
    if not isinstance(manifest_hash, str) or not re.fullmatch(
        r"[0-9a-f]{64}", manifest_hash
    ):
        raise ValueError("completed scan is missing artifact verification metadata")
    scan, provenance = verify_scan_artifact(
        home,
        scan_id,
        expected_project_id=project_id,
        expected_dataset_fingerprint=payload.dataset_fingerprint,
        expected_manifest_sha256=manifest_hash,
    )
    execution_evidence = provenance.get("execution_evidence")
    execution_binding_matches = (
        isinstance(execution_evidence, dict)
        and execution_evidence.get("training_job_id") == payload.training_job_id
        and (
            payload.training_job_id is None
            or execution_evidence.get("status") == "verified_execution"
        )
    )
    # Earlier verified scan artifacts predate the execution-evidence summary.
    legacy_pretraining_scan = (
        payload.training_job_id is None and execution_evidence is None
    )
    if (
        provenance.get("request_identity") != payload.request_identity()
        or provenance.get("plan_identity") != payload.plan_identity
        or scan.schema_fingerprint != payload.schema_fingerprint
        or scan.target != payload.target
        or scan.task != payload.task
        or not (execution_binding_matches or legacy_pretraining_scan)
    ):
        raise ValueError("scan provenance does not match its durable request")
    return job, payload, scan, provenance


def _verified_project_training_runs(
    *,
    home: Path,
    jobs: JobQueue,
    project_id: str,
    plan_id: str,
    plan_identity: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    target: str,
    task: Literal["regression", "binary_classification", "multiclass_classification"],
    limit: int,
) -> dict[str, object]:
    """List successful runs bound to the exact selected plan and verified package."""
    if not _JOB_ID.fullmatch(plan_id):
        raise ValueError("selected plan identity is invalid")
    expected_path = home / "plans" / f"{plan_id}.yaml"
    if expected_path.is_symlink() or not expected_path.is_file():
        raise ValueError("selected plan file is unavailable")
    expected_path = expected_path.resolve(strict=True)
    eligible: list[dict[str, object]] = []
    unsupported = 0
    candidate_limit = min(limit, 100)
    candidates = jobs.list(limit=candidate_limit)
    for job in candidates:
        if job.kind != "training" or job.status is not JobStatus.SUCCEEDED:
            continue
        raw_plan_path = job.payload.get("plan_path")
        if not isinstance(raw_plan_path, str):
            continue
        source_plan = Path(raw_plan_path).expanduser()
        try:
            same_plan = (
                not source_plan.is_symlink()
                and source_plan.resolve(strict=True) == expected_path
            )
        except OSError:
            same_plan = False
        if not same_plan:
            continue
        payload = LeakageScanPayload(
            project_id=project_id,
            dataset_fingerprint=dataset_fingerprint,
            schema_fingerprint=schema_fingerprint,
            target=target,
            task=task,
            plan_job_id=plan_id,
            plan_identity=plan_identity,
            training_job_id=job.id,
        )
        try:
            execution = verify_training_job_execution(home, payload, job)
        except (OSError, ValueError):
            unsupported += 1
            continue
        eligible.append(
            {
                "training_job_id": job.id,
                "created_at": job.created_at.isoformat(),
                "plan_identity": plan_identity,
                "dataset_fingerprint": dataset_fingerprint,
                "split_identity": execution.manifest.split.split_identity,
                "generator_backend": execution.manifest.generator_backend,
                "pipeline_event_count": execution.manifest.event_count,
            }
        )
    eligible.sort(
        key=lambda item: (str(item["created_at"]), str(item["training_job_id"])),
        reverse=True,
    )
    return {
        "plan_id": plan_id,
        "plan_identity": plan_identity,
        "items": eligible,
        "unsupported_successful_runs": unsupported,
        "results_limited": len(candidates) == candidate_limit,
        "candidate_limit": candidate_limit,
    }


def _safe_home_path(value: str, home: Path, *, field: str) -> Path:
    candidate = Path(value).expanduser()
    lexical = candidate.absolute()
    current = lexical
    while current != current.parent:
        if current.is_symlink():
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "invalid_job_payload", f"{field} cannot traverse a symlink"
                ),
            )
        if current == home:
            break
        current = current.parent
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(home):
        raise HTTPException(
            status_code=422,
            detail=_error(
                "invalid_job_payload", f"{field} must be under GLASSBOX_HOME"
            ),
        )
    return resolved


def _registered_dataset_schema(
    home: Path, dataset_hash: object
) -> tuple[list[dict[str, object]], str]:
    """Read bounded registered column metadata for dataset detail responses."""
    if (
        not isinstance(dataset_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", dataset_hash) is None
    ):
        return [], "unavailable"
    try:
        schema_path = _safe_home_path(
            str(home / "datasets" / dataset_hash / "schema.json"),
            home,
            field="dataset schema",
        )
        if schema_path.stat().st_size > _SAFE_SCHEMA_BYTES:
            return [], "too_large"
        document = json.loads(schema_path.read_text(encoding="utf-8"))
    except (HTTPException, OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return [], "unavailable"

    raw_columns = document.get("columns") if isinstance(document, dict) else None
    if not isinstance(raw_columns, list):
        return [], "unavailable"
    columns: list[dict[str, object]] = []
    for column in raw_columns:
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        logical_type = column.get("logical_type")
        if not isinstance(name, str) or not isinstance(logical_type, str):
            continue
        nullable = column.get("nullable")
        columns.append(
            {
                "name": name,
                "logical_type": logical_type,
                "nullable": nullable if isinstance(nullable, bool) else None,
            }
        )
    return columns, "available"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _training_jobs_for_experiment(
    jobs: list[Job], experiment_id: str, home: Path
) -> list[dict[str, object]]:
    """Find only training jobs whose verified package records this experiment."""
    from glassbox.artifacts.package import verify_manifest

    matches: list[dict[str, object]] = []
    for job in jobs:
        if (
            job.kind != "training"
            or job.status is not JobStatus.SUCCEEDED
            or job.result is None
        ):
            continue
        raw_package = job.result.get("package_path")
        if not isinstance(raw_package, str):
            continue
        try:
            package = _safe_home_path(raw_package, home, field="package_path")
            experiment_record = _safe_home_path(
                str(package / "metadata" / "experiment.json"),
                home,
                field="experiment metadata",
            )
            if not package.is_dir() or experiment_record.stat().st_size > 64 * 1024:
                continue
            detail = json.loads(experiment_record.read_text(encoding="utf-8"))
        except (HTTPException, OSError, UnicodeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(detail, dict) or detail.get("experiment_id") != experiment_id:
            continue
        if verify_manifest(package):
            continue
        matches.append(_job_document(job))
    return matches


def _ingestion_dataset_summary(
    job: Job, metadata: MetadataStore, home: Path, max_source_bytes: int
) -> dict[str, object] | None:
    """Resolve a completed ingest result to its registered content identity."""
    if job.result is None:
        return None
    raw_path = job.result.get("input_path")
    if not isinstance(raw_path, str):
        return None
    try:
        source = _safe_home_path(raw_path, home, field="input_path")
    except HTTPException:
        return None
    if not source.is_file():
        return None
    try:
        source_size = source.stat().st_size
    except OSError:
        return None
    if source_size > max_source_bytes:
        return None
    try:
        source_digest = _sha256_file(source)
        versions = [
            row
            for row in metadata.list_datasets()
            if row.get("source_sha256") == source_digest
        ]
    except (OSError, RuntimeError):
        return None
    if len(versions) != 1:
        return None

    version = versions[0]
    dataset_hash = version.get("dataset_hash")
    if (
        not isinstance(dataset_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", dataset_hash) is None
    ):
        return None
    dataset_root = home / "datasets" / dataset_hash
    try:
        schema_path = _safe_home_path(
            str(dataset_root / "schema.json"), home, field="dataset schema"
        )
        metadata_path = _safe_home_path(
            str(dataset_root / "metadata.json"), home, field="dataset metadata"
        )
        if (
            schema_path.stat().st_size > _SAFE_SCHEMA_BYTES
            or metadata_path.stat().st_size > _SAFE_SCHEMA_BYTES
        ):
            return None
        schema_document = json.loads(schema_path.read_text(encoding="utf-8"))
        stored_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (HTTPException, OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return None

    raw_columns = (
        schema_document.get("columns") if isinstance(schema_document, dict) else None
    )
    columns: list[dict[str, object]] = []
    if isinstance(raw_columns, list):
        for column in raw_columns[:200]:
            if not isinstance(column, dict):
                continue
            name, logical_type, nullable = (
                column.get("name"),
                column.get("logical_type"),
                column.get("nullable"),
            )
            if isinstance(name, str) and isinstance(logical_type, str):
                columns.append(
                    {
                        "name": name[:256],
                        "logical_type": logical_type[:80],
                        "nullable": nullable if isinstance(nullable, bool) else None,
                    }
                )

    report = stored_metadata.get("ingest_report", {})
    if not isinstance(report, dict):
        report = {}
    warnings: list[str] = []
    malformed_rows = report.get("malformed_rows")
    footer_rows = report.get("footer_rows")
    if isinstance(malformed_rows, int) and malformed_rows > 0:
        warnings.append(
            f"{malformed_rows} malformed row(s) were reported during ingestion."
        )
    if isinstance(footer_rows, int) and footer_rows > 0:
        warnings.append(f"{footer_rows} trailing footer row(s) were detected.")
    raw_decisions = report.get("decisions", [])
    decisions: list[dict[str, object]] = []
    if isinstance(raw_decisions, list):
        for decision in raw_decisions[:50]:
            if not isinstance(decision, dict):
                continue
            entry = {
                key: decision[key]
                for key in (
                    "subject",
                    "decision",
                    "reasons",
                    "evidence",
                    "confidence",
                    "alternatives",
                )
                if key in decision
            }
            decisions.append(entry)

    name = job.result.get("source_name")
    if not isinstance(name, str) or not name.strip():
        name = version.get("name")
    format_name = report.get("format")
    if not isinstance(format_name, str):
        format_name = source.suffix.lower().lstrip(".")
    return {
        "id": version.get("id"),
        "dataset_hash": dataset_hash,
        "schema_hash": version.get("schema_hash"),
        "name": str(name)[:255],
        "rows": version.get("rows"),
        "columns": version.get("columns"),
        "format": format_name,
        "source_size_bytes": source_size,
        "stored_size_bytes": version.get("size_bytes"),
        "schema": columns,
        "schema_truncated": len(raw_columns) > 200
        if isinstance(raw_columns, list)
        else False,
        "warnings": warnings,
        "ingestion_decisions": decisions,
    }


def _event_id(job: Job) -> str:
    updated = job.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    snapshot = json.dumps(
        {"job": _job_document(job), "progress": job.progress},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        allow_nan=False,
    )
    digest = hashlib.sha256(snapshot.encode("utf-8")).hexdigest()[:16]
    timestamp = updated.astimezone(UTC).isoformat(timespec="microseconds")
    return f"{job.id}:{timestamp}:{digest}"


def create_app(
    config: ServiceConfig,
    *,
    queue: JobQueue | None = None,
    metadata: MetadataStore | None = None,
) -> FastAPI:
    """Create an isolated app; API instances never start worker processes."""
    owned_queue: QueueHandle | None = None
    if queue is None:
        owned_queue = open_job_queue(config.settings)
        queue = owned_queue.queue
    config.home.mkdir(parents=True, exist_ok=True)
    uploads = config.home / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    if uploads.is_symlink() or not uploads.resolve().is_relative_to(config.home):
        if owned_queue is not None:
            owned_queue.close_callback()
        raise ValueError(
            "upload directory must be an owned directory under GLASSBOX_HOME"
        )
    owned_metadata_store: SQLAlchemyMetadataStore | None = None
    if metadata is None:
        owned_metadata_store = open_metadata_store(config.settings)
        metadata = owned_metadata_store

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owned_metadata_store is not None:
            owned_metadata_store.close()
        if owned_queue is not None:
            owned_queue.close_callback()

    app = FastAPI(title="Glassbox Service", version="1", lifespan=lifespan)
    app.state.config = config
    app.state.queue = queue
    app.state.metadata = metadata
    app.state.uploads = uploads
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=config.cors_allow_credentials,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Idempotency-Key", "Last-Event-ID"],
    )

    app.add_middleware(
        _BodyLimitMiddleware,
        request_limit=config.max_request_bytes,
        upload_limit=config.upload_limit_bytes,
    )

    async def enqueue(
        request: Request,
        kind: str,
        payload: dict[str, object],
        *,
        idempotency_key: str | None = None,
        max_attempts: int = 1,
        retry_safe: bool = False,
    ) -> Job:
        try:
            return await run_in_threadpool(
                request.app.state.queue.submit,
                kind,
                payload,
                idempotency_key=idempotency_key,
                max_attempts=max_attempts,
                retry_safe=retry_safe,
                schema_version=1,
            )
        except ValueError as exc:
            conflict = idempotency_key is not None and "idempotency" in str(exc).lower()
            raise HTTPException(
                status_code=409 if conflict else 422,
                detail=_error(
                    "idempotency_conflict" if conflict else "invalid_job_payload",
                    "The job could not be submitted.",
                ),
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=_error(
                    "backend_unavailable", "The configured job backend is unavailable."
                ),
            ) from exc

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            {"location": [str(part) for part in error["loc"]], "message": error["msg"]}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error(
                "request_validation_error", "The request is invalid.", issues
            ),
        )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            body = detail
        else:
            code = {
                400: "malformed_request",
                404: "not_found",
                409: "conflict",
                413: "upload_too_large",
                422: "validation_error",
                429: "request_limited",
                503: "backend_unavailable",
            }.get(exc.status_code, "request_failed")
            body = _error(code, str(detail))
        return JSONResponse(
            status_code=exc.status_code, content=body, headers=exc.headers
        )

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "glassbox"}

    @app.get("/api/v1/ready")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await run_in_threadpool(request.app.state.queue.list, limit=1)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=_error(
                    "backend_unavailable", "The configured job backend is unavailable."
                ),
            ) from exc
        return {"status": "ready", "queue": config.settings.job_backend}

    @app.post("/api/v1/jobs", status_code=status.HTTP_202_ACCEPTED)
    async def submit_job(
        body: JobSubmission,
        request: Request,
        idempotency_header: Annotated[
            str | None, Header(alias="Idempotency-Key")
        ] = None,
    ) -> JSONResponse:
        if (
            idempotency_header
            and body.idempotency_key
            and idempotency_header != body.idempotency_key
        ):
            raise HTTPException(
                status_code=400,
                detail=_error("malformed_request", "Idempotency keys disagree."),
            )
        key = idempotency_header or body.idempotency_key
        try:
            payload = validate_job_payload(body.kind, body.payload)
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "invalid_job_payload",
                    "The submitted job payload is invalid.",
                    str(exc),
                ),
            ) from exc
        for field in ("input_path", "output_path", "package_path", "plan_path"):
            value = payload.get(field)
            if value is not None:
                payload[field] = str(
                    _safe_home_path(str(value), config.home, field=field)
                )
        if body.kind == "eda":
            prefix = str(payload["dataset_prefix"])
            if (
                len(
                    await run_in_threadpool(
                        request.app.state.metadata.find_versions_by_prefix, prefix
                    )
                )
                != 1
            ):
                raise HTTPException(
                    status_code=404,
                    detail=_error(
                        "dataset_not_found",
                        "The referenced dataset is unknown or ambiguous.",
                    ),
                )
        job = await enqueue(
            request,
            body.kind,
            payload,
            idempotency_key=key,
            max_attempts=body.max_attempts,
        )
        document = _job_document(job)
        document["status_url"] = f"/api/v1/jobs/{job.id}"
        document["events_url"] = f"/api/v1/jobs/{job.id}/events"
        return JSONResponse(status_code=202, content=document)

    @app.get("/api/v1/jobs")
    async def list_jobs(request: Request, limit: int = 100) -> list[dict[str, object]]:
        if not 1 <= limit <= config.max_jobs_per_request:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_limit", "limit is outside the supported range."),
            )
        jobs = await run_in_threadpool(request.app.state.queue.list, limit=limit)
        return [_job_document(job) for job in jobs]

    @app.get("/api/v1/jobs/{job_id}")
    async def get_job(job_id: str, request: Request) -> dict[str, object]:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        job = await run_in_threadpool(request.app.state.queue.get, job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        return _job_document(job)

    @app.get("/api/v1/jobs/{job_id}/artifacts")
    async def get_job_artifacts(job_id: str, request: Request) -> dict[str, object]:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        job = await run_in_threadpool(request.app.state.queue.get, job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        try:
            artifacts = await run_in_threadpool(list_job_artifacts, job, config.home)
        except ArtifactAccessError as exc:
            raise HTTPException(
                status_code=exc.status_code, detail=_error(exc.code, exc.message)
            ) from exc
        return {
            "job_id": job.id,
            "artifacts": [item.document(job.id) for item in artifacts],
            "pickle_export": {
                "available": False,
                "message": (
                    "Pickle export is not created for jobs or exposed by this service. "
                    "Use the CLI to explicitly export a compatible, trusted package."
                ),
            }
            if job.kind == "training"
            else None,
        }

    @app.get("/api/v1/jobs/{job_id}/artifacts/{artifact_id}")
    async def download_job_artifact(
        job_id: str, artifact_id: str, request: Request
    ) -> FileResponse:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        job = await run_in_threadpool(request.app.state.queue.get, job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        try:
            artifact = await run_in_threadpool(
                get_job_artifact, job, config.home, artifact_id
            )
            path = artifact.path
            if artifact.package_root is not None:
                path = await run_in_threadpool(
                    create_package_archive, artifact.package_root, config.home
                )
            if path is None or not path.is_file():
                raise ArtifactAccessError(
                    "artifact_unavailable", "Artifact is unavailable."
                )
        except ArtifactAccessError as exc:
            raise HTTPException(
                status_code=exc.status_code, detail=_error(exc.code, exc.message)
            ) from exc
        except OSError as exc:
            raise HTTPException(
                status_code=503,
                detail=_error(
                    "artifact_unavailable", "The artifact could not be read right now."
                ),
            ) from exc
        headers = {"Cache-Control": "no-store"}
        if artifact.identity_sha256 is not None:
            headers["X-Glassbox-Artifact-Identity"] = artifact.identity_sha256
        background = (
            BackgroundTask(path.unlink, missing_ok=True)
            if artifact.package_root is not None
            else None
        )
        return FileResponse(
            path,
            media_type=artifact.media_type,
            filename=artifact.filename,
            headers=headers,
            background=background,
        )

    @app.post("/api/v1/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, request: Request) -> dict[str, object]:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        try:
            job = await run_in_threadpool(request.app.state.queue.cancel, job_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("invalid_job_state", "This job cannot be cancelled."),
            ) from exc
        return _job_document(job)

    @app.get("/api/v1/jobs/{job_id}/result")
    async def get_result(job_id: str, request: Request) -> dict[str, object]:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        job = await run_in_threadpool(request.app.state.queue.get, job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        if job.status is not JobStatus.SUCCEEDED or job.result is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "result_unavailable", "A successful job result is not available."
                ),
            )
        result = {
            key: value
            for key, value in job.result.items()
            if key in _SAFE_RESULT_FIELDS
        }
        result["job_id"] = job.id
        result["kind"] = job.kind
        if job.kind == "ingest":
            dataset = await run_in_threadpool(
                _ingestion_dataset_summary,
                job,
                request.app.state.metadata,
                config.home,
                config.upload_limit_bytes,
            )
            result["dataset"] = dataset
            result["dataset_status"] = (
                "available" if dataset is not None else "unavailable"
            )
            if dataset is None:
                result["dataset_message"] = (
                    "The registered dataset could not be resolved from the "
                    "stored ingestion input."
                )
        return result

    @app.get("/api/v1/results/{result_kind}/{job_id}")
    async def typed_result(
        result_kind: str, job_id: str, request: Request
    ) -> dict[str, object]:
        expected_kind = {
            "eda": "eda",
            "training": "training",
            "verification": "verification",
            "prediction": "prediction",
        }.get(result_kind)
        if expected_kind is None or not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404,
                detail=_error("result_not_found", "Result was not found."),
            )
        job = await run_in_threadpool(request.app.state.queue.get, job_id)
        if job is None or job.kind != expected_kind:
            raise HTTPException(
                status_code=404,
                detail=_error("result_not_found", "Result was not found."),
            )
        if job.status is not JobStatus.SUCCEEDED or job.result is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "result_unavailable", "A successful result is not available."
                ),
            )
        result = {
            key: value
            for key, value in job.result.items()
            if key in _SAFE_RESULT_FIELDS
        }
        artifact: object | None = None
        path_field = {
            "eda": "evidence_path",
            "training": "package_path",
            "verification": "verification_report",
            "prediction": "prediction_path",
        }[result_kind]
        raw_path = job.result.get(path_field)
        if isinstance(raw_path, str):
            path = _safe_home_path(raw_path, config.home, field=path_field)
            try:
                if result_kind == "training":
                    from glassbox.artifacts.package import verify_manifest

                    failures = await run_in_threadpool(verify_manifest, path)
                    if failures:
                        raise HTTPException(
                            status_code=409,
                            detail=_error(
                                "package_integrity_failure",
                                "The result package failed manifest verification.",
                            ),
                        )
                    metrics_path = path / "metrics.json"
                    if metrics_path.stat().st_size > 1024 * 1024:
                        raise HTTPException(
                            status_code=413,
                            detail=_error(
                                "result_too_large",
                                "Training summary exceeds the response limit.",
                            ),
                        )
                    artifact = json.loads(metrics_path.read_text(encoding="utf-8"))
                elif result_kind == "prediction":
                    if path.stat().st_size > 1024 * 1024:
                        raise HTTPException(
                            status_code=413,
                            detail=_error(
                                "result_too_large",
                                "Prediction output exceeds the response limit.",
                            ),
                        )
                    text = path.read_text(encoding="utf-8-sig")
                    rows = list(csv.DictReader(io.StringIO(text)))[:100]
                    artifact = {"rows": rows, "truncated": len(rows) == 100}
                else:
                    if path.stat().st_size > 1024 * 1024:
                        raise HTTPException(
                            status_code=413,
                            detail=_error(
                                "result_too_large", "Result exceeds the response limit."
                            ),
                        )
                    artifact = json.loads(path.read_text(encoding="utf-8"))
            except HTTPException:
                raise
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                raise HTTPException(
                    status_code=404,
                    detail=_error(
                        "result_artifact_unavailable", "Result artifact is unavailable."
                    ),
                ) from exc
        result["job_id"] = job.id
        result["artifact"] = artifact
        return result

    @app.get("/api/v1/datasets")
    async def list_datasets(
        request: Request, limit: int = 100
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= config.max_jobs_per_request:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_limit", "limit is outside the supported range."),
            )
        rows = await run_in_threadpool(request.app.state.metadata.list_datasets)
        safe_rows = []
        for row in rows[:limit]:
            safe_rows.append(
                {
                    key: row.get(key)
                    for key in (
                        "id",
                        "dataset_hash",
                        "schema_hash",
                        "rows",
                        "columns",
                        "size_bytes",
                        "name",
                        "created_at",
                    )
                    if key in row
                }
            )
        return safe_rows

    @app.get("/api/v1/projects")
    async def list_projects(request: Request) -> list[dict[str, object]]:
        return await run_in_threadpool(request.app.state.metadata.list_projects)

    def validate_project_target(dataset_hash: str, target: str | None) -> None:
        if target is None:
            return
        schema_path = _safe_home_path(
            str(config.home / "datasets" / dataset_hash / "schema.json"),
            config.home,
            field="dataset schema",
        )
        try:
            if schema_path.stat().st_size > _SAFE_SCHEMA_BYTES:
                raise ValueError("dataset schema exceeds the safe inspection limit")
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "dataset_schema_unavailable",
                    "The registered dataset schema is unavailable "
                    "for target validation.",
                ),
            ) from exc
        columns = schema.get("columns") if isinstance(schema, dict) else None
        known = (
            {
                column.get("name")
                for column in columns
                if isinstance(column, dict) and isinstance(column.get("name"), str)
            }
            if isinstance(columns, list)
            else set()
        )
        if target not in known:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "unknown_target",
                    "The selected target is not present in the "
                    "registered dataset schema.",
                ),
            )

    @app.post("/api/v1/projects", status_code=status.HTTP_201_CREATED)
    async def create_project(
        body: ProjectCreateRequest, request: Request
    ) -> dict[str, object]:
        name = body.name.strip()
        if not name:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_project_name", "Project name cannot be blank."),
            )
        versions = await run_in_threadpool(
            request.app.state.metadata.find_versions_by_prefix, body.dataset_hash
        )
        if len(versions) != 1 or versions[0].get("dataset_hash") != body.dataset_hash:
            raise HTTPException(
                status_code=404,
                detail=_error("dataset_not_found", "Registered dataset was not found."),
            )
        validate_project_target(body.dataset_hash, body.target)
        try:
            return await run_in_threadpool(
                request.app.state.metadata.create_project,
                name=name,
                dataset_version_id=str(versions[0]["id"]),
                target=body.target,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("dataset_not_found", "Registered dataset was not found."),
            ) from exc

    @app.get("/api/v1/projects/{project_id}")
    async def get_project(project_id: str, request: Request) -> dict[str, object]:
        if not _PROJECT_ID.fullmatch(project_id):
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        project = await run_in_threadpool(
            request.app.state.metadata.get_project, project_id
        )
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        return cast(dict[str, object], project)

    @app.patch("/api/v1/projects/{project_id}")
    async def update_project(
        project_id: str, body: ProjectUpdateRequest, request: Request
    ) -> dict[str, object]:
        if not _PROJECT_ID.fullmatch(project_id):
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        fields = body.model_fields_set
        if not fields:
            raise HTTPException(
                status_code=400,
                detail=_error(
                    "empty_project_update",
                    "Provide a project name or target to update.",
                ),
            )
        current = await run_in_threadpool(
            request.app.state.metadata.get_project, project_id
        )
        if current is None:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        name = str(current["name"])
        target = current.get("target")
        if "name" in fields:
            name = (body.name or "").strip()
            if not name:
                raise HTTPException(
                    status_code=422,
                    detail=_error(
                        "invalid_project_name", "Project name cannot be blank."
                    ),
                )
        if "target" in fields:
            target = body.target
            validate_project_target(str(current["dataset_hash"]), body.target)
        try:
            return await run_in_threadpool(
                request.app.state.metadata.update_project,
                project_id,
                name=name,
                target=target if isinstance(target, str) else None,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            ) from exc

    def project_metadata(request: Request) -> SQLAlchemyMetadataStore:
        return cast(SQLAlchemyMetadataStore, request.app.state.metadata)

    async def require_project(project_id: str, request: Request) -> dict[str, object]:
        if not _PROJECT_ID.fullmatch(project_id):
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        project = await run_in_threadpool(
            request.app.state.metadata.get_project, project_id
        )
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        return cast(dict[str, object], project)

    @app.get("/api/v1/projects/{project_id}/plans")
    async def list_project_plans(
        project_id: str,
        request: Request,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, object]:
        project = await require_project(project_id, request)
        if not 1 <= limit <= 100 or not 0 <= offset <= 10_000:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_pagination", "Plan pagination is out of range."),
            )
        metadata = project_metadata(request)
        jobs = await run_in_threadpool(
            request.app.state.queue.list, limit=config.max_jobs_per_request
        )
        candidates: dict[str, dict[str, object]] = {}
        for job in jobs:
            if job.kind != "plan" or job.status is not JobStatus.SUCCEEDED:
                continue
            prefix = job.payload.get("dataset_prefix")
            if not isinstance(prefix, str) or not str(
                project["dataset_hash"]
            ).startswith(prefix.lower()):
                continue
            try:
                plan, identity, _ = await run_in_threadpool(
                    validate_project_plan,
                    home=config.home,
                    metadata=metadata,
                    jobs=request.app.state.queue,
                    project_id=project_id,
                    plan_id=job.id,
                )
            except (OSError, ValueError):
                continue
            task = next(iter(plan.configurations.values())).problem.task
            candidates[job.id] = {
                "plan_id": job.id,
                "plan_identity": identity,
                "approval_status": plan.approval.status,
                "target": project["target"],
                "task": task,
                "source": "generated",
                "created_at": job.created_at.isoformat(),
            }
        decisions = await run_in_threadpool(
            list_leakage_decisions, metadata, project_id, limit=1000
        )
        for decision in decisions:
            if not decision.proposed_plan_identity:
                continue
            plan_id = decision.decision_id[:32]
            try:
                plan, identity, _ = await run_in_threadpool(
                    validate_project_plan,
                    home=config.home,
                    metadata=metadata,
                    jobs=request.app.state.queue,
                    project_id=project_id,
                    plan_id=plan_id,
                    expected_identity=decision.proposed_plan_identity,
                )
            except (OSError, ValueError):
                continue
            task = next(iter(plan.configurations.values())).problem.task
            candidates[plan_id] = {
                "plan_id": plan_id,
                "plan_identity": identity,
                "approval_status": plan.approval.status,
                "target": project["target"],
                "task": task,
                "source": "leakage_revision",
                "decision_id": decision.decision_id,
                "created_at": decision.created_at.isoformat(),
            }
        ordered = sorted(
            candidates.values(),
            key=lambda item: (str(item["created_at"]), str(item["plan_id"])),
            reverse=True,
        )
        return {
            "items": ordered[offset : offset + limit],
            "limit": limit,
            "offset": offset,
            "total": len(ordered),
            "current_plan_id": project.get("current_plan_id"),
            "current_plan_identity": project.get("current_plan_identity"),
        }

    @app.get("/api/v1/projects/{project_id}/plans/current")
    async def get_current_project_plan(
        project_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        current = current_project_plan(project_metadata(request), project_id)
        if current is None:
            return {"selected": False, "project_id": project_id}
        try:
            plan, identity, revision_id = await run_in_threadpool(
                validate_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=str(current["plan_id"]),
                expected_identity=str(current["plan_identity"]),
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "stale_project_plan", "The selected project plan is stale."
                ),
            ) from exc
        return {
            "selected": True,
            "project_id": project_id,
            "plan_id": current["plan_id"],
            "plan_identity": identity,
            "revision_id": revision_id,
            "approval_status": plan.approval.status,
            "target": plan.configurations[
                next(iter(plan.configurations))
            ].problem.target,
            "task": plan.configurations[next(iter(plan.configurations))].problem.task,
            "plan": plan.model_dump(mode="json"),
        }

    @app.post("/api/v1/projects/{project_id}/plans/select")
    async def select_current_project_plan(
        project_id: str,
        body: ProjectPlanSelectionRequest,
        request: Request,
    ) -> dict[str, object]:
        await require_project(project_id, request)
        try:
            selected = await run_in_threadpool(
                select_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=body.plan_id,
                plan_identity_value=body.plan_identity,
                expected_current_identity=body.expected_current_identity,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            ) from exc
        except StaleProjectPlanError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("stale_plan_selection", str(exc)),
            ) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_project_plan", str(exc)),
            ) from exc
        project = await require_project(project_id, request)
        project.update(
            current_plan_id=selected["plan_id"],
            current_plan_identity=selected["plan_identity"],
            current_plan_revision_id=selected["revision_id"],
        )
        return project

    @app.get("/api/v1/projects/{project_id}/plans/{plan_id}")
    async def get_project_plan(
        project_id: str, plan_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        try:
            plan, identity, revision_id = await run_in_threadpool(
                validate_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=plan_id,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            ) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("project_plan_not_found", "Plan is unavailable."),
            ) from exc
        return {
            "plan_id": plan_id,
            "plan_identity": identity,
            "revision_id": revision_id,
            "approval_status": plan.approval.status,
            "plan": plan.model_dump(mode="json"),
        }

    @app.get("/api/v1/projects/{project_id}/leakage/training-runs")
    async def list_project_leakage_training_runs(
        project_id: str, request: Request
    ) -> dict[str, object]:
        project = await require_project(project_id, request)
        selected = current_project_plan(project_metadata(request), project_id)
        if selected is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_selection_required",
                    "Select a plan before resolving training provenance.",
                ),
            )
        try:
            plan, identity, _ = await run_in_threadpool(
                validate_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=str(selected["plan_id"]),
                expected_identity=str(selected["plan_identity"]),
            )
            first = next(iter(plan.configurations.values()))
            return await run_in_threadpool(
                _verified_project_training_runs,
                home=config.home,
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=str(selected["plan_id"]),
                plan_identity=identity,
                dataset_fingerprint=str(project["dataset_hash"]),
                schema_fingerprint=str(project["schema_hash"]),
                target=first.problem.target,
                task=first.problem.task,
                limit=min(config.max_jobs_per_request, 100),
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "stale_project_plan",
                    "Refresh the selected plan before resolving training provenance.",
                ),
            ) from exc

    @app.post(
        "/api/v1/projects/{project_id}/leakage/scans",
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def submit_project_leakage_scan(
        project_id: str,
        body: ProjectLeakageScanRequest,
        request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> JSONResponse:
        project = await require_project(project_id, request)
        current = current_project_plan(project_metadata(request), project_id)
        if current is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_selection_required", "Select a validated plan first."
                ),
            )
        try:
            plan, identity, _ = await run_in_threadpool(
                validate_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=str(current["plan_id"]),
                expected_identity=str(current["plan_identity"]),
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "stale_project_plan", "Select or refresh the project plan."
                ),
            ) from exc
        config_values = tuple(plan.configurations.values())
        target = config_values[0].problem.target
        task = config_values[0].problem.task
        active = {
            column
            for item in config_values
            for column in item.preprocessing.included_columns
        }
        excluded = tuple(sorted(set(plan.dataset.columns) - active - {target}))
        payload = LeakageScanPayload(
            project_id=project_id,
            dataset_fingerprint=str(project["dataset_hash"]),
            schema_fingerprint=str(project["schema_hash"]),
            target=target,
            task=task,
            excluded_predictors=excluded,
            plan_job_id=str(current["plan_id"]),
            plan_identity=identity,
            training_job_id=body.training_job_id,
            limits=body.limits,
        )
        if body.training_job_id is not None:
            try:
                await run_in_threadpool(
                    verify_training_job_execution,
                    config.home,
                    payload,
                    request.app.state.queue.get(body.training_job_id),
                )
            except (OSError, ValueError) as exc:
                raise HTTPException(
                    status_code=409,
                    detail=_error(
                        "execution_provenance_unavailable",
                        "The selected run is not verifiable for this dataset and plan.",
                    ),
                ) from exc
        try:
            job = await enqueue(
                request,
                "leakage_scan",
                validate_job_payload("leakage_scan", payload.model_dump(mode="json")),
                idempotency_key=idempotency_key,
                max_attempts=2,
                retry_safe=True,
            )
        except HTTPException:
            raise
        document = _job_document(job)
        document["events_url"] = f"/api/v1/jobs/{job.id}/events"
        document["scan_url"] = f"/api/v1/projects/{project_id}/leakage/scans/{job.id}"
        document["plan_identity"] = identity
        document["training_job_id"] = body.training_job_id
        return JSONResponse(status_code=202, content=document)

    @app.get("/api/v1/projects/{project_id}/leakage/scans")
    async def list_project_leakage_scans(
        project_id: str,
        request: Request,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if not 1 <= limit <= 100 or not 0 <= offset <= 10_000:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_pagination", "Scan pagination is out of range."),
            )
        jobs = await run_in_threadpool(
            request.app.state.queue.list, limit=config.max_jobs_per_request
        )
        matches = []
        for job in jobs:
            if (
                job.kind != "leakage_scan"
                or job.payload.get("project_id") != project_id
            ):
                continue
            matches.append(_job_document(job))
        matches.sort(
            key=lambda item: (str(item["created_at"]), str(item["id"])), reverse=True
        )
        return {
            "items": matches[offset : offset + limit],
            "limit": limit,
            "offset": offset,
            "total": len(matches),
        }

    @app.get("/api/v1/projects/{project_id}/leakage/scans/{scan_id}")
    async def get_project_leakage_scan(
        project_id: str, scan_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        job = await run_in_threadpool(request.app.state.queue.get, scan_id)
        if (
            not _JOB_ID.fullmatch(scan_id)
            or job is None
            or job.kind != "leakage_scan"
            or job.payload.get("project_id") != project_id
        ):
            raise HTTPException(
                status_code=404,
                detail=_error("scan_not_found", "Leakage scan was not found."),
            )
        result: dict[str, object] = {"job": _job_document(job)}
        if job.status is not JobStatus.SUCCEEDED:
            result["coverage_status"] = "unavailable_until_success"
            return result
        try:
            _, payload, scan, provenance = await run_in_threadpool(
                _verified_project_scan,
                home=config.home,
                jobs=request.app.state.queue,
                project_id=project_id,
                scan_id=scan_id,
            )
        except (ValueError, OSError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "scan_artifact_invalid", "Verified scan evidence is unavailable."
                ),
            ) from exc
        statuses = [item.status.value for item in scan.coverage]
        result.update(
            {
                "dataset_fingerprint": payload.dataset_fingerprint,
                "schema_fingerprint": payload.schema_fingerprint,
                "target": scan.target,
                "task": scan.task,
                "plan_id": payload.plan_job_id,
                "plan_identity": payload.plan_identity,
                "scanner_version": str(provenance.get("scanner_version", "unknown")),
                "finding_count": len(scan.findings),
                "confirmed_count": sum(
                    item.status.value == "confirmed" for item in scan.findings
                ),
                "suspected_count": sum(
                    item.status.value
                    in {"strongly_suspected", "requires_domain_review"}
                    for item in scan.findings
                ),
                "inconclusive_count": sum(
                    item.status.value == "inconclusive" for item in scan.findings
                ),
                "checks_passed": statuses.count("passed"),
                "checks_incomplete": statuses.count("incomplete"),
                "checks_unsupported": statuses.count("unsupported"),
                "checks_failed": statuses.count("failed"),
                "coverage_complete": all(
                    value in {"passed", "findings"} for value in statuses
                ),
                "split_identity": scan.split_identity,
                "verification_provenance": provenance,
            }
        )
        return result

    @app.get("/api/v1/projects/{project_id}/leakage/scans/{scan_id}/findings")
    async def list_project_scan_findings(
        project_id: str,
        scan_id: str,
        request: Request,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if not 1 <= limit <= 100 or not 0 <= offset <= 10_000:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "invalid_pagination", "Finding pagination is out of range."
                ),
            )
        try:
            _, _, scan, _ = await run_in_threadpool(
                _verified_project_scan,
                home=config.home,
                jobs=request.app.state.queue,
                project_id=project_id,
                scan_id=scan_id,
            )
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("scan_not_found", "Leakage scan was not found."),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("scan_not_complete", str(exc)),
            ) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "scan_artifact_invalid", "Verified scan evidence is unavailable."
                ),
            ) from exc
        findings = sorted(
            scan.findings, key=lambda item: (item.detector, item.finding_id)
        )
        return {
            "items": [
                item.model_dump(mode="json")
                for item in findings[offset : offset + limit]
            ],
            "limit": limit,
            "offset": offset,
            "total": len(findings),
        }

    @app.get("/api/v1/projects/{project_id}/leakage/scans/{scan_id}/coverage")
    async def get_project_scan_coverage(
        project_id: str, scan_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        try:
            _, _, scan, provenance = await run_in_threadpool(
                _verified_project_scan,
                home=config.home,
                jobs=request.app.state.queue,
                project_id=project_id,
                scan_id=scan_id,
            )
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("scan_not_found", "Leakage scan was not found."),
            ) from exc
        except (RuntimeError, ValueError, OSError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("scan_evidence_unavailable", str(exc)),
            ) from exc
        return {
            "scan_id": scan_id,
            "coverage": [item.model_dump(mode="json") for item in scan.coverage],
            "coverage_complete": all(
                item.status.value in {"passed", "findings"} for item in scan.coverage
            ),
            "split_identity": scan.split_identity,
            "execution_evidence": provenance.get("execution_evidence"),
            "pipeline_provenance": provenance.get("execution_evidence"),
        }

    @app.get(
        "/api/v1/projects/{project_id}/leakage/scans/{scan_id}/findings/{finding_id}"
    )
    async def get_project_scan_finding(
        project_id: str, scan_id: str, finding_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        try:
            _, _, scan, _ = await run_in_threadpool(
                _verified_project_scan,
                home=config.home,
                jobs=request.app.state.queue,
                project_id=project_id,
                scan_id=scan_id,
            )
        except LookupError as exc:
            raise HTTPException(
                status_code=404,
                detail=_error("scan_not_found", "Leakage scan was not found."),
            ) from exc
        except (RuntimeError, ValueError, OSError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("scan_evidence_unavailable", str(exc)),
            ) from exc
        finding = next(
            (item for item in scan.findings if item.finding_id == finding_id), None
        )
        if finding is None:
            raise HTTPException(
                status_code=404,
                detail=_error(
                    "finding_not_found", "Finding was not found in verified evidence."
                ),
            )
        return cast(dict[str, object], finding.model_dump(mode="json"))

    @app.get("/api/v1/projects/{project_id}/leakage/decisions")
    async def list_project_leakage_decisions(
        project_id: str, request: Request, limit: int = 100
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if not 1 <= limit <= 1000:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_limit", "Decision limit is out of range."),
            )
        decisions = await run_in_threadpool(
            list_leakage_decisions, project_metadata(request), project_id, limit=limit
        )
        return {
            "items": [item.model_dump(mode="json") for item in decisions],
            "limit": limit,
        }

    @app.post("/api/v1/projects/{project_id}/leakage/scans/{scan_id}/plan-preview")
    async def preview_project_leakage_plan_revision(
        project_id: str,
        scan_id: str,
        body: LeakageReviewRequest,
        request: Request,
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if body.decision != "exclude_features":
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "exclusion_required", "Plan preview requires an exclusion action."
                ),
            )
        current = current_project_plan(project_metadata(request), project_id)
        if current is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_selection_required", "Select a project plan first."
                ),
            )
        decision_request = LeakageDecisionRequest(
            project_id=project_id,
            scan_id=scan_id,
            finding_id=body.finding_id,
            base_plan_id=str(current["plan_id"]),
            base_plan_identity=str(current["plan_identity"]),
            decision="exclude_features",
            selected_columns=tuple(body.selected_columns),
            reason=body.reason,
            idempotency_key=f"preview-{body.finding_id}",
        )
        try:
            preview = await run_in_threadpool(
                preview_leakage_plan_revision,
                home=config.home,
                jobs=request.app.state.queue,
                metadata=project_metadata(request),
                request=decision_request,
            )
        except StaleLeakageScanError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("stale_scan_conflict", str(exc)),
            ) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_plan_preview", str(exc)),
            ) from exc
        return cast(dict[str, object], preview.model_dump(mode="json"))

    @app.post(
        "/api/v1/projects/{project_id}/leakage/scans/{scan_id}/decisions",
        status_code=status.HTTP_201_CREATED,
    )
    async def record_project_leakage_decision(
        project_id: str,
        scan_id: str,
        body: LeakageReviewRequest,
        request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if idempotency_key is None:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "idempotency_key_required", "Send an Idempotency-Key header."
                ),
            )
        current = current_project_plan(project_metadata(request), project_id)
        if current is None:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_selection_required", "Select a project plan first."
                ),
            )
        decision_request = LeakageDecisionRequest(
            project_id=project_id,
            scan_id=scan_id,
            finding_id=body.finding_id,
            base_plan_id=str(current["plan_id"]),
            base_plan_identity=str(current["plan_identity"]),
            decision=body.decision,
            selected_columns=tuple(body.selected_columns),
            reason=body.reason,
            idempotency_key=idempotency_key,
        )
        try:
            result = await run_in_threadpool(
                record_leakage_decision,
                home=config.home,
                jobs=request.app.state.queue,
                metadata=project_metadata(request),
                request=decision_request,
            )
        except StaleLeakageScanError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("stale_scan_conflict", str(exc)),
            ) from exc
        except (OSError, ValueError) as exc:
            message = str(exc)
            code = (
                "idempotency_conflict"
                if "idempotency key" in message
                else "invalid_leakage_decision"
            )
            raise HTTPException(
                status_code=409 if code == "idempotency_conflict" else 422,
                detail=_error(code, message),
            ) from exc
        return result.model_dump(mode="json")

    @app.get("/api/v1/projects/{project_id}/leakage/decisions/{decision_id}/plan")
    async def get_leakage_plan_revision(
        project_id: str, decision_id: str, request: Request
    ) -> dict[str, object]:
        await require_project(project_id, request)
        if not re.fullmatch(r"[0-9a-f]{64}", decision_id):
            raise HTTPException(
                status_code=404,
                detail=_error(
                    "plan_revision_not_found", "Plan revision was not found."
                ),
            )
        decisions = await run_in_threadpool(
            list_leakage_decisions, project_metadata(request), project_id, limit=1000
        )
        decision = next(
            (item for item in decisions if item.decision_id == decision_id), None
        )
        if decision is None or decision.proposed_plan_identity is None:
            raise HTTPException(
                status_code=404,
                detail=_error(
                    "plan_revision_not_found", "Plan revision was not found."
                ),
            )
        try:
            state = await run_in_threadpool(
                leakage_revision_state, config.home, decision
            )
            plan, identity, _ = await run_in_threadpool(
                validate_project_plan,
                home=config.home,
                metadata=project_metadata(request),
                jobs=request.app.state.queue,
                project_id=project_id,
                plan_id=decision.decision_id[:32],
                expected_identity=decision.proposed_plan_identity,
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_revision_invalid", "The proposed plan is no longer valid."
                ),
            ) from exc
        return {
            "decision": decision.model_dump(mode="json"),
            "plan_id": decision.decision_id[:32],
            "plan_identity": identity,
            "approval_status": state.approval_status,
            "approval_identity": state.approval_identity,
            "plan_diff": {
                "base_plan": f"sha256:{decision.base_plan_identity}",
                "proposed_plan": f"sha256:{identity}",
                "changes": list(decision.plan_changes),
                "requires_approval": True,
            },
            "plan": plan.model_dump(mode="json"),
        }

    @app.post(
        "/api/v1/projects/{project_id}/leakage/decisions/{decision_id}/approve",
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def approve_leakage_plan_revision(
        project_id: str,
        decision_id: str,
        body: PlanApprovalRequest,
        request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> JSONResponse:
        await require_project(project_id, request)
        decisions = await run_in_threadpool(
            list_leakage_decisions, project_metadata(request), project_id, limit=1000
        )
        decision = next(
            (item for item in decisions if item.decision_id == decision_id), None
        )
        if decision is None or decision.proposed_plan_identity is None:
            raise HTTPException(
                status_code=404,
                detail=_error(
                    "plan_revision_not_found", "Plan revision was not found."
                ),
            )
        plan_id = decision.decision_id[:32]
        current = current_project_plan(project_metadata(request), project_id)
        if (
            current is None
            or current["plan_id"] != plan_id
            or current["plan_identity"] != body.plan_identity
            or body.plan_identity != decision.proposed_plan_identity
        ):
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "stale_plan_revision",
                    "Only the current reviewed revision can be approved.",
                ),
            )
        try:
            state = await run_in_threadpool(
                leakage_revision_state, config.home, decision
            )
            if state.approval_status != "pending":
                raise ValueError("plan revision is no longer pending approval")
            plan_path = config.home / "plans" / f"{plan_id}.yaml"
            payload = validate_job_payload(
                "plan_approval",
                {
                    "schema_version": 1,
                    "plan_path": str(plan_path),
                    "expected_plan_identity": body.plan_identity,
                },
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error("plan_approval_conflict", str(exc)),
            ) from exc
        job = await enqueue(
            request,
            "plan_approval",
            payload,
            idempotency_key=idempotency_key or f"leakage-approval-{decision_id}",
        )
        return JSONResponse(status_code=202, content=_job_document(job))

    @app.get("/api/v1/projects/{project_id}/jobs")
    async def list_project_jobs(
        project_id: str, request: Request
    ) -> list[dict[str, object]]:
        if not _PROJECT_ID.fullmatch(project_id):
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        project = await run_in_threadpool(
            request.app.state.metadata.get_project, project_id
        )
        if project is None:
            raise HTTPException(
                status_code=404,
                detail=_error("project_not_found", "Project was not found."),
            )
        dataset_hash = str(project["dataset_hash"]).lower()
        jobs = await run_in_threadpool(
            request.app.state.queue.list, limit=config.max_jobs_per_request
        )
        related_plan_ids: set[str] = set()
        related: dict[str, Job] = {}
        for job in jobs:
            if (
                job.kind == "leakage_scan"
                and job.payload.get("project_id") == project_id
            ):
                related[job.id] = job
            prefix = job.payload.get("dataset_prefix")
            if isinstance(prefix, str) and dataset_hash.startswith(prefix.lower()):
                related[job.id] = job
                if job.kind == "plan":
                    related_plan_ids.add(job.id)
        for job in jobs:
            raw_plan_path = job.payload.get("plan_path")
            if isinstance(raw_plan_path, str):
                plan_id = Path(raw_plan_path).stem
                if plan_id in related_plan_ids:
                    related[job.id] = job
        related_packages = {
            str(job.result.get("package_path"))
            for job in related.values()
            if job.kind == "training"
            and job.status is JobStatus.SUCCEEDED
            and job.result is not None
            and isinstance(job.result.get("package_path"), str)
        }
        for job in jobs:
            package_path = job.payload.get("package_path")
            if isinstance(package_path, str) and package_path in related_packages:
                related[job.id] = job
        return [
            _job_document(job)
            for job in sorted(
                related.values(),
                key=lambda item: (item.created_at, item.id),
                reverse=True,
            )
        ]

    @app.get("/api/v1/datasets/{dataset_id}")
    async def get_dataset(dataset_id: str, request: Request) -> dict[str, object]:
        if not _DATASET_ID.fullmatch(dataset_id):
            raise HTTPException(
                status_code=404,
                detail=_error("dataset_not_found", "Dataset was not found."),
            )
        rows = await run_in_threadpool(
            request.app.state.metadata.find_versions_by_prefix, dataset_id
        )
        if len(rows) != 1:
            raise HTTPException(
                status_code=404,
                detail=_error(
                    "dataset_not_found", "Dataset was not found or is ambiguous."
                ),
            )
        row = rows[0]
        document = {
            key: row.get(key)
            for key in (
                "id",
                "dataset_hash",
                "schema_hash",
                "rows",
                "columns",
                "size_bytes",
                "name",
                "created_at",
            )
            if key in row
        }
        schema, schema_status = _registered_dataset_schema(
            config.home, row.get("dataset_hash")
        )
        document["schema"] = schema
        document["schema_status"] = schema_status
        return document

    @app.get("/api/v1/experiments")
    async def list_experiments(
        request: Request,
        dataset_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= config.max_jobs_per_request:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_limit", "limit is outside the supported range."),
            )
        dataset_version_id = None
        if dataset_id is not None:
            if not _DATASET_ID.fullmatch(dataset_id):
                raise HTTPException(
                    status_code=404,
                    detail=_error("dataset_not_found", "Dataset was not found."),
                )
            datasets = await run_in_threadpool(
                request.app.state.metadata.find_versions_by_prefix, dataset_id
            )
            if len(datasets) != 1:
                raise HTTPException(
                    status_code=404,
                    detail=_error(
                        "dataset_not_found", "Dataset was not found or is ambiguous."
                    ),
                )
            dataset_version_id = str(datasets[0]["id"])
        rows = await run_in_threadpool(
            request.app.state.metadata.list_experiments, dataset_version_id
        )
        safe_fields = (
            "id",
            "dataset_version_id",
            "task",
            "config_hash",
            "status",
            "seed",
            "created_at",
            "finished_at",
        )
        return [
            {key: row.get(key) for key in safe_fields if key in row}
            for row in rows[-limit:]
        ]

    @app.get("/api/v1/experiments/{experiment_id}")
    async def get_experiment(experiment_id: str, request: Request) -> dict[str, object]:
        if not _EXPERIMENT_ID.fullmatch(experiment_id):
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        row = await run_in_threadpool(
            request.app.state.metadata.get_experiment, experiment_id
        )
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        fields = (
            "id",
            "dataset_version_id",
            "task",
            "config_hash",
            "status",
            "seed",
            "created_at",
            "finished_at",
        )
        return {key: row.get(key) for key in fields if key in row}

    @app.get("/api/v1/experiments/{experiment_id}/runs")
    async def get_experiment_runs(
        experiment_id: str, request: Request, limit: int = 100
    ) -> list[dict[str, object]]:
        if not _EXPERIMENT_ID.fullmatch(experiment_id):
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        if not 1 <= limit <= config.max_jobs_per_request:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_limit", "limit is outside the supported range."),
            )
        if (
            await run_in_threadpool(
                request.app.state.metadata.get_experiment, experiment_id
            )
            is None
        ):
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        rows = await run_in_threadpool(
            request.app.state.metadata.list_runs, experiment_id
        )
        fields = (
            "id",
            "experiment_id",
            "model",
            "rung",
            "metrics_json",
            "train_seconds",
            "peak_rss_mb",
            "status",
            "created_at",
        )
        return [
            {key: row.get(key) for key in fields if key in row} for row in rows[:limit]
        ]

    @app.get("/api/v1/experiments/{experiment_id}/jobs")
    async def get_experiment_jobs(
        experiment_id: str, request: Request
    ) -> list[dict[str, object]]:
        if not _EXPERIMENT_ID.fullmatch(experiment_id):
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        if (
            await run_in_threadpool(
                request.app.state.metadata.get_experiment, experiment_id
            )
            is None
        ):
            raise HTTPException(
                status_code=404,
                detail=_error("experiment_not_found", "Experiment was not found."),
            )
        jobs = await run_in_threadpool(
            request.app.state.queue.list, limit=config.max_jobs_per_request
        )
        return await run_in_threadpool(
            _training_jobs_for_experiment, jobs, experiment_id, config.home
        )

    @app.post("/api/v1/plans", status_code=status.HTTP_202_ACCEPTED)
    async def create_plan(
        body: PlanRequest,
        request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> JSONResponse:
        rows = await run_in_threadpool(
            request.app.state.metadata.find_versions_by_prefix, body.dataset_prefix
        )
        if len(rows) != 1:
            raise HTTPException(
                status_code=404,
                detail=_error("dataset_not_found", "Dataset is unknown or ambiguous."),
            )
        payload = validate_job_payload(
            "plan", {"schema_version": 1, **body.model_dump()}
        )
        job = await enqueue(
            request,
            "plan",
            payload,
            idempotency_key=idempotency_key,
        )
        document = _job_document(job)
        document["plan_url"] = f"/api/v1/plans/{job.id}"
        document["events_url"] = f"/api/v1/jobs/{job.id}/events"
        return JSONResponse(status_code=202, content=document)

    def plan_file(plan_job_id: str) -> Path:
        if not _JOB_ID.fullmatch(plan_job_id):
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        path = config.home / "plans" / f"{plan_job_id}.yaml"
        if path.is_symlink() or not path.resolve(strict=False).is_relative_to(
            config.home
        ):
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        if not path.is_file():
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        return path

    @app.get("/api/v1/plans/{plan_job_id}")
    async def inspect_plan(plan_job_id: str, request: Request) -> dict[str, object]:
        if not _JOB_ID.fullmatch(plan_job_id):
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        job = await run_in_threadpool(request.app.state.queue.get, plan_job_id)
        if job is None or job.kind != "plan":
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        if job.status is not JobStatus.SUCCEEDED:
            raise HTTPException(
                status_code=409,
                detail=_error("plan_not_ready", "Plan generation has not succeeded."),
            )
        path = plan_file(plan_job_id)
        try:
            from glassbox.plans.schema import load_plan, plan_identity

            plan = await run_in_threadpool(load_plan, path)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=_error("invalid_plan", "The generated plan cannot be read."),
            ) from exc
        return {
            "plan_id": plan_job_id,
            "job_status": job.status.value,
            "plan_identity": plan_identity(plan),
            "approval_status": plan.approval.status,
            "dataset_fingerprint": plan.dataset.fingerprint,
            "schema_fingerprint": plan.dataset.schema_fingerprint,
            "configurations": sorted(plan.configurations),
            "plan": plan.model_dump(mode="json"),
        }

    @app.post(
        "/api/v1/plans/{plan_job_id}/validate", status_code=status.HTTP_202_ACCEPTED
    )
    async def validate_plan(plan_job_id: str, request: Request) -> JSONResponse:
        job = await run_in_threadpool(request.app.state.queue.get, plan_job_id)
        if job is None or job.kind != "plan":
            raise HTTPException(
                status_code=404, detail=_error("plan_not_found", "Plan was not found.")
            )
        if job.status is not JobStatus.SUCCEEDED:
            raise HTTPException(
                status_code=409,
                detail=_error("plan_not_ready", "Plan generation has not succeeded."),
            )
        path = plan_file(plan_job_id)
        payload = validate_job_payload(
            "plan_validation", {"schema_version": 1, "plan_path": str(path)}
        )
        validation_job = await enqueue(request, "plan_validation", payload)
        return JSONResponse(status_code=202, content=_job_document(validation_job))

    @app.post(
        "/api/v1/plans/{plan_job_id}/approve", status_code=status.HTTP_202_ACCEPTED
    )
    async def approve_plan_endpoint(
        plan_job_id: str,
        body: PlanApprovalRequest,
        request: Request,
    ) -> JSONResponse:
        job = await run_in_threadpool(request.app.state.queue.get, plan_job_id)
        if job is None or job.kind != "plan" or job.status is not JobStatus.SUCCEEDED:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_not_ready", "A successfully generated plan is required."
                ),
            )
        path = plan_file(plan_job_id)
        from glassbox.plans.schema import load_plan, plan_identity

        plan = await run_in_threadpool(load_plan, path)
        if (
            plan_identity(plan) != body.plan_identity
            or plan.approval.status != "pending"
        ):
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_identity_conflict",
                    "The reviewed plan identity is stale or no longer pending.",
                ),
            )
        payload = validate_job_payload(
            "plan_approval",
            {
                "schema_version": 1,
                "plan_path": str(path),
                "expected_plan_identity": body.plan_identity,
            },
        )
        approval_job = await enqueue(request, "plan_approval", payload)
        return JSONResponse(status_code=202, content=_job_document(approval_job))

    @app.post(
        "/api/v1/plans/{plan_job_id}/training", status_code=status.HTTP_202_ACCEPTED
    )
    async def submit_approved_training(
        plan_job_id: str, request: Request
    ) -> JSONResponse:
        job = await run_in_threadpool(request.app.state.queue.get, plan_job_id)
        if job is None or job.kind != "plan" or job.status is not JobStatus.SUCCEEDED:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_not_ready", "A successfully generated plan is required."
                ),
            )
        path = plan_file(plan_job_id)
        from glassbox.plans.schema import load_plan, validate_approved_plan

        plan = await run_in_threadpool(load_plan, path)
        try:
            validate_approved_plan(plan)
        except ValueError as exc:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "plan_not_approved", "Training requires a valid approved plan."
                ),
            ) from exc
        payload = validate_job_payload(
            "training", {"schema_version": 1, "plan_path": str(path)}
        )
        training_job = await enqueue(request, "training", payload)
        return JSONResponse(status_code=202, content=_job_document(training_job))

    @app.post("/api/v1/jobs/{training_job_id}/verify", status_code=202)
    async def verify_training_result(
        training_job_id: str,
        request: Request,
        body: VerificationRequest | None = None,
    ) -> JSONResponse:
        verification = body or VerificationRequest()
        if verification.tier is not None and not verification.execute_generated_code:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "verification_authorization_required",
                    "Reproduction tiers require execute_generated_code=true.",
                ),
            )
        if verification.tier is None and (
            verification.dataset is not None or verification.execute_generated_code
        ):
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "invalid_verification_request",
                    "Dataset and code authorization require an explicit tier.",
                ),
            )
        training_job = await run_in_threadpool(
            request.app.state.queue.get, training_job_id
        )
        if (
            training_job is None
            or training_job.kind != "training"
            or training_job.status is not JobStatus.SUCCEEDED
            or training_job.result is None
        ):
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "package_unavailable", "A successful training package is required."
                ),
            )
        package_path = training_job.result.get("package_path")
        if not isinstance(package_path, str):
            raise HTTPException(
                status_code=404,
                detail=_error("package_unavailable", "Package was not found."),
            )
        payload = validate_job_payload(
            "verification",
            {
                "schema_version": 1,
                "package_path": str(
                    _safe_home_path(package_path, config.home, field="package_path")
                ),
                **verification.model_dump(exclude_none=True),
            },
        )
        verification_job = await enqueue(
            request,
            "verification",
            payload,
            retry_safe=verification.tier is None,
        )
        return JSONResponse(status_code=202, content=_job_document(verification_job))

    @app.post("/api/v1/jobs/{training_job_id}/predict", status_code=202)
    async def predict_training_result(
        training_job_id: str,
        request: Request,
        upload_id: Annotated[str, Header(alias="X-Glassbox-Upload-ID")],
    ) -> JSONResponse:
        if not re.fullmatch(r"[0-9a-f]{32}", upload_id):
            raise HTTPException(
                status_code=404,
                detail=_error("upload_not_found", "Upload was not found."),
            )
        training_job = await run_in_threadpool(
            request.app.state.queue.get, training_job_id
        )
        if (
            training_job is None
            or training_job.kind != "training"
            or training_job.status is not JobStatus.SUCCEEDED
            or training_job.result is None
        ):
            raise HTTPException(
                status_code=409,
                detail=_error(
                    "package_unavailable", "A successful training package is required."
                ),
            )
        package_path = training_job.result.get("package_path")
        if not isinstance(package_path, str):
            raise HTTPException(
                status_code=404,
                detail=_error("package_unavailable", "Package was not found."),
            )
        matches = [
            path
            for path in (uploads / f"{upload_id}.csv", uploads / f"{upload_id}.parquet")
            if path.is_file() and not path.is_symlink()
        ]
        if len(matches) != 1:
            raise HTTPException(
                status_code=404,
                detail=_error("upload_not_found", "Upload was not found."),
            )
        output_directory = config.home / "predictions"
        output_directory.mkdir(parents=True, exist_ok=True)
        output_path = output_directory / f"{uuid.uuid4().hex}.csv"
        payload = validate_job_payload(
            "prediction",
            {
                "schema_version": 1,
                "package_path": str(
                    _safe_home_path(package_path, config.home, field="package_path")
                ),
                "input_path": str(matches[0]),
                "output_path": str(output_path),
            },
        )
        prediction_job = await enqueue(request, "prediction", payload)
        return JSONResponse(status_code=202, content=_job_document(prediction_job))

    @app.post("/api/v1/datasets/upload", status_code=status.HTTP_202_ACCEPTED)
    async def upload_dataset(
        request: Request,
        file: Annotated[UploadFile, File()],
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> JSONResponse:
        supplied_name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        suffix = Path(supplied_name).suffix.lower()
        if suffix not in {".csv", ".parquet"}:
            raise HTTPException(
                status_code=422,
                detail=_error(
                    "unsupported_upload", "Only CSV and Parquet uploads are supported."
                ),
            )
        clean_name = "".join(
            character for character in supplied_name if character.isprintable()
        )
        stem = Path(clean_name).stem or "dataset"
        max_stem_length = max(1, 255 - len(suffix))
        source_name = f"{stem[:max_stem_length]}{suffix}"
        upload_id = uuid.uuid4().hex
        temporary = uploads / f".{upload_id}.partial"
        published = uploads / f"{upload_id}{suffix}"
        digest = hashlib.sha256()
        written = 0
        try:
            descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                while chunk := await file.read(1024 * 1024):
                    written += len(chunk)
                    if written > config.upload_limit_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=_error(
                                "upload_too_large",
                                "Upload exceeds the configured size limit.",
                            ),
                        )
                    digest.update(chunk)
                    await run_in_threadpool(stream.write, chunk)
                await run_in_threadpool(stream.flush)
                await run_in_threadpool(os.fsync, stream.fileno())
            detected = await run_in_threadpool(
                detect_format,
                temporary,
                max_input_gb=config.upload_limit_bytes / 1024**3,
            )
            if detected != suffix[1:]:
                raise HTTPException(
                    status_code=422,
                    detail=_error(
                        "invalid_upload_content",
                        "File extension does not match its content.",
                    ),
                )
            if published.exists():
                raise HTTPException(
                    status_code=409,
                    detail=_error(
                        "upload_conflict", "Upload identifier already exists."
                    ),
                )
            publish_file_no_replace(temporary, published)
            temporary.unlink(missing_ok=True)
            payload = validate_job_payload(
                "ingest",
                {
                    "schema_version": 1,
                    "input_path": str(published),
                    "source_name": source_name,
                },
            )
            job = await enqueue(
                request,
                "ingest",
                payload,
                idempotency_key=idempotency_key,
            )
        except HTTPException:
            temporary.unlink(missing_ok=True)
            published.unlink(missing_ok=True)
            raise
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            published.unlink(missing_ok=True)
            raise HTTPException(
                status_code=422,
                detail=_error("upload_failed", "The upload could not be accepted."),
            ) from exc
        finally:
            await file.close()
        return JSONResponse(
            status_code=202,
            content={
                "upload_id": upload_id,
                "sha256": digest.hexdigest(),
                "size_bytes": written,
                "ingestion_job": _job_document(job),
            },
        )

    @app.get("/api/v1/jobs/{job_id}/events")
    async def job_events(
        job_id: str,
        request: Request,
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    ) -> StreamingResponse:
        if not _JOB_ID.fullmatch(job_id):
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        current = await run_in_threadpool(request.app.state.queue.get, job_id)
        if current is None:
            raise HTTPException(
                status_code=404, detail=_error("job_not_found", "Job was not found.")
            )
        cursor = (
            last_event_id
            if last_event_id and last_event_id.startswith(f"{job_id}:")
            else None
        )

        async def stream() -> AsyncIterator[str]:
            previous_id = cursor
            while True:
                if await request.is_disconnected():
                    return
                current_job = await run_in_threadpool(
                    request.app.state.queue.get, job_id
                )
                if current_job is None:
                    return
                event_id = _event_id(current_job)
                terminal = current_job.status in {
                    JobStatus.SUCCEEDED,
                    JobStatus.FAILED,
                    JobStatus.CANCELLED,
                    JobStatus.TIMED_OUT,
                }
                if event_id != previous_id:
                    event_name = (
                        current_job.status.value.lower() if terminal else "snapshot"
                    )
                    data = {
                        "schema_version": 1,
                        "job": _job_document(current_job),
                        "progress": current_job.progress,
                    }
                    encoded = json.dumps(data, separators=(",", ":"), default=str)
                    yield (f"id: {event_id}\nevent: {event_name}\ndata: {encoded}\n\n")
                    previous_id = event_id
                    if terminal:
                        return
                else:
                    yield ": heartbeat\n\n"
                    if terminal:
                        return
                await asyncio.sleep(config.sse_poll_seconds)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


def app_from_environment() -> FastAPI:
    """Convenience ASGI factory for `uvicorn --factory`; localhost is the default."""
    origins = tuple(
        origin.strip()
        for origin in os.environ.get("GLASSBOX_API_CORS_ORIGINS", "").split(",")
        if origin.strip()
    )
    return create_app(
        ServiceConfig.model_validate(
            {
                "settings": Settings(),
                "cors_origins": origins,
                "cors_allow_credentials": os.environ.get(
                    "GLASSBOX_API_CORS_ALLOW_CREDENTIALS", "false"
                ).lower()
                in {"true", "1", "yes"},
                "upload_limit_bytes": int(
                    os.environ.get(
                        "GLASSBOX_API_UPLOAD_LIMIT_BYTES",
                        str(100 * 1024 * 1024),
                    )
                ),
                "max_request_bytes": int(
                    os.environ.get("GLASSBOX_API_MAX_REQUEST_BYTES", str(1024 * 1024))
                ),
                "sse_poll_seconds": float(
                    os.environ.get("GLASSBOX_API_SSE_POLL_SECONDS", "1.0")
                ),
            }
        )
    )
