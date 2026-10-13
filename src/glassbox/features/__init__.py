"""Explainable, advisory feature discovery."""

from glassbox.features.discovery import discover_features, verify_artifact_identity
from glassbox.features.models import (
    DiscoveryConfig,
    FeatureRecommendationArtifact,
    LeakageRisk,
    Recommendation,
    RecommendationStatus,
)

__all__ = [
    "DiscoveryConfig",
    "FeatureRecommendationArtifact",
    "LeakageRisk",
    "Recommendation",
    "RecommendationStatus",
    "discover_features",
    "verify_artifact_identity",
]
