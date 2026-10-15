"""Explicit trainer registry with no process-global instances."""

from __future__ import annotations

from typing import Any, cast

from glassbox.core.errors import InvalidConfigError
from glassbox.modeling.trainers.base import Trainer
from glassbox.modeling.trainers.dummy import DummyTrainer
from glassbox.modeling.trainers.hist_gradient_boosting import (
    HistGradientBoostingTrainer,
)
from glassbox.modeling.trainers.lightgbm import LightGBMTrainer
from glassbox.modeling.trainers.logistic import LogisticTrainer
from glassbox.modeling.trainers.random_forest import RandomForestTrainer
from glassbox.modeling.trainers.sgd import SGDClassifierTrainer, SGDRegressorTrainer
from glassbox.modeling.trainers.xgboost_external_memory import (
    XGBoostExternalMemoryTrainer,
)


class TrainerRegistry:
    def __init__(self) -> None:
        self._trainers: dict[str, Trainer] = {}

    def register(self, trainer: Trainer) -> None:
        if trainer.name in self._trainers:
            raise InvalidConfigError(f"Trainer {trainer.name!r} is already registered")
        self._trainers[trainer.name] = trainer

    def get(self, name: str) -> Trainer:
        try:
            return self._trainers[name]
        except KeyError as exc:
            raise InvalidConfigError(f"Unknown trainer {name!r}") from exc

    def list_trainers(self) -> list[Trainer]:
        return [self._trainers[key] for key in sorted(self._trainers)]

    def register_plugin(self, plugin_id: str) -> Trainer:
        """Load one explicitly selected third-party trainer entry point."""
        from glassbox.plugins.registry import (
            load_plugin,
            plugin_identity,
            validate_plugin_dependencies,
        )

        plugin, entry, metadata = load_plugin(plugin_id, kind="trainer")
        required = (
            "name",
            "tasks",
            "family",
            "supports_in_memory",
            "supports_out_of_core",
            "eligible",
            "default_params",
            "estimate_memory_bytes",
            "build_estimator",
            "validate_config",
        )
        missing = [name for name in required if not hasattr(plugin, name)]
        if missing:
            raise InvalidConfigError(
                f"Trainer plugin {plugin_id!r} is missing contract members: {missing}"
            )
        if plugin.name != plugin_id:
            raise InvalidConfigError(
                "plugin trainer name must match its entry-point ID"
            )
        if plugin.family not in {"linear", "gbdt", "baseline", "incremental"}:
            raise InvalidConfigError("plugin trainer declares an unsupported family")
        capabilities = metadata.capabilities.model_dump(mode="json")
        modes = capabilities.get("training_modes")
        expected_modes = [
            mode
            for mode, supported in (
                ("IN_MEMORY", plugin.supports_in_memory),
                ("OUT_OF_CORE", plugin.supports_out_of_core),
            )
            if supported
        ]
        required_capabilities = {
            "tasks": list(plugin.tasks),
            "training_modes": expected_modes,
        }
        for key, expected in required_capabilities.items():
            if capabilities.get(key) != expected or not isinstance(modes, list):
                raise InvalidConfigError(
                    f"Trainer plugin capability {key!r} does not match its contract"
                )
        for key in (
            "feature_types",
            "preprocessing",
            "prediction",
            "serialization",
            "resource_estimation",
            "generated_execution",
            "replay",
            "search",
        ):
            if key not in capabilities:
                raise InvalidConfigError(
                    f"Trainer plugin metadata is missing capability {key!r}"
                )
        if (
            capabilities["resource_estimation"] is not True
            or capabilities["generated_execution"] is not True
        ):
            raise InvalidConfigError(
                "trainer plugins must declare resource estimation and "
                "generated execution"
            )
        if plugin.supports_out_of_core or capabilities["search"] is not False:
            raise InvalidConfigError(
                "this plugin API currently supports in-memory, "
                "non-search trainer execution only"
            )
        if capabilities["prediction"] != "sklearn fit/predict":
            raise InvalidConfigError(
                "trainer plugin prediction must use the supported sklearn interface"
            )
        if (
            capabilities["serialization"] != "joblib"
            or capabilities["replay"] is not True
        ):
            raise InvalidConfigError(
                "trainer plugin must support joblib packaging and generated replay"
            )
        missing_dependencies = validate_plugin_dependencies(metadata)
        if missing_dependencies:
            raise InvalidConfigError(
                f"Trainer plugin dependencies are unavailable: {missing_dependencies}"
            )
        trainer = _PluginTrainerAdapter(
            plugin,
            plugin_identity(entry, metadata),
        )
        self.register(cast(Trainer, trainer))
        return cast(Trainer, trainer)


class _PluginTrainerAdapter:
    """Bridge a public plugin trainer to the existing generated trainer seam."""

    def __init__(self, plugin: Any, identity: dict[str, object]) -> None:
        self.plugin = plugin
        self.plugin_binding = identity
        self.name = str(plugin.name)
        self.tasks = tuple(plugin.tasks)
        self.family = plugin.family
        self.supports_in_memory = bool(plugin.supports_in_memory)
        self.supports_out_of_core = bool(plugin.supports_out_of_core)
        self.notes = str(getattr(plugin, "notes", "third-party trainer plugin"))

    def eligible(self, profile: Any, problem: Any, budget: Any) -> Any:
        return self.plugin.eligible(profile, problem, budget)

    def default_params(self, profile: Any, budget: Any) -> dict[str, Any]:
        from glassbox.plugins.registry import validate_structured_config

        raw = self.plugin.default_params(profile, budget)
        if {"__glassbox_plugin__", "__glassbox_plugin_config__"} & set(raw):
            raise InvalidConfigError("plugin config uses a reserved Glassbox key")
        return validate_structured_config(self.plugin, raw)

    def estimate_memory_bytes(self, spec: Any, rows: int) -> int:
        value = self.plugin.estimate_memory_bytes(spec, rows)
        if not isinstance(value, int) or value <= 0:
            raise InvalidConfigError(
                "plugin memory estimate must be a positive integer"
            )
        return value

    def build_estimator(self, model_spec: Any) -> Any:
        from glassbox.plugins.registry import validate_structured_config

        config = model_spec.params.get("__glassbox_plugin_config__", {})
        return self.plugin.build_estimator(
            validate_structured_config(self.plugin, config)
        )

    def render_code(self, model_spec: Any) -> Any:
        from glassbox.modeling.trainers.base import CodeFragment

        return CodeFragment(imports=[], constructor="", fit_call="")


def default_registry(*, plugin_id: str | None = None) -> TrainerRegistry:
    registry = TrainerRegistry()
    for trainer in (
        DummyTrainer(),
        LogisticTrainer(),
        LightGBMTrainer(),
        RandomForestTrainer(),
        HistGradientBoostingTrainer(),
        SGDClassifierTrainer(),
        SGDRegressorTrainer(),
        XGBoostExternalMemoryTrainer(),
    ):
        registry.register(cast(Trainer, trainer))
    if plugin_id is not None:
        if plugin_id in registry._trainers:
            raise InvalidConfigError(
                f"Plugin ID {plugin_id!r} conflicts with a built-in trainer"
            )
        registry.register_plugin(plugin_id)
    return registry
