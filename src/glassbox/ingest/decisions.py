"""Typed records returned by ingestion."""

from pydantic import BaseModel, ConfigDict, Field


class IngestDecision(BaseModel):
    """An explicit automatic ingestion choice with its evidence."""

    model_config = ConfigDict(frozen=True)

    subject: str
    decision: str
    reasons: list[str]
    evidence: dict[str, object]
    confidence: float = Field(default=1.0, ge=0, le=1)
    alternatives: list[str] = Field(default_factory=list)
    overridable: bool = False


class IngestReport(BaseModel):
    """Summary of source validation, identity, storage, and elapsed time."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    rows: int
    columns: int
    source_size_bytes: int
    size_bytes: int
    source_sha256: str
    schema_hash: str
    dataset_hash: str
    format: str
    source_filename: str
    null_tokens: list[str] = Field(default_factory=list)
    footer_rows: int = 0
    footer_examples: list[dict[str, object]] = Field(default_factory=list)
    malformed_rows: int = 0
    malformed_examples: list[dict[str, object]] = Field(default_factory=list)
    decisions: list[IngestDecision]
    seconds: float
