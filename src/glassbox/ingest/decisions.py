"""Typed records returned by ingestion."""

from pydantic import BaseModel, ConfigDict


class IngestDecision(BaseModel):
    """An explicit automatic ingestion choice with its evidence."""

    model_config = ConfigDict(frozen=True)

    subject: str
    decision: str
    reasons: list[str]
    evidence: dict[str, object]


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
    decisions: list[IngestDecision]
    seconds: float
