"""Deterministic resolution of requested training modes before plan approval."""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RequestedTrainingMode = Literal["auto", "in_memory", "out_of_core"]
ResolvedTrainingMode = Literal["IN_MEMORY", "OUT_OF_CORE"]
PLANNER_POLICY_VERSION = "m4-training-mode-v1"
DEFAULT_ADMISSION_FRACTION = 0.70
HOST_HEADROOM_BYTES = 256 * 1024**2


class TrainingModePlanningError(ValueError):
    """Raised when no requested compatible mode passes resource admission."""


class TrainingModeDecision(BaseModel):
    """Approval-bound mode choice and the evidence used to make it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    requested_mode: RequestedTrainingMode
    resolved_mode: ResolvedTrainingMode
    selected_model: str = Field(min_length=1)
    task: str = Field(min_length=1)
    dataset_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    preprocessing_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_estimate_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    split_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_rows: int = Field(ge=1)
    validation_rows: int = Field(ge=0)
    planner_policy_version: str = PLANNER_POLICY_VERSION
    capability_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    estimated_in_memory_peak_bytes: int | None = Field(default=None, ge=1)
    estimated_out_of_core_peak_bytes: int | None = Field(default=None, ge=1)
    configured_budget_bytes: int = Field(ge=1)
    configured_threads: int = Field(ge=1)
    configured_time_minutes: float = Field(gt=0, allow_inf_nan=False)
    planning_host_available_bytes: int = Field(ge=0)
    out_of_core_scratch_required_bytes: int = Field(default=0, ge=0)
    planning_scratch_available_bytes: int | None = Field(default=None, ge=0)
    admission_fraction: float = Field(
        default=DEFAULT_ADMISSION_FRACTION,
        gt=0,
        le=1,
        allow_inf_nan=False,
    )
    host_headroom_bytes: int = Field(default=HOST_HEADROOM_BYTES, ge=0)
    admissible_modes: list[ResolvedTrainingMode]
    rejected_alternatives: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    decision_identity: str = Field(pattern=r"^[0-9a-f]{64}$")


def capability_identity(
    *,
    model: str,
    tasks: tuple[str, ...],
    supports_in_memory: bool,
    supports_out_of_core: bool,
    registry_version: str = "trainer-capabilities-v1",
) -> str:
    """Hash the registry capability facts used by the mode resolver."""
    payload = {
        "registry_version": registry_version,
        "model": model,
        "tasks": sorted(tasks),
        "supports_in_memory": supports_in_memory,
        "supports_out_of_core": supports_out_of_core,
    }
    return _identity(payload)


def resolve_training_mode(
    *,
    requested_mode: RequestedTrainingMode,
    selected_model: str,
    task: str,
    dataset_identity: str,
    schema_identity: str,
    preprocessing_identity: str,
    model_estimate_identity: str,
    split_identity: str,
    training_rows: int,
    validation_rows: int,
    tasks: tuple[str, ...],
    supports_in_memory: bool,
    supports_out_of_core: bool,
    capability_id: str,
    estimated_in_memory_peak_bytes: int | None,
    estimated_out_of_core_peak_bytes: int | None,
    configured_budget_bytes: int,
    configured_threads: int,
    configured_time_minutes: float,
    planning_host_available_bytes: int,
    out_of_core_compatible: bool = True,
    out_of_core_incompatibility_reason: str | None = None,
    out_of_core_scratch_required_bytes: int = 0,
    planning_scratch_available_bytes: int | None = None,
    admission_fraction: float = DEFAULT_ADMISSION_FRACTION,
    host_headroom_bytes: int = HOST_HEADROOM_BYTES,
    assumptions: list[str] | None = None,
) -> TrainingModeDecision:
    """Resolve a mode using immutable estimates and injected resource snapshots.

    Memory estimates are admitted against the existing 70% budget policy and
    planning-time host availability plus the coordinator's 256 MiB estimate
    headroom. These are admission estimates, not reservations or guarantees.
    """
    if task not in tasks:
        raise TrainingModePlanningError(
            f"model {selected_model!r} does not support task {task!r}"
        )
    if training_rows < 1 or validation_rows < 0:
        raise TrainingModePlanningError("partition row counts are invalid")
    if (
        configured_budget_bytes <= 0
        or planning_host_available_bytes < 0
        or configured_threads < 1
        or configured_time_minutes <= 0
    ):
        raise TrainingModePlanningError("resource planning inputs are invalid")
    if not 0 < admission_fraction <= 1 or host_headroom_bytes < 0:
        raise TrainingModePlanningError("admission policy inputs are invalid")
    if out_of_core_scratch_required_bytes < 0:
        raise TrainingModePlanningError("scratch estimate cannot be negative")

    budget_limit = int(configured_budget_bytes * admission_fraction)
    rejected: list[str] = []
    admissible: list[ResolvedTrainingMode] = []

    in_memory_ok, in_memory_reason = _admit(
        label="in-memory",
        supported=supports_in_memory,
        estimate=estimated_in_memory_peak_bytes,
        budget_limit=budget_limit,
        available=planning_host_available_bytes,
        host_headroom=host_headroom_bytes,
    )
    if in_memory_ok:
        admissible.append("IN_MEMORY")
    elif in_memory_reason:
        rejected.append(in_memory_reason)

    out_of_core_ok = supports_out_of_core and out_of_core_compatible
    if not supports_out_of_core:
        rejected.append(f"{selected_model} has no registered out-of-core trainer")
    elif not out_of_core_compatible:
        rejected.append(
            out_of_core_incompatibility_reason
            or "approved preprocessing is unsupported by the out-of-core trainer"
        )
    if out_of_core_ok:
        out_of_core_ok, out_of_core_reason = _admit(
            label="out-of-core",
            supported=True,
            estimate=estimated_out_of_core_peak_bytes,
            budget_limit=budget_limit,
            available=planning_host_available_bytes,
            host_headroom=host_headroom_bytes,
        )
        if out_of_core_ok and out_of_core_scratch_required_bytes:
            if planning_scratch_available_bytes is None:
                out_of_core_ok = False
                out_of_core_reason = (
                    "out-of-core mode needs a scratch-space snapshot, but none "
                    "was available during planning"
                )
            elif planning_scratch_available_bytes < out_of_core_scratch_required_bytes:
                out_of_core_ok = False
                out_of_core_reason = (
                    "out-of-core scratch estimate exceeds available planning-time "
                    f"disk ({out_of_core_scratch_required_bytes:,} > "
                    f"{planning_scratch_available_bytes:,} bytes)"
                )
        if out_of_core_ok:
            admissible.append("OUT_OF_CORE")
        elif out_of_core_reason:
            rejected.append(out_of_core_reason)

    requested_supported_modes: list[ResolvedTrainingMode]
    if requested_mode == "in_memory":
        requested_supported_modes = ["IN_MEMORY"]
    elif requested_mode == "out_of_core":
        requested_supported_modes = ["OUT_OF_CORE"]
    else:
        requested_supported_modes = ["IN_MEMORY", "OUT_OF_CORE"]

    selected = next(
        (mode for mode in requested_supported_modes if mode in admissible), None
    )
    if selected is None:
        details = "; ".join(rejected) or "no compatible execution mode is registered"
        raise TrainingModePlanningError(
            f"requested training mode {requested_mode!r} is not admissible for "
            f"{selected_model}: {details}"
        )

    if requested_mode == "auto":
        if selected == "IN_MEMORY":
            reason = (
                "in-memory is preferred when both modes are compatible and admitted"
                if "OUT_OF_CORE" in admissible
                else "in-memory is the only compatible and admitted mode"
            )
        else:
            reason = "in-memory is not admissible; the compatible out-of-core mode fits"
    else:
        reason = f"the user explicitly requested {selected.lower()}"
    identity_payload = {
        "schema_version": 1,
        "requested_mode": requested_mode,
        "resolved_mode": selected,
        "selected_model": selected_model,
        "task": task,
        "dataset_identity": dataset_identity,
        "schema_identity": schema_identity,
        "preprocessing_identity": preprocessing_identity,
        "model_estimate_identity": model_estimate_identity,
        "split_identity": split_identity,
        "training_rows": training_rows,
        "validation_rows": validation_rows,
        "planner_policy_version": PLANNER_POLICY_VERSION,
        "capability_identity": capability_id,
        "estimated_in_memory_peak_bytes": estimated_in_memory_peak_bytes,
        "estimated_out_of_core_peak_bytes": estimated_out_of_core_peak_bytes,
        "configured_budget_bytes": configured_budget_bytes,
        "configured_threads": configured_threads,
        "configured_time_minutes": configured_time_minutes,
        "planning_host_available_bytes": planning_host_available_bytes,
        "out_of_core_scratch_required_bytes": out_of_core_scratch_required_bytes,
        "planning_scratch_available_bytes": planning_scratch_available_bytes,
        "admission_fraction": admission_fraction,
        "host_headroom_bytes": host_headroom_bytes,
        "admissible_modes": admissible,
        "rejected_alternatives": rejected,
        "reason": reason,
        "assumptions": assumptions or [],
    }
    return TrainingModeDecision(
        requested_mode=requested_mode,
        resolved_mode=selected,
        selected_model=selected_model,
        task=task,
        dataset_identity=dataset_identity,
        schema_identity=schema_identity,
        preprocessing_identity=preprocessing_identity,
        model_estimate_identity=model_estimate_identity,
        split_identity=split_identity,
        training_rows=training_rows,
        validation_rows=validation_rows,
        capability_identity=capability_id,
        estimated_in_memory_peak_bytes=estimated_in_memory_peak_bytes,
        estimated_out_of_core_peak_bytes=estimated_out_of_core_peak_bytes,
        configured_budget_bytes=configured_budget_bytes,
        configured_threads=configured_threads,
        configured_time_minutes=configured_time_minutes,
        planning_host_available_bytes=planning_host_available_bytes,
        out_of_core_scratch_required_bytes=out_of_core_scratch_required_bytes,
        planning_scratch_available_bytes=planning_scratch_available_bytes,
        admission_fraction=admission_fraction,
        host_headroom_bytes=host_headroom_bytes,
        admissible_modes=admissible,
        rejected_alternatives=rejected,
        reason=reason,
        assumptions=assumptions or [],
        decision_identity=_identity(identity_payload),
    )


def _admit(
    *,
    label: str,
    supported: bool,
    estimate: int | None,
    budget_limit: int,
    available: int,
    host_headroom: int,
) -> tuple[bool, str | None]:
    if not supported:
        return False, f"{label} mode is not supported by the selected model"
    if estimate is None:
        return False, f"{label} memory estimate is unavailable"
    if estimate <= 0:
        return False, f"{label} memory estimate must be positive"
    if estimate > budget_limit:
        return (
            False,
            f"{label} estimate {estimate:,} bytes exceeds configured admission "
            f"limit {budget_limit:,} bytes",
        )
    required = estimate + host_headroom
    if available < required:
        return (
            False,
            f"{label} estimate plus host headroom requires {required:,} bytes "
            f"available; planning snapshot has {available:,} bytes",
        )
    return True, None


def _identity(payload: object) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_training_mode_decision(decision: TrainingModeDecision) -> bool:
    """Check that serialized decision evidence matches its stable identity."""
    return decision.decision_identity == _identity(
        decision.model_dump(mode="json", exclude={"decision_identity"})
    )
