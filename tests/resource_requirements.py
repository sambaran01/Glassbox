"""Explicit host prerequisites for resource-dependent test executions.

These checks run before a test starts a Glassbox operation or native model.
They do not catch failures after execution begins: a runtime admission failure,
OOM, or subprocess failure remains a test failure.
"""

from __future__ import annotations

import os

import psutil
import pytest

from glassbox.modeling.incremental_config import LightGBMSequenceConfig
from glassbox.modeling.lightgbm_sequence import lightgbm_sequence_memory_estimate
from glassbox.modeling.training_mode import HOST_HEADROOM_BYTES
from glassbox.orchestration.coordinator import _ADMISSION_HEADROOM_BYTES

GLASSBOX_ADMISSION_FLOOR_BYTES = _ADMISSION_HEADROOM_BYTES
PLANNING_HEADROOM_BYTES = HOST_HEADROOM_BYTES
TEST_PROCESS_RESERVE_BYTES = 512 * 1024**2
LIGHTWEIGHT_TEST_RESERVE_BYTES = 256 * 1024**2


def require_available_memory(*, required_bytes: int, purpose: str) -> None:
    """Skip a resource test before work, or fail in strict CI mode.

    ``GLASSBOX_REQUIRE_RESOURCE_TESTS=1`` turns an unmet precondition into a
    hard failure. Resource-specific CI jobs use this so a runner cannot report
    success while silently skipping the tests it was provisioned to execute.
    """
    if required_bytes < 1:
        raise ValueError("required_bytes must be positive")
    available = int(psutil.virtual_memory().available)
    if available >= required_bytes:
        return

    message = (
        f"{purpose} prerequisite not met before execution: requires "
        f"{required_bytes:,} bytes ({required_bytes / 1024**3:.2f} GiB) "
        f"available; measured {available:,} bytes "
        f"({available / 1024**3:.2f} GiB). Production admission remains "
        "enabled; failures after the workload starts are not converted to skips."
    )
    strict = os.environ.get("GLASSBOX_REQUIRE_RESOURCE_TESTS", "").lower() in {
        "1",
        "true",
        "yes",
    }
    if strict:
        pytest.fail(message, pytrace=False)
    pytest.skip(message)


def require_glassbox_cli_test_memory(
    *, purpose: str, test_process_reserve_bytes: int = LIGHTWEIGHT_TEST_RESERVE_BYTES
) -> None:
    """Require the coordinator floor plus headroom for the active test runner."""
    require_available_memory(
        required_bytes=GLASSBOX_ADMISSION_FLOOR_BYTES + test_process_reserve_bytes,
        purpose=purpose,
    )


def require_generated_training_test_memory(
    *, purpose: str, estimated_peak_bytes: int | None = None
) -> None:
    """Preflight a generated workflow with its estimate and runner reserve."""
    minimum = (
        GLASSBOX_ADMISSION_FLOOR_BYTES
        + PLANNING_HEADROOM_BYTES
        + TEST_PROCESS_RESERVE_BYTES
    )
    required = max(
        minimum,
        estimated_peak_bytes + PLANNING_HEADROOM_BYTES + TEST_PROCESS_RESERVE_BYTES
        if estimated_peak_bytes is not None
        else minimum,
    )
    require_available_memory(required_bytes=required, purpose=purpose)


def require_model_execution_test_memory(
    *, estimated_peak_bytes: int, purpose: str
) -> None:
    """Require a model estimate, production planning headroom, and test reserve."""
    require_available_memory(
        required_bytes=(
            estimated_peak_bytes + PLANNING_HEADROOM_BYTES + TEST_PROCESS_RESERVE_BYTES
        ),
        purpose=purpose,
    )


def require_lightgbm_sequence_test_memory(
    *, train_rows: int, validation_rows: int, feature_count: int
) -> None:
    """Skip native-training lifecycle tests before planner admission if underfunded.

    The test reserve is intentionally additional to production admission. This
    keeps concurrent test-runner allocations from invalidating a run after its
    approved memory decision. Deterministic rejection behavior is covered by
    unit tests independently of the host's current free memory.
    """
    estimate = sum(
        lightgbm_sequence_memory_estimate(
            train_rows=train_rows,
            validation_rows=validation_rows,
            feature_count=feature_count,
            target_row_bytes=16,
            settings=LightGBMSequenceConfig(),
        ).values()
    )
    required = estimate + HOST_HEADROOM_BYTES + TEST_PROCESS_RESERVE_BYTES
    require_available_memory(
        required_bytes=required,
        purpose="LightGBM native lifecycle",
    )
