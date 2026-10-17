"""Explicit host prerequisites for tests that exercise native LightGBM."""

from __future__ import annotations

import psutil
import pytest

from glassbox.modeling.incremental_config import LightGBMSequenceConfig
from glassbox.modeling.lightgbm_sequence import lightgbm_sequence_memory_estimate
from glassbox.modeling.training_mode import HOST_HEADROOM_BYTES

TEST_PROCESS_RESERVE_BYTES = 512 * 1024**2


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
    available = int(psutil.virtual_memory().available)
    if available < required:
        pytest.skip(
            "LightGBM native lifecycle prerequisite not met: requires "
            f"{required:,} bytes available including the test-process reserve; "
            f"host snapshot has {available:,} bytes. The production admission "
            "guard remains enabled."
        )
