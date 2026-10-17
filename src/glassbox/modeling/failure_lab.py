"""Contracts for bounded, partition-scoped failure analysis artifacts."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DiagnosticPartition(StrEnum):
    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"


class DiagnosticCoverage(StrEnum):
    EXACT_PARTITION = "exact_partition"
    DETERMINISTIC_SAMPLE = "deterministic_sample"


class FailureLabLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_index_rows: int = Field(default=20_000, ge=1, le=200_000)
    max_query_rows: int = Field(default=100, ge=1, le=100)
    max_slice_candidates: int = Field(default=200, ge=0, le=10_000)
    max_slice_depth: int = Field(default=2, ge=1, le=3)
    min_slice_rows: int = Field(default=30, ge=2)
    memory_bytes: int = Field(default=512 * 1024**2, ge=16 * 1024**2)
    time_seconds: int = Field(default=300, ge=1, le=86_400)
    temporary_disk_bytes: int = Field(default=2 * 1024**3, ge=0)


class DiagnosticProvenance(BaseModel):
    """Identity required for every future failure-lab component."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    experiment_id: str = Field(min_length=1)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_identity: str = Field(min_length=1)
    split_identity: str = Field(min_length=1)
    partition: DiagnosticPartition
    coverage: DiagnosticCoverage
    source_partition_rows: int = Field(ge=0)
    rows_analyzed: int = Field(ge=0)
    sampling_method: str = Field(min_length=1)
    metric_definition: str = Field(min_length=1)
    artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def consistent_coverage(self) -> DiagnosticProvenance:
        if self.rows_analyzed > self.source_partition_rows:
            raise ValueError("analyzed rows exceed partition rows")
        if (
            self.coverage == DiagnosticCoverage.EXACT_PARTITION
            and self.rows_analyzed != self.source_partition_rows
        ):
            raise ValueError("exact coverage must include every partition row")
        return self
