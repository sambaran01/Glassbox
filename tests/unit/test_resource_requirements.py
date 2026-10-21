from __future__ import annotations

from types import SimpleNamespace

import pytest

import tests.resource_requirements as resource_requirements


def test_resource_preflight_skips_before_execution_with_measured_requirement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GLASSBOX_REQUIRE_RESOURCE_TESTS", raising=False)
    monkeypatch.setattr(
        resource_requirements.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=700),
    )

    with pytest.raises(pytest.skip.Exception, match="requires 1,000 bytes"):
        resource_requirements.require_available_memory(
            required_bytes=1_000,
            purpose="test operation",
        )


def test_resource_preflight_fails_in_strict_ci_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GLASSBOX_REQUIRE_RESOURCE_TESTS", "1")
    monkeypatch.setattr(
        resource_requirements.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=700),
    )

    with pytest.raises(pytest.fail.Exception, match="measured 700 bytes"):
        resource_requirements.require_available_memory(
            required_bytes=1_000,
            purpose="test operation",
        )


def test_model_resource_requirement_includes_production_and_test_headroom(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GLASSBOX_REQUIRE_RESOURCE_TESTS", "1")
    monkeypatch.setattr(
        resource_requirements.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=1),
    )

    required = 10_000 + resource_requirements.PLANNING_HEADROOM_BYTES
    required += resource_requirements.TEST_PROCESS_RESERVE_BYTES
    with pytest.raises(pytest.fail.Exception, match=f"requires {required:,} bytes"):
        resource_requirements.require_model_execution_test_memory(
            estimated_peak_bytes=10_000,
            purpose="model test",
        )
