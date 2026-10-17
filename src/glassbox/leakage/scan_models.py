"""Versioned, bounded scan result and caller-owned split assignment."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SkipValidation, model_validator

from glassbox.leakage.models import LeakageFinding, ScanLimits


class CheckStatus(StrEnum):
    PASSED = "passed"
    FINDINGS = "findings"
    SKIPPED = "skipped"
    UNSUPPORTED = "unsupported"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


class DetectorCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    detector: str
    detector_version: str
    status: CheckStatus
    rows_examined: int = Field(ge=0)
    columns_examined: int = Field(ge=0)
    candidates_examined: int = Field(default=0, ge=0)
    reason: str | None = None
    measurements: dict[str, int | float] = Field(default_factory=dict)


class PartitionAssignment(BaseModel):
    """Original row ordinals and persisted identity supplied by the caller."""

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    split_identity: str = Field(min_length=1)
    # Verified large split artifacts use an mmap-backed Sequence. Skip Pydantic's
    # tuple coercion so scanner callers do not materialize millions of labels.
    labels: SkipValidation[Sequence[str]]
    strategy: str | None = None
    timestamp_column: str | None = None
    entity_column: str | None = None

    @model_validator(mode="after")
    def valid_labels(self) -> PartitionAssignment:
        if isinstance(self.labels, (str, bytes)) or not isinstance(
            self.labels, Sequence
        ):
            raise ValueError("partition labels must be a sequence of split roles")
        if any(
            value not in {"train", "validation", "test", "omitted"}
            for value in self.labels
        ):
            raise ValueError("partition labels must be existing split roles")
        if self.strategy not in {None, "random", "stratified", "group", "temporal"}:
            raise ValueError("unsupported split strategy")
        if self.strategy == "temporal" and not self.timestamp_column:
            raise ValueError("temporal split requires timestamp column")
        return self


class PipelineEvidence(BaseModel):
    """Caller-supplied verified execution facts, not an inferred plan."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    backend: Literal["legacy-v1", "plan-aware-v2"]
    execution_identity: str = Field(min_length=1)
    predictor_columns: tuple[str, ...]
    fitted_partition: str
    feature_selection_partition: str | None = None
    oversampling_before_split: bool = False


class LeakageScanResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: str
    task: str
    split_identity: str | None
    limits: ScanLimits
    findings: tuple[LeakageFinding, ...]
    coverage: tuple[DetectorCoverage, ...]
    measurements: dict[str, Any]

    @property
    def clean(self) -> bool:
        return not self.findings and all(
            item.status == CheckStatus.PASSED for item in self.coverage
        )
