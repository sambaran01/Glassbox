"""Offline HTML reporting from recorded Glassbox evidence."""

from glassbox.reporting.evidence import (
    ReportEvidence,
    evidence_from_payload,
    load_evidence,
)
from glassbox.reporting.failure_analysis import (
    FailureAnalysisConfig,
    FailureAnalysisError,
    FailureAnalysisReport,
    UnsupportedFailureAnalysisError,
    analyze_model_failures,
)
from glassbox.reporting.render import render_report

__all__ = [
    "FailureAnalysisConfig",
    "FailureAnalysisError",
    "FailureAnalysisReport",
    "ReportEvidence",
    "UnsupportedFailureAnalysisError",
    "analyze_model_failures",
    "evidence_from_payload",
    "load_evidence",
    "render_report",
]
