"""Deterministic resource-aware training mode resolution."""

from __future__ import annotations

import pytest

from glassbox.modeling.training_mode import (
    TrainingModeDecision,
    TrainingModePlanningError,
    resolve_training_mode,
    verify_training_mode_decision,
)


def _resolve(**overrides: object) -> TrainingModeDecision:
    values: dict[str, object] = {
        "requested_mode": "auto",
        "selected_model": "lightgbm",
        "task": "binary_classification",
        "dataset_identity": "1" * 64,
        "schema_identity": "2" * 64,
        "preprocessing_identity": "3" * 64,
        "model_estimate_identity": "6" * 64,
        "split_identity": "4" * 64,
        "training_rows": 1000,
        "validation_rows": 200,
        "tasks": ("binary_classification", "regression"),
        "supports_in_memory": True,
        "supports_out_of_core": True,
        "capability_id": "5" * 64,
        "estimated_in_memory_peak_bytes": 500,
        "estimated_out_of_core_peak_bytes": 400,
        "configured_budget_bytes": 1000,
        "configured_threads": 1,
        "configured_time_minutes": 5.0,
        "planning_host_available_bytes": 2000,
        "host_headroom_bytes": 0,
    }
    values.update(overrides)
    return resolve_training_mode(**values)  # type: ignore[arg-type]


def test_auto_prefers_in_memory_when_both_modes_are_admissible() -> None:
    decision = _resolve()
    assert decision.resolved_mode == "IN_MEMORY"
    assert decision.admissible_modes == ["IN_MEMORY", "OUT_OF_CORE"]
    assert "preferred" in decision.reason
    assert verify_training_mode_decision(decision)


def test_auto_uses_out_of_core_when_in_memory_exceeds_budget() -> None:
    decision = _resolve(estimated_in_memory_peak_bytes=800)
    assert decision.resolved_mode == "OUT_OF_CORE"
    assert any("in-memory estimate" in item for item in decision.rejected_alternatives)


def test_no_admissible_mode_fails_closed() -> None:
    with pytest.raises(TrainingModePlanningError, match="not admissible"):
        _resolve(
            estimated_in_memory_peak_bytes=800,
            estimated_out_of_core_peak_bytes=900,
        )


def test_single_mode_capabilities_are_respected() -> None:
    memory = _resolve(supports_out_of_core=False, estimated_out_of_core_peak_bytes=None)
    assert memory.resolved_mode == "IN_MEMORY"
    with pytest.raises(TrainingModePlanningError, match="no registered out-of-core"):
        _resolve(
            requested_mode="out_of_core",
            supports_out_of_core=False,
            estimated_out_of_core_peak_bytes=None,
        )
    incremental = _resolve(
        selected_model="sgd_classifier",
        tasks=("binary_classification",),
        supports_in_memory=False,
        estimated_in_memory_peak_bytes=None,
    )
    assert incremental.resolved_mode == "OUT_OF_CORE"


def test_explicit_modes_are_never_replaced_by_an_alternative() -> None:
    assert _resolve(requested_mode="in_memory").resolved_mode == "IN_MEMORY"
    assert _resolve(requested_mode="out_of_core").resolved_mode == "OUT_OF_CORE"
    with pytest.raises(TrainingModePlanningError, match="out_of_core"):
        _resolve(
            requested_mode="out_of_core",
            estimated_out_of_core_peak_bytes=900,
        )


def test_explicit_out_of_core_mode_rejects_insufficient_host_availability() -> None:
    with pytest.raises(
        TrainingModePlanningError,
        match="estimate plus host headroom requires 500 bytes available",
    ):
        _resolve(
            requested_mode="out_of_core",
            estimated_out_of_core_peak_bytes=400,
            planning_host_available_bytes=499,
            host_headroom_bytes=100,
        )


def test_preprocessing_and_scratch_constraints_reject_out_of_core() -> None:
    with pytest.raises(TrainingModePlanningError, match="unsupported preprocessing"):
        _resolve(
            requested_mode="out_of_core",
            out_of_core_compatible=False,
            out_of_core_incompatibility_reason="unsupported preprocessing",
        )
    with pytest.raises(TrainingModePlanningError, match="scratch estimate"):
        _resolve(
            requested_mode="out_of_core",
            out_of_core_scratch_required_bytes=101,
            planning_scratch_available_bytes=100,
        )


def test_host_availability_is_a_decision_input_not_a_runtime_fallback() -> None:
    roomy = _resolve(planning_host_available_bytes=2000)
    constrained = _resolve(planning_host_available_bytes=450)
    assert roomy.resolved_mode == "IN_MEMORY"
    assert constrained.resolved_mode == "OUT_OF_CORE"
    assert roomy.decision_identity != constrained.decision_identity


def test_identity_binds_dataset_split_budget_and_resolved_mode() -> None:
    first = _resolve()
    same = _resolve()
    changed = _resolve(dataset_identity="9" * 64)
    assert first.decision_identity == same.decision_identity
    assert first.decision_identity != changed.decision_identity
    mutated = first.model_copy(update={"resolved_mode": "OUT_OF_CORE"})
    assert not verify_training_mode_decision(mutated)


def test_invalid_partition_and_budget_inputs_reject() -> None:
    with pytest.raises(TrainingModePlanningError, match="row counts"):
        _resolve(training_rows=0)
    with pytest.raises(TrainingModePlanningError, match="resource planning inputs"):
        _resolve(configured_budget_bytes=0)
