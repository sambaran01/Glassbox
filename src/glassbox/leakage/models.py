"""Strict, deterministic contracts for future leakage scan artifacts."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)


def canonical_bytes(value: Any) -> bytes:
    """Serialize evidence without NaN, locale, or insertion-order dependence."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


class EvidenceStatus(StrEnum):
    CONFIRMED = "confirmed"
    STRONGLY_SUSPECTED = "strongly_suspected"
    REQUIRES_DOMAIN_REVIEW = "requires_domain_review"
    INCONCLUSIVE = "inconclusive"


class LeakageSeverity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    INFORMATIONAL = "informational"


class VerificationScope(StrEnum):
    FULL_DATASET = "full_dataset"
    TRAIN_PARTITION = "train_partition"
    BOUNDED_SAMPLE = "bounded_sample"
    METADATA_ONLY = "metadata_only"
    EXECUTION_RECORD = "execution_record"


class ScanLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_columns: int = Field(default=30, ge=1, le=500)
    max_pairs: int = Field(default=200, ge=0, le=10_000)
    sample_rows: int = Field(default=20_000, ge=1, le=200_000)
    max_verification_passes: int = Field(default=2, ge=0, le=10)
    max_duplicate_rows: int = Field(default=100_000, ge=0, le=2_000_000)
    memory_bytes: int = Field(default=512 * 1024**2, ge=16 * 1024**2)
    time_seconds: int = Field(default=300, ge=1, le=86_400)
    temporary_disk_bytes: int = Field(default=2 * 1024**3, ge=0)
    max_findings: int = Field(default=100, ge=1, le=1000)


class LeakageFinding(BaseModel):
    """One evidence-backed finding; no numeric confidence is implied."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    finding_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: str = Field(min_length=1)
    task: str = Field(min_length=1)
    detector: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    detector_version: str = Field(min_length=1)
    status: EvidenceStatus
    severity: LeakageSeverity
    columns: tuple[str, ...] = Field(min_length=1)
    evidence: dict[str, Any]
    sampling_strategy: str = Field(min_length=1)
    sample_size: int = Field(ge=0)
    verification_scope: VerificationScope
    rows_checked: int = Field(ge=0)
    resource_usage: dict[str, int] = Field(default_factory=dict)
    limitations: tuple[str, ...] = ()
    explanation: str = Field(min_length=1)
    suggested_actions: tuple[str, ...] = Field(min_length=1)
    requires_approval: bool = True

    @field_validator("columns")
    @classmethod
    def unique_columns(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item for item in value) or len(set(value)) != len(value):
            raise ValueError("finding columns must be nonempty and unique")
        return value

    @field_validator("resource_usage")
    @classmethod
    def nonnegative_usage(cls, value: dict[str, int]) -> dict[str, int]:
        if any(item < 0 for item in value.values()):
            raise ValueError("resource usage must be nonnegative")
        return value

    @model_validator(mode="after")
    def valid_evidence(self, info: ValidationInfo) -> LeakageFinding:
        canonical_bytes(self.evidence)
        if (
            self.status == EvidenceStatus.CONFIRMED
            and self.rows_checked == 0
            and self.verification_scope != VerificationScope.EXECUTION_RECORD
        ):
            raise ValueError("confirmed findings require checked rows")
        if self.status == EvidenceStatus.CONFIRMED and self.verification_scope in {
            VerificationScope.BOUNDED_SAMPLE,
            VerificationScope.METADATA_ONLY,
        }:
            raise ValueError("sampled or metadata evidence cannot confirm leakage")
        if isinstance(info.context, dict) and info.context.get("skip_identity"):
            return self
        identity = self.model_dump(mode="json", exclude={"finding_id"})
        expected = hashlib.sha256(canonical_bytes(identity)).hexdigest()
        if self.finding_id != expected:
            raise ValueError("finding identity does not match canonical content")
        return self

    @classmethod
    def create(cls, **values: Any) -> LeakageFinding:
        """Build an immutable finding with a content-derived identity."""
        payload = cls.model_validate(
            {**values, "finding_id": "0" * 64}, context={"skip_identity": True}
        )
        identity = payload.model_dump(mode="json", exclude={"finding_id"})
        return cls.model_validate(
            {
                **identity,
                "finding_id": hashlib.sha256(canonical_bytes(identity)).hexdigest(),
            }
        )
