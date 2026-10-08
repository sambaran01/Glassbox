"""Environment-backed application settings."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """User and process configuration read from GLASSBOX_* variables."""

    model_config = SettingsConfigDict(env_prefix="GLASSBOX_", extra="ignore")

    home: Path = Field(default_factory=lambda: Path.home() / ".glassbox")
