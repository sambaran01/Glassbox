"""Deterministic summary analyzer using already bounded Glassbox profiles."""

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import AnalysisResult, AnalysisStatus
from glassbox.eda.planner import AnalyzerPlan
from glassbox.plugins.api import PluginMetadata


class NumericSummaryAnalyzer:
    metadata = PluginMetadata(
        plugin_id="example_numeric_summary",
        kind="analyzer",
        display_name="Example numeric summary",
        api_version=1,
        implementation_version="0.1.0",
        capabilities={
            "input_types": ["DatasetProfile"],
            "required_columns": [],
            "output_schema": {
                "type": "object",
                "properties": {
                    "mean": {"type": ["number", "null"]},
                    "std": {"type": ["number", "null"]},
                    "missing_pct": {"type": ["number", "null"]},
                },
            },
            "requires_target": False,
            "resource_estimation": True,
            "deterministic": True,
            "report_integration": "AnalysisResult.columns",
        },
        configuration_schema={"type": "object", "additionalProperties": False},
    )
    name = "example_numeric_summary"
    version = "0.1.0"
    requires = ("profile", "classification")

    def estimate(self, context: AnalysisContext) -> Estimate:
        return Estimate(
            "STREAMING",
            0.001,
            1024 * 1024,
            0,
            "reads precomputed bounded profile summaries",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        profiles = {item.name: item for item in context.profile.column_profiles}
        columns = {
            name: {
                "mean": profiles[name].mean,
                "std": profiles[name].std,
                "missing_pct": profiles[name].null_pct,
            }
            for name in plan.columns
            if name in profiles
        }
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=columns,
            columns_analyzed=len(columns),
            columns_skipped=plan.skipped,
        )


plugin = NumericSummaryAnalyzer()
