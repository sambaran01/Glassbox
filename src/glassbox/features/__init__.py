"""Explainable, advisory feature discovery."""

from glassbox.features.cleaning import (
    CleaningConfig,
    CleaningPipeline,
    ColumnCleaningPolicy,
)
from glassbox.features.contamination import (
    ContaminationAuditConfig,
    audit_partition_contamination,
    verify_contamination_audit,
    write_contamination_audit,
)
from glassbox.features.discovery import discover_features, verify_artifact_identity
from glassbox.features.models import (
    DiscoveryConfig,
    FeatureRecommendationArtifact,
    LeakageRisk,
    Recommendation,
    RecommendationStatus,
)
from glassbox.features.pipeline import FeaturePipeline
from glassbox.features.selection import select_features
from glassbox.features.selection_models import (
    FeatureSelectionArtifact,
    SelectionConfig,
    load_selection_artifact,
    selection_config_identity,
    verify_selection_artifact,
)
from glassbox.features.specs import TransformOperation, TransformSpec

__all__ = [
    "DiscoveryConfig",
    "CleaningConfig",
    "CleaningPipeline",
    "ColumnCleaningPolicy",
    "ContaminationAuditConfig",
    "FeatureRecommendationArtifact",
    "FeaturePipeline",
    "FeatureSelectionArtifact",
    "LeakageRisk",
    "Recommendation",
    "RecommendationStatus",
    "SelectionConfig",
    "TransformOperation",
    "TransformSpec",
    "discover_features",
    "audit_partition_contamination",
    "select_features",
    "load_selection_artifact",
    "selection_config_identity",
    "verify_artifact_identity",
    "verify_selection_artifact",
    "verify_contamination_audit",
    "write_contamination_audit",
]
