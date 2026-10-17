"""Strict, versioned contracts for Glassbox training execution evidence.

The models validate claims and binding identities. They do not by themselves
authenticate a producer; verification must also bind these documents to the
controlled runner's durable job record and the package manifest.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ExecutionTrustLevel = Literal[
    "verified_execution", "verified_configuration", "historical_metadata", "unsupported"
]


class SplitArtifactReference(BaseModel):
    """Bounded metadata for a compact physical-row assignment artifact."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    format: Literal["glassbox-row-partitions-v1"]
    path: Literal["metadata/split-assignments.bin"]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=17)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_run_id: str = Field(min_length=1, max_length=128)
    training_job_id: str | None = Field(default=None, max_length=64)
    plan_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    canonical_ir_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    split_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    split_strategy: str = Field(min_length=1, max_length=32)
    split_implementation: str = Field(min_length=1, max_length=64)
    filtering_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    row_identity: Literal["registered_parquet_physical_ordinal"]
    row_count: int = Field(ge=0)
    partition_counts: dict[str, int]
    fit_row_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_partition_counts(self) -> SplitArtifactReference:
        expected = {
            "excluded",
            "train",
            "validation",
            "test",
            "omitted",
            "train_not_fitted",
        }
        if set(self.partition_counts) != expected:
            raise ValueError("partition counts must enumerate every assignment code")
        if any(value < 0 for value in self.partition_counts.values()):
            raise ValueError("partition counts cannot be negative")
        if sum(self.partition_counts.values()) != self.row_count:
            raise ValueError("partition counts must cover every physical row")
        if self.fit_row_count != self.partition_counts["train"]:
            raise ValueError("fit row count must match rows used from training")
        return self


class ExecutionEvent(BaseModel):
    """One observed operation emitted by the generated training runtime."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    sequence: int = Field(ge=0)
    event_type: Literal[
        "split_established",
        "preprocessing_fit_started",
        "preprocessing_fit_completed",
        "feature_transform_applied",
        "model_fit_started",
        "model_fit_completed",
        "evaluation_completed",
    ]
    operation_id: str = Field(min_length=1, max_length=160)
    operation_version: str = Field(min_length=1, max_length=64)
    training_run_id: str = Field(min_length=1, max_length=128)
    training_job_id: str | None = Field(default=None, max_length=64)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    canonical_ir_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    generated_script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    executed_script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_partition: str | None = Field(default=None, max_length=64)
    fit_partition: str | None = Field(default=None, max_length=64)
    output_partition: str | None = Field(default=None, max_length=64)
    rows: int | None = Field(default=None, ge=0)


class ExecutionProvenanceManifest(BaseModel):
    """Integrity-indexed execution claims associated with a training package.

    ``trust_level`` is assigned by the verifier from external durable references;
    a value stored in this manifest is deliberately not accepted as authority.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    training_run_id: str = Field(min_length=1, max_length=128)
    training_job_id: str | None = Field(default=None, max_length=64)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    canonical_ir_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    generated_script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    executed_script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    generator_backend: Literal["legacy-v1", "plan-aware-v2"]
    split: SplitArtifactReference
    events_path: Literal["metadata/pipeline-events.jsonl"]
    events_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    events_size_bytes: int = Field(ge=0)
    event_count: int = Field(ge=1)
    trust_level: Literal["runtime_claim"] = "runtime_claim"
