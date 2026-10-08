"""Immutable, validated decision records."""

from datetime import UTC, datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator

Actor = Literal["system", "user"]


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return {key: _json_value(item) for key, item in value.items()}
    raise ValueError("evidence must contain only JSON-serializable values")


class LedgerEntry(BaseModel):
    """One immutable decision and its evidence."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    seq: int = Field(ge=1)
    stage: str
    subject: str
    decision: str
    reasons: list[str]
    evidence: dict[str, Any]
    confidence: float = Field(ge=0, le=1)
    alternatives: list[str] = Field(default_factory=list)
    overridable: bool = True
    overrides: int | None = Field(default=None, ge=1)
    actor: Actor = "system"
    reason_for_override: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("reasons")
    @classmethod
    def validate_reasons(cls, value: list[str]) -> list[str]:
        if not value or any(not reason.strip() for reason in value):
            raise ValueError("reasons must be a non-empty list of non-empty strings")
        return value

    @field_validator("evidence")
    @classmethod
    def validate_evidence(cls, value: dict[str, Any]) -> dict[str, Any]:
        return cast(dict[str, Any], _json_value(value))

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware UTC")
        return value.astimezone(UTC)

    @property
    def display_id(self) -> str:
        """Return a human-readable sequence id."""
        return f"D-{self.seq:04d}"
