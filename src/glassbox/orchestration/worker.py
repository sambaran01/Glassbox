"""Allowlisted background execution through the existing Glassbox CLI/core."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import signal
import sys
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, TypeAlias, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import FailureReason
from glassbox.core.logging import configure_logging
from glassbox.core.settings import Settings
from glassbox.orchestration.jobs import Job, JobQueue
from glassbox.orchestration.leakage_job import (
    LeakageScanPayload,
    validate_registered_scan,
)
from glassbox.orchestration.runner import RunnerFailure, RunnerResult, run_subprocess
from glassbox.reporting.failure_analysis import FailureAnalysisConfig
from glassbox.reporting.improvement_advice import AdvisorConfig
from glassbox.reporting.model_comparison import ModelComparisonConfig


class _Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1


class IngestPayload(_Payload):
    input_path: str
    footer: Literal["auto", "trailing", "off"] = "auto"
    lenient: bool = False
    source_name: str | None = Field(default=None, max_length=255)


class EdaPayload(_Payload):
    dataset_prefix: str = Field(pattern=r"^[0-9a-fA-F]{8,64}$")
    target: str | None = None
    analyzers: list[str] = Field(min_length=1, max_length=16)
    preset: Literal["quick", "thorough"] | None = None
    memory_gb: float = Field(default=2.0, ge=2.0, allow_inf_nan=False)
    threads: int = Field(default=1, ge=1)
    time_minutes: float = Field(default=30, gt=0, allow_inf_nan=False)


class TrainingPayload(_Payload):
    plan_path: str


class VerificationPayload(_Payload):
    package_path: str
    dataset: str | None = None
    tier: Literal["T1", "T2", "T3"] | None = None
    execute_generated_code: bool = False

    def model_post_init(self, __context: object) -> None:
        if self.tier is not None and not self.execute_generated_code:
            raise ValueError("reproduction tiers require execute_generated_code=true")
        if self.tier is None and (
            self.dataset is not None or self.execute_generated_code
        ):
            raise ValueError("dataset and code authorization require an explicit tier")


class PredictionPayload(_Payload):
    package_path: str
    input_path: str
    output_path: str


class FailureAnalysisPayload(_Payload):
    """Server-resolved, read-only analysis of one verified training package."""

    experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    package_path: str
    dataset_path: str
    expected_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    analysis_config: FailureAnalysisConfig
    eligibility_policy_version: str = Field(min_length=1, max_length=100)
    eligible_feature_count: int = Field(ge=0, le=200)


class ModelComparisonPayload(_Payload):
    """Server-resolved inputs for a deterministic two-model comparison."""

    baseline_experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    candidate_experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    baseline_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    candidate_training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    baseline_package_path: str
    candidate_package_path: str
    baseline_dataset_path: str
    candidate_dataset_path: str
    expected_baseline_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_candidate_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    comparison_config: ModelComparisonConfig = Field(
        default_factory=ModelComparisonConfig
    )
    baseline_failure_report_path: str | None = None
    baseline_failure_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    candidate_failure_report_path: str | None = None
    candidate_failure_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )

    @model_validator(mode="after")
    def reports_have_digests(self) -> ModelComparisonPayload:
        if (self.baseline_failure_report_path is None) != (
            self.baseline_failure_report_sha256 is None
        ):
            raise ValueError("baseline F1-B report path and digest must be paired")
        if (self.candidate_failure_report_path is None) != (
            self.candidate_failure_report_sha256 is None
        ):
            raise ValueError("candidate F1-B report path and digest must be paired")
        if self.baseline_training_job_id == self.candidate_training_job_id:
            raise ValueError("baseline and candidate training jobs must differ")
        return self


class ImprovementAdvicePayload(_Payload):
    """Server-resolved evidence pointers for a read-only advisor job."""

    experiment_id: str = Field(pattern=r"^EXP-\d{4}-\d{5}$")
    training_job_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    package_path: str
    plan_path: str
    expected_package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    failure_analysis_job_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    model_comparison_job_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    failure_report_path: str | None = None
    failure_report_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    comparison_report_path: str | None = None
    comparison_report_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$"
    )
    eligibility_policy_version: str = Field(min_length=1, max_length=100)
    blocked_features: list[str] = Field(default_factory=list, max_length=1000)
    analysis_config: AdvisorConfig = Field(default_factory=AdvisorConfig)

    @model_validator(mode="after")
    def report_paths_have_digests(self) -> ImprovementAdvicePayload:
        if (self.failure_report_path is None) != (self.failure_report_sha256 is None):
            raise ValueError("F1-B report path and digest must be paired")
        if (self.comparison_report_path is None) != (
            self.comparison_report_sha256 is None
        ):
            raise ValueError("F1-D report path and digest must be paired")
        return self


class PlanPayload(_Payload):
    dataset_prefix: str = Field(pattern=r"^[0-9a-fA-F]{8,64}$")
    target: str = Field(min_length=1, max_length=256)
    exclude_columns: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=128
    )

    @model_validator(mode="after")
    def validate_exclusions(self) -> PlanPayload:
        if len(set(self.exclude_columns)) != len(self.exclude_columns):
            raise ValueError("exclude_columns must not contain duplicates")
        if self.target in self.exclude_columns:
            raise ValueError("the target cannot be excluded")
        return self


class PlanValidationPayload(_Payload):
    plan_path: str


class PlanApprovalPayload(_Payload):
    plan_path: str
    expected_plan_identity: str = Field(min_length=64, max_length=64)


JobPayload: TypeAlias = Annotated[
    IngestPayload
    | EdaPayload
    | TrainingPayload
    | VerificationPayload
    | PredictionPayload
    | FailureAnalysisPayload
    | ModelComparisonPayload
    | ImprovementAdvicePayload
    | LeakageScanPayload,
    Field(discriminator="schema_version"),
]
_PAYLOAD_TYPES: dict[str, type[BaseModel]] = {
    "ingest": IngestPayload,
    "eda": EdaPayload,
    "training": TrainingPayload,
    "verification": VerificationPayload,
    "prediction": PredictionPayload,
    # This operation is submitted through the experiment-scoped API only; the
    # generic public jobs endpoint explicitly rejects it.
    "failure_analysis": FailureAnalysisPayload,
    "model_comparison": ModelComparisonPayload,
    "improvement_advice": ImprovementAdvicePayload,
    "plan": PlanPayload,
    "plan_validation": PlanValidationPayload,
    "plan_approval": PlanApprovalPayload,
    "leakage_scan": LeakageScanPayload,
}


def validate_job_payload(kind: str, payload: dict[str, object]) -> dict[str, object]:
    """Validate an allowlisted worker payload and return its canonical JSON form."""
    payload_type = _PAYLOAD_TYPES.get(kind)
    if payload_type is None:
        raise ValueError(f"unsupported job type {kind!r}")
    validated = payload_type.model_validate(payload)
    return cast(dict[str, object], validated.model_dump(mode="json"))


class ProgressV1(BaseModel):
    """Durable, versioned worker progress with no fabricated percentage."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    stage: str = Field(min_length=1, max_length=120)
    status: Literal["running", "succeeded", "failed", "cancelled"] = "running"
    completed_units: int | None = Field(default=None, ge=0)
    total_units: int | None = Field(default=None, ge=0)
    message: str | None = Field(default=None, max_length=500)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    attempt: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_units(self) -> ProgressV1:
        if (
            self.completed_units is not None
            and self.total_units is not None
            and self.completed_units > self.total_units
        ):
            raise ValueError("completed_units cannot exceed total_units")
        return self


class WorkerRuntime:
    """Lease-aware worker; execution happens in watched CLI subprocesses."""

    def __init__(
        self,
        jobs: JobQueue,
        settings: Settings,
        *,
        worker_id: str | None = None,
        poll_seconds: float | None = None,
        lease_seconds: int | None = None,
        heartbeat_seconds: float | None = None,
    ) -> None:
        self.jobs = jobs
        self.settings = settings
        self._log = configure_logging()
        self.worker_id = worker_id or f"{os.getpid()}-{uuid.uuid4().hex[:12]}"
        self.poll_seconds = poll_seconds or settings.worker_poll_seconds
        self.lease_seconds = lease_seconds or settings.worker_lease_seconds
        self.heartbeat_seconds = heartbeat_seconds or settings.worker_heartbeat_seconds
        if not 0.1 <= self.poll_seconds <= 60:
            raise ValueError("poll_seconds must be between 0.1 and 60")
        if not 5 <= self.lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        if not 0 < self.heartbeat_seconds < self.lease_seconds / 2:
            raise ValueError("heartbeat interval must be less than half the lease")

    def once(self) -> dict[str, object]:
        recovered = self.jobs.recover_expired()
        for recovered_job in recovered:
            self._log.warning(
                "expired job lease recovered",
                job_id=recovered_job.id,
                state=recovered_job.status.value,
                retry_safe=recovered_job.retry_safe,
            )
        claimed_job = self.jobs.claim(self.worker_id, lease_seconds=self.lease_seconds)
        if claimed_job is None:
            return {"status": "idle", "worker_id": self.worker_id}
        self._log.info(
            "job claimed",
            job_id=claimed_job.id,
            kind=claimed_job.kind,
            attempt=claimed_job.attempts,
        )
        return self._execute(claimed_job)

    def run(self, stop_event: threading.Event) -> None:
        self._log.info("worker started", worker_id=self.worker_id)
        while not stop_event.is_set():
            result = self.once()
            if result.get("status") == "idle":
                stop_event.wait(self.poll_seconds)
        self._log.info("worker stopped", worker_id=self.worker_id)

    def _execute(self, job: Job) -> dict[str, object]:
        lost_ownership = threading.Event()
        cancellation_requested = threading.Event()
        cancel_process = threading.Event()
        stop_heartbeat = threading.Event()
        progress_updates: queue.Queue[dict[str, object]] = queue.Queue(maxsize=1)
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(
                job,
                lost_ownership,
                cancellation_requested,
                cancel_process,
                stop_heartbeat,
                progress_updates,
            ),
            name=f"glassbox-heartbeat-{job.id[:8]}",
            daemon=True,
        )
        try:
            command, cwd, budget, result_metadata = self._command(job)
        except Exception as exc:
            return self._record_failure(
                job, FailureReason.INVALID_CONFIG.value, str(exc)
            )

        heartbeat_thread.start()
        try:
            run_result = run_subprocess(
                command,
                cwd=cwd,
                env=self._child_environment(budget, job_id=job.id),
                timeout=budget.time_minutes * 60,
                budget=budget,
                on_progress=lambda item: self._queue_progress(
                    item, job.attempts, progress_updates
                ),
                cancel_event=cancel_process,
                cancel_grace_seconds=5.0,
            )
        except RunnerFailure as exc:
            if lost_ownership.is_set():
                self._log.error("job ownership lost; execution stopped", job_id=job.id)
                return {"job_id": job.id, "status": "ownership_lost"}
            if cancellation_requested.is_set() or exc.reason == FailureReason.CANCELLED:
                try:
                    cancelled = self.jobs.acknowledge_cancellation(
                        job.id, self.worker_id
                    )
                    return {"job_id": job.id, "status": cancelled.status.value}
                except Exception as ack_exc:
                    self._log.error("cancellation acknowledgment failed", job_id=job.id)
                    return {
                        "job_id": job.id,
                        "status": "ownership_lost",
                        "detail": str(ack_exc),
                    }
            reason = exc.reason.value
            message = str(exc)
            if "admission failed" in message.lower():
                reason = FailureReason.MEMORY_LIMIT.value
            failed = self.jobs.fail(
                job.id,
                self.worker_id,
                reason,
                message,
                timed_out=exc.reason == FailureReason.TIMEOUT,
                retryable=exc.reason == FailureReason.TIMEOUT,
            )
            return {"job_id": job.id, "status": failed.status.value, "reason": reason}
        except Exception as exc:
            if lost_ownership.is_set():
                return {"job_id": job.id, "status": "ownership_lost"}
            return self._record_failure(
                job, FailureReason.TRAINER_ERROR.value, str(exc)
            )
        finally:
            stop_heartbeat.set()
            heartbeat_thread.join(timeout=max(2.0, self.heartbeat_seconds + 1))

        if lost_ownership.is_set():
            return {"job_id": job.id, "status": "ownership_lost"}
        if cancellation_requested.is_set():
            cancelled = self.jobs.acknowledge_cancellation(job.id, self.worker_id)
            return {"job_id": job.id, "status": cancelled.status.value}
        try:
            result = self._structured_result(job, run_result, result_metadata)
        except Exception as exc:
            return self._record_failure(
                job, FailureReason.TRAINER_ERROR.value, str(exc)
            )
        try:
            completed_progress = ProgressV1(
                stage=job.kind,
                status="succeeded",
                message="workflow completed",
                attempt=job.attempts,
            ).model_dump(mode="json")
            self.jobs.heartbeat(job.id, self.worker_id, completed_progress)
            completed = self.jobs.complete(job.id, self.worker_id, result)
        except Exception as exc:
            current = self.jobs.get(job.id)
            if current is not None and current.worker_id == self.worker_id:
                if current.cancel_requested:
                    try:
                        cancelled = self.jobs.acknowledge_cancellation(
                            job.id, self.worker_id
                        )
                        return {"job_id": job.id, "status": cancelled.status.value}
                    except Exception:
                        pass
                else:
                    return self._record_failure(
                        job, FailureReason.TRAINER_ERROR.value, str(exc)
                    )
            self._log.error("job completion rejected", job_id=job.id, error=str(exc))
            return {"job_id": job.id, "status": "ownership_lost"}
        try:
            self._persist_artifact_trust(job, result)
        except Exception as exc:
            # The completed operation remains available, but absent durable
            # trust evidence the API reports its artifact as Unverified.
            self._log.error(
                "artifact trust evidence could not be persisted",
                job_id=job.id,
                operation=job.kind,
                error=str(exc),
            )
        self._log.info("job completed", job_id=job.id, operation=job.kind)
        return {"job_id": job.id, **result, "status": completed.status.value}

    def _persist_artifact_trust(self, job: Job, result: dict[str, object]) -> None:
        """Append trust evidence after successful job completion."""
        if job.kind not in {"training", "plan_approval", "leakage_scan"}:
            return
        from glassbox.orchestration.artifact_trust import (
            build_trust_event,
            confirmed_leakage_evidence,
            resolve_trust_status,
        )
        from glassbox.orchestration.metadata.factory import open_metadata_store

        metadata = open_metadata_store(self.settings)
        try:
            if job.kind == "training":
                self._record_verified_training(job, result, metadata, build_trust_event)
            elif job.kind == "plan_approval":
                self._record_superseded_training(
                    job, result, metadata, build_trust_event, resolve_trust_status
                )
            else:
                self._record_invalidated_training(
                    job,
                    result,
                    metadata,
                    build_trust_event,
                    confirmed_leakage_evidence,
                )
        finally:
            metadata.close()

    @staticmethod
    def _record_verified_training(
        job: Job,
        result: dict[str, object],
        metadata: Any,
        build_trust_event: Any,
    ) -> None:
        dataset = result.get("dataset_fingerprint")
        plan = result.get("plan_identity")
        package_sha = result.get("package_manifest_sha256")
        if not all(isinstance(value, str) for value in (dataset, plan, package_sha)):
            raise ValueError("successful training result lacks trust identities")
        projects = [
            project
            for project in metadata.list_projects()
            if project.get("dataset_hash") == dataset
            and project.get("current_plan_identity") == plan
        ]
        project_ids: list[str | None] = [
            str(project["id"]) for project in projects
        ] or [None]
        evidence = {
            "training_job_id": job.id,
            "package_manifest_sha256": package_sha,
            "plan_identity": plan,
            "dataset_fingerprint": dataset,
            "schema_fingerprint": result.get("schema_fingerprint"),
            "manifest_verified": True,
            "execution_provenance_verified": True,
        }
        for project_id in project_ids:
            metadata.append_artifact_trust_event(
                build_trust_event(
                    training_job_id=job.id,
                    status="Verified",
                    reason_code="execution_provenance_verified",
                    dataset_fingerprint=dataset,
                    plan_identity=plan,
                    package_manifest_sha256=package_sha,
                    evidence=evidence,
                    project_id=project_id,
                )
            )

    @staticmethod
    def _record_superseded_training(
        job: Job,
        result: dict[str, object],
        metadata: Any,
        build_trust_event: Any,
        resolve_trust_status: Any,
    ) -> None:
        new_identity = result.get("plan_identity")
        plan_path = result.get("plan_path")
        if not isinstance(new_identity, str) or not isinstance(plan_path, str):
            raise ValueError("successful plan approval lacks plan identity")
        plan_id = Path(plan_path).stem
        projects = [
            project
            for project in metadata.list_projects()
            if project.get("current_plan_id") == plan_id
            and project.get("current_plan_identity") == new_identity
        ]
        for project in projects:
            project_id = str(project["id"])
            events = metadata.list_artifact_trust_events(project_id=project_id)
            by_training: dict[str, list[dict[str, object]]] = {}
            for event in events:
                training_job_id = event.get("training_job_id")
                if isinstance(training_job_id, str):
                    by_training.setdefault(training_job_id, []).append(event)
            for training_job_id, history in by_training.items():
                if resolve_trust_status(history)["status"] != "Verified":
                    continue
                current = history[-1]
                if current.get("plan_identity") == new_identity:
                    continue
                dataset = current.get("dataset_fingerprint")
                package_sha = current.get("package_manifest_sha256")
                old_identity = current.get("plan_identity")
                if not all(
                    isinstance(value, str)
                    for value in (dataset, package_sha, old_identity)
                ):
                    continue
                metadata.append_artifact_trust_event(
                    build_trust_event(
                        training_job_id=training_job_id,
                        status="Superseded",
                        reason_code="approved_plan_superseded",
                        dataset_fingerprint=dataset,
                        plan_identity=old_identity,
                        package_manifest_sha256=package_sha,
                        project_id=project_id,
                        evidence={
                            "superseded_by_approval_job_id": job.id,
                            "approved_plan_id": plan_id,
                            "approved_plan_identity": new_identity,
                            "previous_plan_identity": old_identity,
                        },
                    )
                )

    def _record_invalidated_training(
        self,
        job: Job,
        result: dict[str, object],
        metadata: Any,
        build_trust_event: Any,
        confirmed_leakage_evidence: Any,
    ) -> None:
        from glassbox.artifacts.package import verify_manifest
        from glassbox.orchestration.leakage_artifacts import verify_scan_artifact
        from glassbox.orchestration.leakage_job import LeakageScanPayload

        payload = LeakageScanPayload.model_validate(job.payload)
        if (
            payload.training_job_id is None
            or payload.plan_job_id is None
            or payload.plan_identity is None
        ):
            return
        training_job = self.jobs.get(payload.training_job_id)
        if (
            training_job is None
            or training_job.kind != "training"
            or training_job.status.value != "SUCCEEDED"
            or training_job.result is None
        ):
            return
        package_value = training_job.result.get("package_path")
        package_sha = training_job.result.get("package_manifest_sha256")
        dataset = training_job.result.get("dataset_fingerprint")
        schema = training_job.result.get("schema_fingerprint")
        plan_identity = training_job.result.get("plan_identity")
        if not all(
            isinstance(value, str)
            for value in (package_value, package_sha, dataset, schema, plan_identity)
        ):
            return
        if (
            training_job.id != payload.training_job_id
            or plan_identity != payload.plan_identity
            or dataset != payload.dataset_fingerprint
            or schema != payload.schema_fingerprint
        ):
            return
        package = self._existing_directory(package_value, "package_path")
        failures = verify_manifest(package)
        if failures:
            return
        manifest_path = package / "manifest.json"
        actual_package_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        if actual_package_sha != package_sha:
            return
        package_plan = json.loads(
            (package / "metadata" / "plan.json").read_text(encoding="utf-8")
        )
        experiment = json.loads(
            (package / "metadata" / "experiment.json").read_text(encoding="utf-8")
        )
        if package_plan.get("plan_identity") != plan_identity:
            return
        package_split = json.loads(
            (package / "metadata" / "split-provenance.json").read_text(encoding="utf-8")
        )
        package_split_identity = package_split.get("split_identity")
        if (
            not isinstance(package_split_identity, str)
            or len(package_split_identity) != 64
        ):
            return
        winner = experiment.get("winner")
        configs = package_plan.get("resolved_configurations")
        if not isinstance(winner, str) or not isinstance(configs, dict):
            return
        winner_config = configs.get(winner)
        preprocessing = (
            winner_config.get("preprocessing")
            if isinstance(winner_config, dict)
            else None
        )
        included = (
            preprocessing.get("included_columns")
            if isinstance(preprocessing, dict)
            else None
        )
        if not isinstance(included, list) or not all(
            isinstance(column, str) for column in included
        ):
            return
        scan_manifest_sha = result.get("artifact_manifest_sha256")
        if not isinstance(scan_manifest_sha, str) or len(scan_manifest_sha) != 64:
            return
        scan, provenance = verify_scan_artifact(
            self.settings.home,
            job.id,
            expected_project_id=payload.project_id,
            expected_dataset_fingerprint=payload.dataset_fingerprint,
            expected_manifest_sha256=scan_manifest_sha,
        )
        if (
            scan.schema_fingerprint != schema
            or scan.target != payload.target
            or scan.task != payload.task
            or scan.split_identity != package_split_identity
            or provenance.get("split_identity") != package_split_identity
        ):
            return
        evidence = confirmed_leakage_evidence(
            findings=[item.model_dump(mode="json") for item in scan.findings],
            provenance=provenance,
            expected_training_job_id=training_job.id,
            expected_plan_identity=plan_identity,
            expected_dataset_fingerprint=dataset,
            expected_split_identity=package_split_identity,
            expected_package_manifest_sha256=package_sha,
            included_features=set(included),
            scan_manifest_sha256=scan_manifest_sha,
        )
        if evidence is None:
            return
        metadata.append_artifact_trust_event(
            build_trust_event(
                training_job_id=training_job.id,
                status="Invalidated",
                reason_code="confirmed_leakage_included_predictor",
                dataset_fingerprint=dataset,
                plan_identity=plan_identity,
                package_manifest_sha256=package_sha,
                project_id=payload.project_id,
                evidence=evidence,
            )
        )

    def _heartbeat_loop(
        self,
        job: Job,
        lost: threading.Event,
        cancelled: threading.Event,
        cancel_process: threading.Event,
        stop: threading.Event,
        updates: queue.Queue[dict[str, object]],
    ) -> None:
        while not stop.wait(self.heartbeat_seconds):
            progress: dict[str, object] | None = None
            try:
                progress = updates.get_nowait()
            except queue.Empty:
                pass
            try:
                self.jobs.heartbeat(job.id, self.worker_id, progress)
            except RuntimeError:
                current = self.jobs.get(job.id)
                if current is None or current.worker_id != self.worker_id:
                    lost.set()
                    cancel_process.set()
                    self._log.error("job lease lost", job_id=job.id)
                    return
                if current.cancel_requested:
                    cancelled.set()
                    cancel_process.set()
                    self._log.info("job cancellation observed", job_id=job.id)
                    return
                lost.set()
                cancel_process.set()
                self._log.error("job heartbeat rejected", job_id=job.id)
                return
            except Exception as exc:
                self._log.warning("job heartbeat failed", job_id=job.id, error=str(exc))
                current = self.jobs.get(job.id)
                if current is None or current.worker_id != self.worker_id:
                    lost.set()
                    cancel_process.set()
                    return
                if current.cancel_requested:
                    cancelled.set()
                    cancel_process.set()
                    return

    def _command(
        self, job: Job
    ) -> tuple[list[str], Path, ResourceBudget, dict[str, object]]:
        payload_type = _PAYLOAD_TYPES.get(job.kind)
        if payload_type is None:
            raise ValueError(f"unsupported job type {job.kind!r}")
        payload = payload_type.model_validate(job.payload)
        base = [sys.executable, "-m", "glassbox"]
        metadata: dict[str, object] = {"operation": job.kind}
        cwd = Path.cwd()
        budget = ResourceBudget(
            memory_gb=self.settings.memory_gb,
            threads=self.settings.threads,
            time_minutes=self.settings.time_minutes,
        )
        if isinstance(payload, IngestPayload):
            source = self._existing_file(payload.input_path, "input_path")
            command = [
                *base,
                "ingest",
                str(source),
                "--footer",
                payload.footer,
                "--quiet",
            ]
            if payload.lenient:
                command.append("--lenient")
            metadata["input_path"] = str(source)
            if payload.source_name is not None:
                metadata["source_name"] = payload.source_name
        elif isinstance(payload, EdaPayload):
            budget = ResourceBudget(
                memory_gb=payload.memory_gb,
                threads=payload.threads,
                time_minutes=payload.time_minutes,
            )
            destination = self._attempt_directory(job) / "eda-evidence.json"
            command = [
                *base,
                "eda",
                payload.dataset_prefix,
                "--analyzers",
                ",".join(payload.analyzers),
                "--memory-gb",
                str(payload.memory_gb),
                "--threads",
                str(payload.threads),
                "--time-minutes",
                str(payload.time_minutes),
                "--format",
                "json",
                "--save-evidence",
                str(destination),
                "--quiet",
            ]
            if payload.target:
                command.extend(["--target", payload.target])
            if payload.preset:
                command.extend(["--preset", payload.preset])
            metadata["evidence_path"] = str(destination)
        elif isinstance(payload, TrainingPayload):
            plan_path = self._existing_file(payload.plan_path, "plan_path")
            from glassbox.plans.schema import load_plan, validate_approved_plan

            plan = load_plan(plan_path)
            approved_plan_identity = validate_approved_plan(plan)
            if plan.approval.status != "approved":
                raise ValueError("training jobs require an approved plan")
            first = next(iter(plan.configurations.values()))
            budget = ResourceBudget.model_validate(first.budget.model_dump())
            package_path = self._attempt_directory(job) / "package"
            if package_path.exists():
                raise ValueError("job package destination already exists")
            command = [
                *base,
                "run",
                "--plan",
                str(plan_path),
                "--out",
                str(package_path),
                "--yes",
                "--quiet",
            ]
            metadata["package_path"] = str(package_path)
            metadata["plan_identity"] = approved_plan_identity
            metadata["dataset_fingerprint"] = plan.dataset.fingerprint
            metadata["schema_fingerprint"] = plan.dataset.schema_fingerprint
        elif isinstance(payload, VerificationPayload):
            package_path = self._existing_directory(
                payload.package_path, "package_path"
            )
            if payload.tier and not payload.execute_generated_code:
                raise ValueError(
                    "reproduction tiers require explicit code authorization"
                )
            report_path = self._attempt_directory(job) / "verification.json"
            command = [
                *base,
                "verify",
                str(package_path),
                "--output",
                str(report_path),
                "--quiet",
            ]
            if payload.tier:
                command.extend(["--tier", payload.tier])
                if payload.dataset:
                    command.extend(["--dataset", payload.dataset])
            metadata["verification_report"] = str(report_path)
        elif isinstance(payload, PredictionPayload):
            package_path = self._existing_directory(
                payload.package_path, "package_path"
            )
            input_path = self._existing_file(payload.input_path, "input_path")
            output_path = Path(payload.output_path).expanduser().resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            if output_path.exists():
                raise ValueError("prediction output already exists")
            command = [
                *base,
                "predict",
                str(package_path),
                "--input",
                str(input_path),
                "--output",
                str(output_path),
                "--quiet",
            ]
            metadata["prediction_path"] = str(output_path)
        elif isinstance(payload, FailureAnalysisPayload):
            package_path = self._existing_directory(
                payload.package_path, "package_path"
            )
            dataset_path = self._existing_file(payload.dataset_path, "dataset_path")
            attempt = self._attempt_directory(job)
            request_path = attempt / "failure-analysis-request.json"
            report_path = attempt / "failure-analysis-report.json"
            request_document = {
                "schema_version": 1,
                "experiment_id": payload.experiment_id,
                "training_job_id": payload.training_job_id,
                "package_path": str(package_path),
                "dataset_path": str(dataset_path),
                "expected_package_manifest_sha256": (
                    payload.expected_package_manifest_sha256
                ),
                "analysis_config": payload.analysis_config.model_dump(mode="json"),
                "report_path": str(report_path),
            }
            request_path.write_text(
                json.dumps(
                    request_document,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ),
                encoding="utf-8",
            )
            budget = ResourceBudget(
                memory_gb=max(2.0, payload.analysis_config.memory_bytes / 1024**3),
                threads=1,
                time_minutes=payload.analysis_config.max_runtime_seconds / 60,
            )
            command = [
                sys.executable,
                "-m",
                "glassbox.orchestration.failure_analysis_job",
                "--request",
                str(request_path),
            ]
            metadata.update(
                {
                    "failure_analysis_report": str(report_path),
                    "experiment_id": payload.experiment_id,
                    "training_job_id": payload.training_job_id,
                    "eligibility_policy_version": payload.eligibility_policy_version,
                    "eligible_feature_count": payload.eligible_feature_count,
                }
            )
        elif isinstance(payload, ModelComparisonPayload):
            baseline_package = self._existing_directory(
                payload.baseline_package_path, "baseline_package_path"
            )
            candidate_package = self._existing_directory(
                payload.candidate_package_path, "candidate_package_path"
            )
            baseline_dataset_path = self._existing_file(
                payload.baseline_dataset_path, "baseline_dataset_path"
            )
            candidate_dataset_path = self._existing_file(
                payload.candidate_dataset_path, "candidate_dataset_path"
            )
            baseline_failure_report = (
                self._existing_file(
                    payload.baseline_failure_report_path,
                    "baseline_failure_report_path",
                )
                if payload.baseline_failure_report_path is not None
                else None
            )
            candidate_failure_report = (
                self._existing_file(
                    payload.candidate_failure_report_path,
                    "candidate_failure_report_path",
                )
                if payload.candidate_failure_report_path is not None
                else None
            )
            attempt = self._attempt_directory(job)
            request_path = attempt / "model-comparison-request.json"
            report_path = attempt / "model-comparison-report.json"
            row_index_path = attempt / "model-comparison-rows.jsonl"
            request_document = {
                "schema_version": 1,
                "baseline_experiment_id": payload.baseline_experiment_id,
                "candidate_experiment_id": payload.candidate_experiment_id,
                "baseline_training_job_id": payload.baseline_training_job_id,
                "candidate_training_job_id": payload.candidate_training_job_id,
                "baseline_package_path": str(baseline_package),
                "candidate_package_path": str(candidate_package),
                "baseline_dataset_path": str(baseline_dataset_path),
                "candidate_dataset_path": str(candidate_dataset_path),
                "expected_baseline_package_manifest_sha256": (
                    payload.expected_baseline_package_manifest_sha256
                ),
                "expected_candidate_package_manifest_sha256": (
                    payload.expected_candidate_package_manifest_sha256
                ),
                "comparison_config": payload.comparison_config.model_dump(mode="json"),
                "baseline_failure_report_path": (
                    str(baseline_failure_report)
                    if baseline_failure_report is not None
                    else None
                ),
                "baseline_failure_report_sha256": (
                    payload.baseline_failure_report_sha256
                ),
                "candidate_failure_report_path": (
                    str(candidate_failure_report)
                    if candidate_failure_report is not None
                    else None
                ),
                "candidate_failure_report_sha256": (
                    payload.candidate_failure_report_sha256
                ),
                "report_path": str(report_path),
                "row_index_path": str(row_index_path),
            }
            request_path.write_text(
                json.dumps(
                    request_document,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ),
                encoding="utf-8",
            )
            budget = ResourceBudget(
                memory_gb=max(2.0, payload.comparison_config.memory_bytes / 1024**3),
                threads=1,
                time_minutes=max(
                    5.0, payload.comparison_config.max_runtime_seconds / 60
                ),
            )
            command = [
                sys.executable,
                "-m",
                "glassbox.orchestration.model_comparison_job",
                "--request",
                str(request_path),
            ]
            metadata.update(
                {
                    "model_comparison_report": str(report_path),
                    "model_comparison_rows": str(row_index_path),
                    "baseline_experiment_id": payload.baseline_experiment_id,
                    "candidate_experiment_id": payload.candidate_experiment_id,
                    "baseline_training_job_id": payload.baseline_training_job_id,
                    "candidate_training_job_id": payload.candidate_training_job_id,
                }
            )
        elif isinstance(payload, ImprovementAdvicePayload):
            package_path = self._existing_directory(
                payload.package_path, "package_path"
            )
            plan_path = self._existing_file(payload.plan_path, "plan_path")
            failure_report = (
                self._existing_file(payload.failure_report_path, "failure_report_path")
                if payload.failure_report_path is not None
                else None
            )
            comparison_report = (
                self._existing_file(
                    payload.comparison_report_path, "comparison_report_path"
                )
                if payload.comparison_report_path is not None
                else None
            )
            attempt = self._attempt_directory(job)
            request_path = attempt / "improvement-advice-request.json"
            report_path = attempt / "improvement-advice-report.json"
            request_document = {
                "schema_version": 1,
                "experiment_id": payload.experiment_id,
                "training_job_id": payload.training_job_id,
                "package_path": str(package_path),
                "plan_path": str(plan_path),
                "expected_package_manifest_sha256": (
                    payload.expected_package_manifest_sha256
                ),
                "failure_report_path": (
                    str(failure_report) if failure_report is not None else None
                ),
                "failure_report_sha256": payload.failure_report_sha256,
                "comparison_report_path": (
                    str(comparison_report) if comparison_report is not None else None
                ),
                "comparison_report_sha256": payload.comparison_report_sha256,
                "eligibility_policy_version": payload.eligibility_policy_version,
                "blocked_features": payload.blocked_features,
                "analysis_config": payload.analysis_config.model_dump(mode="json"),
                "report_path": str(report_path),
            }
            request_path.write_text(
                json.dumps(
                    request_document,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ),
                encoding="utf-8",
            )
            command = [
                sys.executable,
                "-m",
                "glassbox.orchestration.improvement_advice_job",
                "--request",
                str(request_path),
            ]
            budget = ResourceBudget(
                memory_gb=self.settings.memory_gb,
                threads=1,
                time_minutes=self.settings.time_minutes,
            )
            metadata.update(
                {
                    "improvement_advice_report": str(report_path),
                    "experiment_id": payload.experiment_id,
                    "training_job_id": payload.training_job_id,
                    "failure_analysis_job_id": payload.failure_analysis_job_id,
                    "model_comparison_job_id": payload.model_comparison_job_id,
                    "failure_report_path": (
                        str(failure_report) if failure_report is not None else None
                    ),
                    "comparison_report_path": (
                        str(comparison_report)
                        if comparison_report is not None
                        else None
                    ),
                }
            )
        elif isinstance(payload, PlanPayload):
            plan_directory = self.settings.home / "plans"
            plan_directory.mkdir(parents=True, exist_ok=True)
            destination = plan_directory / f"{job.id}.yaml"
            if destination.exists():
                raise ValueError("job plan destination already exists")
            command = [
                *base,
                "plan",
                payload.dataset_prefix,
                "--target",
                payload.target,
                "--output-yaml",
                str(destination),
                "--format",
                "json",
                "--quiet",
            ]
            for column in payload.exclude_columns:
                command.extend(["--exclude", column])
            metadata["plan_path"] = str(destination)
        elif isinstance(payload, PlanValidationPayload):
            plan_path = self._existing_file(payload.plan_path, "plan_path")
            command = [*base, "plan-validate", str(plan_path), "--quiet"]
            metadata["plan_path"] = str(plan_path)
        elif isinstance(payload, PlanApprovalPayload):
            plan_path = self._existing_file(payload.plan_path, "plan_path")
            from glassbox.plans.schema import load_plan, plan_identity

            plan = load_plan(plan_path)
            if plan_identity(plan) != payload.expected_plan_identity:
                raise ValueError("plan identity changed after review")
            if plan.approval.status != "pending":
                raise ValueError("only a pending plan can be approved")
            command = [*base, "plan-approve", str(plan_path), "--quiet"]
            metadata["plan_path"] = str(plan_path)
            metadata["plan_identity"] = payload.expected_plan_identity
        elif isinstance(payload, LeakageScanPayload):
            validate_registered_scan(self.settings.home, payload)
            attempt = self._attempt_directory(job)
            payload_path = attempt / "leakage-request.json"
            payload_path.write_text(payload.model_dump_json(), encoding="utf-8")
            budget = ResourceBudget(
                memory_gb=max(2.0, payload.limits.memory_bytes / 1024**3 * 1.5),
                threads=1,
                time_minutes=(payload.limits.time_seconds + 60) / 60,
            )
            command = [
                sys.executable,
                "-m",
                "glassbox.orchestration.leakage_job",
                "--home",
                str(self.settings.home),
                "--job-id",
                job.id,
                "--payload",
                str(payload_path),
            ]
            metadata["scan_artifact_path"] = str(
                self.settings.home / "leakage" / job.id
            )
            metadata["project_id"] = payload.project_id
            metadata["dataset_fingerprint"] = payload.dataset_fingerprint
        else:
            raise ValueError("unsupported job payload")
        metadata["attempt"] = job.attempts
        return command, cwd, budget, metadata

    def _attempt_directory(self, job: Job) -> Path:
        path = self.settings.home / "jobs" / job.id / f"attempt-{job.attempts}"
        path.mkdir(parents=True, exist_ok=False)
        return path

    @staticmethod
    def _existing_file(value: str, field: str) -> Path:
        path = Path(value).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"{field} must identify an existing file")
        return path

    @staticmethod
    def _existing_directory(value: str, field: str) -> Path:
        path = Path(value).expanduser().resolve()
        if not path.is_dir():
            raise ValueError(f"{field} must identify an existing directory")
        return path

    def _child_environment(
        self, budget: ResourceBudget, *, job_id: str | None = None
    ) -> dict[str, str]:
        environment = {
            "GLASSBOX_HOME": str(self.settings.home.resolve()),
            "GLASSBOX_MEMORY_GB": str(budget.memory_gb),
            "GLASSBOX_THREADS": str(budget.threads),
            "GLASSBOX_TIME_MINUTES": str(budget.time_minutes),
            "GLASSBOX_JOB_BACKEND": self.settings.job_backend,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if self.settings.database_url is not None:
            environment["GLASSBOX_DATABASE_URL"] = (
                self.settings.database_url.get_secret_value()
            )
        if job_id is not None:
            environment["GLASSBOX_JOB_ID"] = job_id
        return environment

    @staticmethod
    def _queue_progress(
        item: dict[str, object], attempt: int, updates: queue.Queue[dict[str, object]]
    ) -> None:
        raw_completed = item.get("completed_units", item.get("completed"))
        raw_total = item.get("total_units", item.get("total"))
        try:
            progress = ProgressV1(
                stage=str(item.get("stage", "execution"))[:120] or "execution",
                status="running",
                completed_units=(
                    raw_completed if isinstance(raw_completed, int) else None
                ),
                total_units=(raw_total if isinstance(raw_total, int) else None),
                message=(
                    str(item["message"])[:500]
                    if item.get("message") is not None
                    else None
                ),
                attempt=attempt,
            ).model_dump(mode="json")
        except ValueError:
            return
        try:
            updates.put_nowait(progress)
        except queue.Full:
            try:
                updates.get_nowait()
            except queue.Empty:
                pass
            updates.put_nowait(progress)

    def _structured_result(
        self, job: Job, run_result: RunnerResult, metadata: dict[str, object]
    ) -> dict[str, object]:
        result = {
            "schema_version": 1,
            "operation": job.kind,
            "status": "succeeded",
            "attempt": job.attempts,
            "wall_seconds": round(run_result.wall_seconds, 6),
            "peak_rss_mb": round(run_result.peak_rss_mb, 3),
            **metadata,
        }
        report_path = metadata.get("verification_report")
        if isinstance(report_path, str) and Path(report_path).is_file():
            try:
                report = json.loads(Path(report_path).read_text(encoding="utf-8"))
                result["verification_status"] = report.get("status")
                result["achieved_tier"] = report.get("achieved_tier")
            except (OSError, json.JSONDecodeError):
                result["verification_status"] = "report_unreadable"
        if job.kind == "leakage_scan":
            from glassbox.orchestration.leakage_artifacts import (
                scan_artifact_path,
                verify_scan_artifact,
            )

            expected_project = metadata.get("project_id")
            if not isinstance(expected_project, str):
                raise ValueError("scan project identity is missing")
            verify_scan_artifact(
                self.settings.home, job.id, expected_project_id=expected_project
            )
            manifest = scan_artifact_path(self.settings.home, job.id) / "manifest.json"
            result["artifact_manifest_sha256"] = hashlib.sha256(
                manifest.read_bytes()
            ).hexdigest()
        elif job.kind == "training":
            from glassbox.artifacts.package import verify_manifest
            from glassbox.provenance.artifacts import verify_execution_provenance

            raw_package = metadata.get("package_path")
            if not isinstance(raw_package, str):
                raise ValueError("training package path is missing")
            expected_plan_identity = metadata.get("plan_identity")
            expected_dataset_fingerprint = metadata.get("dataset_fingerprint")
            expected_schema_fingerprint = metadata.get("schema_fingerprint")
            if (
                not isinstance(expected_plan_identity, str)
                or not isinstance(expected_dataset_fingerprint, str)
                or not isinstance(expected_schema_fingerprint, str)
            ):
                raise ValueError("training provenance identities are missing")
            package_path = self._existing_directory(raw_package, "package_path")
            failures = verify_manifest(package_path)
            if failures:
                raise ValueError(
                    "training package verification failed before job completion: "
                    + ", ".join(failures)
                )
            manifest_path = package_path / "manifest.json"
            package_manifest_sha256 = hashlib.sha256(
                manifest_path.read_bytes()
            ).hexdigest()
            verify_execution_provenance(
                package_path,
                trusted_training_job_id=job.id,
                trusted_package_manifest_sha256=package_manifest_sha256,
                expected_dataset_fingerprint=expected_dataset_fingerprint,
                expected_schema_fingerprint=expected_schema_fingerprint,
                expected_plan_identity=expected_plan_identity,
            )
            result["training_job_id"] = job.id
            result["package_manifest_sha256"] = package_manifest_sha256
        elif job.kind == "failure_analysis":
            from glassbox.reporting.failure_analysis import FailureAnalysisReport

            report_value = metadata.get("failure_analysis_report")
            if not isinstance(report_value, str):
                raise ValueError("failure analysis report path is missing")
            report_path = self._existing_file(report_value, "failure_analysis_report")
            if report_path.stat().st_size > 1024 * 1024:
                raise ValueError(
                    "failure analysis report exceeds the API artifact limit"
                )
            report = FailureAnalysisReport.model_validate_json(report_path.read_bytes())
            if not report.verify_hash():
                raise ValueError("failure analysis report hash verification failed")
            result["failure_analysis_report_sha256"] = hashlib.sha256(
                report_path.read_bytes()
            ).hexdigest()
            result["analysis_report_hash"] = report.report_hash
            result["evidence_package_manifest_sha256"] = (
                report.evidence_identity.package_manifest_sha256
            )
            result["analysis_engine_version"] = report.provenance.engine_version
        elif job.kind == "model_comparison":
            from glassbox.reporting.model_comparison import ModelComparisonReport

            report_value = metadata.get("model_comparison_report")
            if not isinstance(report_value, str):
                raise ValueError("model comparison report path is missing")
            report_path = self._existing_file(report_value, "model_comparison_report")
            if report_path.stat().st_size > 4 * 1024 * 1024:
                raise ValueError(
                    "model comparison report exceeds the API artifact limit"
                )
            report_bytes = report_path.read_bytes()
            report = ModelComparisonReport.model_validate_json(report_bytes)
            if not report.verify_hash():
                raise ValueError("model comparison report hash verification failed")
            if (
                report.baseline.training_job_id
                != metadata.get("baseline_training_job_id")
                or report.candidate.training_job_id
                != metadata.get("candidate_training_job_id")
                or report.baseline.experiment_id
                != metadata.get("baseline_experiment_id")
                or report.candidate.experiment_id
                != metadata.get("candidate_experiment_id")
            ):
                raise ValueError("model comparison report run binding mismatch")
            result["model_comparison_report_sha256"] = hashlib.sha256(
                report_bytes
            ).hexdigest()
            result["model_comparison_report_hash"] = report.report_sha256
            result["compatibility_outcome"] = report.compatibility.outcome
            result["alignment_sha256"] = report.alignment_sha256
            result["row_index_sha256"] = report.row_index_sha256
            result["model_comparison_rows"] = (
                str(metadata.get("model_comparison_rows"))
                if report.row_index_sha256 is not None
                else None
            )
        elif job.kind == "improvement_advice":
            from glassbox.reporting.failure_analysis import FailureAnalysisReport
            from glassbox.reporting.improvement_advice import (
                ImprovementAdviceReport,
            )
            from glassbox.reporting.model_comparison import ModelComparisonReport

            report_value = metadata.get("improvement_advice_report")
            if not isinstance(report_value, str):
                raise ValueError("improvement advice report path is missing")
            report_path = self._existing_file(report_value, "improvement_advice_report")
            if report_path.stat().st_size > 4 * 1024 * 1024:
                raise ValueError("improvement advice report exceeds the API limit")
            report_bytes = report_path.read_bytes()
            report = ImprovementAdviceReport.model_validate_json(report_bytes)
            if not report.verify_hash():
                raise ValueError("improvement advice report hash verification failed")
            if report.evidence_identity.experiment_id != metadata.get(
                "experiment_id"
            ) or report.evidence_identity.training_job_id != metadata.get(
                "training_job_id"
            ):
                raise ValueError("improvement advice report run binding mismatch")
            failure_path = metadata.get("failure_report_path")
            comparison_path = metadata.get("comparison_report_path")
            if failure_path is None:
                if report.evidence_identity.failure_report_sha256 is not None:
                    raise ValueError("improvement advice F1-B binding mismatch")
            else:
                if not isinstance(failure_path, str):
                    raise ValueError("improvement advice F1-B path is invalid")
                failure_report = FailureAnalysisReport.model_validate_json(
                    self._existing_file(
                        failure_path, "failure_report_path"
                    ).read_bytes()
                )
                if (
                    not failure_report.verify_hash()
                    or report.evidence_identity.failure_report_sha256
                    != failure_report.report_hash
                ):
                    raise ValueError("improvement advice F1-B binding mismatch")
            if comparison_path is None:
                if report.evidence_identity.comparison_report_sha256 is not None:
                    raise ValueError("improvement advice F1-D binding mismatch")
            else:
                if not isinstance(comparison_path, str):
                    raise ValueError("improvement advice F1-D path is invalid")
                comparison_report = ModelComparisonReport.model_validate_json(
                    self._existing_file(
                        comparison_path, "comparison_report_path"
                    ).read_bytes()
                )
                if (
                    not comparison_report.verify_hash()
                    or report.evidence_identity.comparison_report_sha256
                    != comparison_report.report_sha256
                ):
                    raise ValueError("improvement advice F1-D binding mismatch")
            result["improvement_advice_report_sha256"] = hashlib.sha256(
                report_bytes
            ).hexdigest()
            result["improvement_advice_report_hash"] = report.report_sha256
            result["improvement_advice_status"] = report.status
            result["improvement_advice_recommendation_count"] = len(
                report.recommendations
            )
        return result

    def _record_failure(self, job: Job, reason: str, message: str) -> dict[str, object]:
        try:
            failed = self.jobs.fail(job.id, self.worker_id, reason, message)
            return {"job_id": job.id, "status": failed.status.value, "reason": reason}
        except Exception:
            self._log.error("could not persist job failure", job_id=job.id)
            return {"job_id": job.id, "status": "ownership_lost", "reason": reason}


def install_shutdown_handlers(
    stop_event: threading.Event,
) -> dict[int, signal.Handlers]:
    """Install portable SIGINT/SIGTERM handlers and return their predecessors."""
    previous: dict[int, signal.Handlers] = {}
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        signal_value = getattr(signal, name, None)
        if signal_value is None:
            continue
        try:
            previous[int(signal_value)] = cast(
                signal.Handlers, signal.getsignal(signal_value)
            )
            signal.signal(signal_value, lambda _signum, _frame: stop_event.set())
        except (ValueError, OSError):
            continue
    return previous


def restore_shutdown_handlers(previous: dict[int, signal.Handlers]) -> None:
    for number, handler in previous.items():
        try:
            signal.signal(number, handler)
        except (ValueError, OSError):
            continue
