"""Adapters that integrate selected analyzer plugins with the existing EDA scheduler."""

from __future__ import annotations

from typing import Any

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import AnalysisResult
from glassbox.eda.planner import AnalyzerPlan
from glassbox.plugins.registry import (
    load_plugin,
    validate_plugin_dependencies,
)


class AnalyzerPluginAdapter:
    """Namespace plugin results and validate estimates at the EDA seam."""

    def __init__(
        self,
        plugin: Any,
        plugin_id: str,
        version: str,
        binding: dict[str, Any],
        *,
        requires_target: bool,
    ) -> None:
        self.plugin = plugin
        self.name = f"plugin.{plugin_id}"
        self.version = version
        self.plugin_binding = binding
        self.requires = tuple(
            getattr(plugin, "requires", ("profile", "classification"))
        )
        self.roles = tuple(getattr(plugin, "roles", ()))
        self.requires_target = requires_target
        self.required_columns = tuple(getattr(plugin, "required_columns", ()))

    def estimate(self, context: AnalysisContext) -> Estimate:
        plugin_context = context
        if not self.requires_target:
            from dataclasses import replace

            plugin_context = replace(context, target=None)
        estimate = self.plugin.estimate(plugin_context)
        if not isinstance(estimate, Estimate):
            raise ValueError("analyzer plugin must return Glassbox Estimate")
        if (
            estimate.mode not in {"EXACT", "STREAMING", "SAMPLED", "SKIP"}
            or estimate.est_peak_bytes <= 0
            or estimate.est_seconds < 0
            or estimate.queries < 0
        ):
            raise ValueError("analyzer plugin returned an invalid resource estimate")
        return estimate

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        plugin_plan = plan.__class__(
            analyzer=self.plugin.name,
            mode=plan.mode,
            estimate=plan.estimate,
            columns=plan.columns,
            skipped=plan.skipped,
            reason=plan.reason,
            implementation=self.plugin,
        )
        plugin_context = context
        if not self.requires_target:
            from dataclasses import replace

            plugin_context = replace(context, target=None)
        result = self.plugin.run(plugin_context, plugin_plan)
        if not isinstance(result, AnalysisResult):
            raise ValueError("analyzer plugin must return Glassbox AnalysisResult")
        return result.model_copy(
            update={"analyzer": self.name, "version": self.version}
        )


def load_analyzer_adapter(plugin_id: str) -> AnalyzerPluginAdapter:
    """Load and validate one explicitly selected analyzer plugin."""
    from glassbox.plugins.registry import plugin_identity

    plugin, entry, metadata = load_plugin(plugin_id, kind="analyzer")
    if not callable(getattr(plugin, "estimate", None)) or not callable(
        getattr(plugin, "run", None)
    ):
        raise ValueError("analyzer plugin must implement estimate and run")
    missing = validate_plugin_dependencies(metadata)
    if missing:
        raise ValueError(f"analyzer dependencies are unavailable: {missing}")
    capabilities = metadata.capabilities.model_dump(mode="json")
    if (
        not isinstance(capabilities.get("input_types"), list)
        or not isinstance(capabilities.get("output_schema"), dict)
        or not isinstance(capabilities.get("requires_target"), bool)
        or capabilities.get("resource_estimation") is not True
        or not isinstance(capabilities.get("deterministic"), bool)
        or not isinstance(capabilities.get("report_integration"), str)
    ):
        raise ValueError("analyzer plugin capability declarations are incomplete")
    return AnalyzerPluginAdapter(
        plugin,
        plugin_id,
        f"api{metadata.api_version}:{entry.distribution}=="
        f"{entry.distribution_version}:{metadata.implementation_version}",
        plugin_identity(entry, metadata),
        requires_target=capabilities.get("requires_target") is True,
    )
