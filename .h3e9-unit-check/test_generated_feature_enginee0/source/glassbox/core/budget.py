"""Explicit limits for resource-intensive Glassbox operations."""

from pydantic import BaseModel, ConfigDict, Field


class ResourceBudget(BaseModel):
    """Resource caps passed explicitly to an operation."""

    model_config = ConfigDict(frozen=True)

    memory_gb: float = Field(ge=2.0, allow_inf_nan=False)
    threads: int = Field(ge=1)
    time_minutes: float = Field(gt=0, allow_inf_nan=False)

    def watchdog_memory_gb(self) -> float:
        """Return the RSS threshold at which the watchdog should stop a job."""
        return self.memory_gb * 0.85
