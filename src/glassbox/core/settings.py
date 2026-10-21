"""Environment-backed application settings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """User and process configuration read from GLASSBOX_* variables."""

    model_config = SettingsConfigDict(env_prefix="GLASSBOX_", extra="ignore")

    home: Path = Field(default_factory=lambda: Path.home() / ".glassbox")
    max_input_gb: float = Field(default=20.0, gt=0, allow_inf_nan=False)
    min_free_disk_factor: float = Field(default=2.5, gt=0, allow_inf_nan=False)
    duckdb_memory_fraction: float = Field(default=0.7, ge=0.3, le=0.9)
    memory_gb: float = Field(default=2.0, ge=2.0, allow_inf_nan=False)
    threads: int = Field(default=4, ge=1)
    time_minutes: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    job_backend: Literal["sqlite", "postgresql"] = "sqlite"
    database_url: SecretStr | None = None
    worker_poll_seconds: float = Field(default=1.0, ge=0.1, le=60.0)
    worker_lease_seconds: int = Field(default=90, ge=5, le=3600)
    worker_heartbeat_seconds: float = Field(default=20.0, ge=1.0, le=1200.0)
    failure_analysis_blocked_features: list[str] = Field(
        default_factory=list, max_length=200
    )

    @field_validator("failure_analysis_blocked_features")
    @classmethod
    def validate_failure_analysis_blocklist(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value or len(value) > 256 for value in normalized):
            raise ValueError(
                "failure-analysis blocked feature names must be 1-256 chars"
            )
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise ValueError("failure-analysis blocked feature names must be unique")
        return normalized

    @model_validator(mode="after")
    def validate_worker_timing(self) -> Settings:
        if self.worker_heartbeat_seconds * 2 >= self.worker_lease_seconds:
            raise ValueError(
                "worker heartbeat interval must be less than half the lease"
            )
        return self
