"""Versioned, advisory feature recommendation records."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RecommendationStatus(StrEnum):
    RECOMMENDED = "recommended"
    OPTIONAL = "optional"
    REQUIRES_REVIEW = "requires_review"
    REJECTED = "rejected"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class LeakageRisk(StrEnum):
    NONE_IDENTIFIED = "none_identified"
    SUSPECTED = "suspected"
    INHERITED = "inherited"


class Recommendation(BaseModel):
    """One explainable transformation proposal; never an executed transform."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    recommendation_id: str = Field(pattern=r"^FR-[0-9a-f]{16}$")
    source_columns: list[str] = Field(min_length=1, max_length=2)
    transformation: str
    output_features: list[str] = Field(min_length=1, max_length=1000)
    explanation: str
    evidence_references: list[str] = Field(default_factory=list, max_length=20)
    evidence_quality: str
    evidence_sample_size: int | None = Field(default=None, ge=0)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    expected_benefit_hypothesis: str
    dimensionality: int = Field(ge=0)
    estimated_memory_bytes: int = Field(ge=0)
    estimated_compute_seconds: float = Field(ge=0, allow_inf_nan=False)
    leakage_risk: LeakageRisk
    leakage_evidence: list[str] = Field(default_factory=list)
    compatibility: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    approval_required: bool
    status: RecommendationStatus
    ranking_factors: dict[str, float] = Field(default_factory=dict)
    rejection_reason: str | None = None


class DiscoveryConfig(BaseModel):
    """Bounded deterministic discovery limits."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    max_recommendations: int = Field(default=100, ge=1, le=1000)
    max_interactions: int = Field(default=10, ge=0, le=100)
    max_generated_width: int = Field(default=1000, ge=1, le=10000)
    max_additional_memory_mb: int = Field(default=256, ge=1, le=4096)
    one_hot_max_categories: int = Field(default=30, ge=2, le=500)
    hashing_output_features: int = Field(default=256, ge=1, le=1000)
    high_cardinality_threshold: int = Field(default=1000, ge=10, le=1000000)
    missingness_threshold: float = Field(default=0.05, ge=0, le=1)


class FeatureRecommendationArtifact(BaseModel):
    """Portable evidence artifact with stable content identity."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: int = Field(default=1, ge=1, le=1)
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_analysis_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    configuration_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    rows: int = Field(ge=0)
    source_partition: str = "dataset_wide_exploratory"
    recommendations: list[Recommendation]
    rejected_candidates: list[Recommendation]
    resource_estimates: dict[str, int | float]
    provenance: dict[str, Any]
    artifact_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
