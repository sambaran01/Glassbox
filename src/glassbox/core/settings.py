"""Environment-backed application settings."""

from pathlib import Path

from pydantic import Field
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
