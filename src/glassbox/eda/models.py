"""Serializable records shared by the analyzer framework."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field, model_serializer


class AnalysisStatus(StrEnum):
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class AnalysisMode(StrEnum):
    EXACT = "EXACT"
    STREAMING = "STREAMING"
    SAMPLED = "SAMPLED"
    SKIP = "SKIP"


class Severity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True)

    severity: Severity
    code: str
    message: str
    columns: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    recommendation: str


class AnalysisResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    analyzer: str
    version: str
    status: AnalysisStatus
    mode: AnalysisMode
    columns: dict[str, dict[str, Any]] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    failure_reason: str | None = None
    traceback: str | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    columns_analyzed: int = 0
    columns_skipped: dict[str, str] = Field(default_factory=dict)


class AnalysisBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: int = 1
    dataset_hash: str
    config_hash: str
    results: list[AnalysisResult]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def omit_empty_metadata(self, handler: Any) -> dict[str, Any]:
        """Keep legacy bundle JSON unchanged unless metadata was recorded."""
        value = cast(dict[str, Any], handler(self))
        if not value.get("metadata"):
            value.pop("metadata", None)
        return value
