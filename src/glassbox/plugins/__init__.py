"""Public plugin contracts and entry-point discovery for Glassbox."""

from glassbox.plugins.api import (
    PLUGIN_API_VERSION,
    AnalyzerPlugin,
    PluginMetadata,
    TrainerPlugin,
)

__all__ = [
    "PLUGIN_API_VERSION",
    "PluginMetadata",
    "TrainerPlugin",
    "AnalyzerPlugin",
]
