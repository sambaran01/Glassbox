import pytest
from pydantic import ValidationError

from glassbox.core.budget import ResourceBudget


def test_budget_watchdog_threshold() -> None:
    budget = ResourceBudget(memory_gb=4, threads=2, time_minutes=10)
    assert budget.watchdog_memory_gb() == pytest.approx(3.4)


@pytest.mark.parametrize(
    "values",
    [
        {"memory_gb": 0, "threads": 1, "time_minutes": 1},
        {"memory_gb": 0.499, "threads": 1, "time_minutes": 1},
        {"memory_gb": 1, "threads": 0, "time_minutes": 1},
        {"memory_gb": 1, "threads": 1, "time_minutes": 0},
        {"memory_gb": float("inf"), "threads": 1, "time_minutes": 1},
    ],
)
def test_budget_rejects_invalid_values(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ResourceBudget(**values)  # type: ignore[arg-type]


def test_budget_is_immutable() -> None:
    budget = ResourceBudget(memory_gb=1, threads=1, time_minutes=1)
    with pytest.raises(ValidationError):
        budget.threads = 2  # type: ignore[misc]


def test_budget_accepts_half_gigabyte_boundary() -> None:
    budget = ResourceBudget(memory_gb=0.5, threads=1, time_minutes=1)
    assert budget.memory_gb == 0.5
