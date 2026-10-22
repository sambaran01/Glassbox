"""Explicit FastAPI service configuration."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.settings import Settings


class ServiceConfig(BaseModel):
    """Service settings are per application instance; no worker is started here."""

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    settings: Settings = Field(default_factory=Settings)
    cors_origins: tuple[str, ...] = ()
    cors_allow_credentials: bool = False
    upload_limit_bytes: int = Field(default=100 * 1024 * 1024, ge=1)
    max_request_bytes: int = Field(default=1024 * 1024, ge=1024)
    sse_poll_seconds: float = Field(default=1.0, ge=0.1, le=60)
    max_jobs_per_request: int = Field(default=100, ge=1, le=1000)
    public_demo_mode: bool = False
    public_demo_requests_per_minute: int = Field(default=120, ge=1, le=10_000)
    public_demo_max_dataset_rows: int = Field(default=10_000, ge=1)
    public_demo_max_dataset_columns: int = Field(default=100, ge=1, le=1000)
    public_demo_max_active_jobs: int = Field(default=1, ge=1, le=10)
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    @model_validator(mode="after")
    def validate_origins(self) -> ServiceConfig:
        if "*" in self.cors_origins and self.cors_allow_credentials:
            raise ValueError("wildcard CORS origins cannot be used with credentials")
        if any(
            not origin.startswith(("http://", "https://"))
            for origin in self.cors_origins
        ):
            raise ValueError("CORS origins must be explicit HTTP(S) origins")
        return self

    @property
    def home(self) -> Path:
        return self.settings.home.expanduser().resolve()
