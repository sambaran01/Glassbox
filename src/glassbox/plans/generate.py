"""Build frozen candidate configurations using the existing trainer planner."""

from __future__ import annotations

from typing import Any, cast

from glassbox import __version__
from glassbox.core.budget import ResourceBudget
from glassbox.ledger.ledger import Ledger
from glassbox.modeling.experiment import ExperimentConfig
from glassbox.modeling.incremental_config import (
    IncrementalTrainingConfig,
    LightGBMSequenceConfig,
    XGBoostExternalMemoryConfig,
)
from glassbox.modeling.preprocessing.planner import plan_preprocessing
from glassbox.modeling.preprocessing.spec import (
    ExcludedColumn,
    ModelFamily,
    PreprocessingConfig,
    TrainingMode,
)
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.trainers import default_registry
from glassbox.modeling.training_mode import TrainingModeDecision
from glassbox.profiling.models import ColumnClassification, DatasetProfile


def build_candidate_configurations(
    *,
    dataset_hash: str,
    schema_hash: str,
    profile: DatasetProfile,
    classifications: list[ColumnClassification],
    problem: ProblemSpec,
    split: SplitSpec,
    train_rows: int,
    family: ModelFamily,
    budget: ResourceBudget,
    seed: int,
    search: SearchSpec,
    excludes: list[str],
    includes: list[str],
    ledger: Ledger,
    model_name: str | None = None,
    out_of_core_lightgbm: bool = False,
    out_of_core_xgboost: bool = False,
    training_mode_decision: TrainingModeDecision | None = None,
    preprocessing_config: PreprocessingConfig | None = None,
    plugin_config: dict[str, Any] | None = None,
    preset_provenance: dict[str, Any] | None = None,
) -> dict[str, ExperimentConfig]:
    """Reuse the production preprocessing, trainer, and memory planners."""
    from glassbox.experiments.run_experiment import (
        _model_spec,
        _planned_feature_count,
        _select_shared_rows,
    )

    built_in_models = {
        "logistic",
        "lightgbm",
        "random_forest",
        "hist_gradient_boosting",
        "sgd_classifier",
        "sgd_regressor",
        "xgboost",
    }
    registry = default_registry(
        plugin_id=(
            model_name
            if model_name is not None and model_name not in built_in_models
            else None
        )
    )
    selected_trainer = registry.get(model_name) if model_name is not None else None
    if (
        selected_trainer is not None
        and getattr(selected_trainer, "plugin_binding", None) is not None
        and search.strategy == "successive_halving"
    ):
        raise ValueError("trainer plugins do not currently support search")
    if model_name == "sgd_classifier" and problem.task != "binary_classification":
        raise ValueError("sgd_classifier requires a binary classification target")
    if model_name == "sgd_regressor" and problem.task != "regression":
        raise ValueError("sgd_regressor requires a numeric regression target")
    if out_of_core_lightgbm and model_name != "lightgbm":
        raise ValueError("LightGBM --out-of-core requires --model lightgbm")
    if out_of_core_xgboost and model_name != "xgboost":
        raise ValueError("XGBoost --out-of-core requires --model xgboost")
    if model_name == "xgboost" and not out_of_core_xgboost:
        raise ValueError("XGBoost requires explicit --out-of-core mode")
    out_of_core = (
        model_name in {"sgd_classifier", "sgd_regressor"}
        or out_of_core_lightgbm
        or out_of_core_xgboost
    )
    candidate_names = (
        [model_name]
        if out_of_core and model_name is not None
        else ["dummy", model_name]
        if model_name is not None
        else ["dummy", "logistic" if family == "linear" else "lightgbm"]
    )
    family_plans: dict[ModelFamily, Any] = {}
    candidates: list[dict[str, Any]] = []
    for name in candidate_names:
        trainer = registry.get(name)
        eligibility = trainer.eligible(profile, problem, budget)
        if not eligibility.ok:
            raise ValueError(
                f"trainer {name!r} is ineligible: " + "; ".join(eligibility.reasons)
            )
        selected_family: ModelFamily = "gbdt" if trainer.family == "gbdt" else "linear"
        preprocessing = family_plans.get(selected_family)
        if preprocessing is None:
            overrides: dict[str, str | bool] = {
                column: "exclude" for column in excludes
            }
            overrides.update({column: "include" for column in includes})
            preprocessing = plan_preprocessing(
                profile,
                classifications,
                problem,
                selected_family,
                preprocessing_config
                or PreprocessingConfig(
                    numeric_impute_strategy="mean" if out_of_core else "median"
                ),
                overrides=overrides,
                ledger=ledger,
            )
            family_plans[selected_family] = preprocessing
        model = _model_spec(name, trainer, profile, problem, budget, seed)
        plugin_binding = getattr(trainer, "plugin_binding", None)
        if plugin_binding is not None:
            if not trainer.supports_in_memory:
                raise ValueError(
                    f"plugin trainer {name!r} does not support the generated "
                    "in-memory adapter"
                )
            resolved_plugin_config = {
                **model.params,
                **(plugin_config or {}),
                "task": problem.task,
                "threads": budget.threads,
                "seed": seed,
            }
            from glassbox.plugins.registry import validate_structured_config

            plugin_impl = getattr(trainer, "plugin", None)
            if plugin_impl is None:
                raise ValueError(f"trainer plugin {name!r} has no runtime object")
            resolved_plugin_config = validate_structured_config(
                plugin_impl, resolved_plugin_config
            )
            model = model.model_copy(
                update={
                    "params": {
                        **model.params,
                        **(plugin_config or {}),
                        "__glassbox_plugin__": plugin_binding,
                        "__glassbox_plugin_config__": resolved_plugin_config,
                    }
                }
            )
        if out_of_core_lightgbm or out_of_core_xgboost:
            params = {**model.params, "n_estimators": 100}
            if out_of_core_xgboost:
                params.update({"seed": seed, "nthread": budget.threads})
            model = model.model_copy(
                update={
                    "params": params,
                    "early_stopping": {"enabled": False},
                }
            )
        if name == "dummy":
            preprocessing = preprocessing.model_copy(
                update={
                    "included_columns": [],
                    "excluded_columns": [
                        *preprocessing.excluded_columns,
                        *[
                            ExcludedColumn(
                                name=column,
                                reason="Dummy baseline ignores predictor features",
                            )
                            for column in preprocessing.included_columns
                        ],
                    ],
                    "numeric_columns": [],
                    "boolean_columns": [],
                    "categorical_low_columns": [],
                    "categorical_high_columns": [],
                    "datetime_columns": [],
                    "gbdt_categorical_columns": [],
                    "missing_indicator_columns": [],
                    "feature_use_reason": (
                        "Dummy estimator ignores predictor feature values"
                    ),
                }
            )
        model = model.model_copy(
            update={
                "params": {
                    **model.params,
                    "input_features": _planned_feature_count(preprocessing, profile),
                    "dataset_rows": profile.rows,
                }
            }
        )
        candidates.append(
            {
                "trainer": trainer,
                "model": model,
                "preprocessing": preprocessing,
            }
        )
    if out_of_core:
        if out_of_core_lightgbm or out_of_core_xgboost:
            from glassbox.modeling.incremental import IncrementalPreprocessor

            for item in candidates:
                item["preprocessing"] = item["preprocessing"].model_copy(
                    update={"nan_policy": "impute_and_indicate"}
                )
                IncrementalPreprocessor.validate_supported(item["preprocessing"])
        rows_used, training_mode = train_rows, "OUT_OF_CORE"
        ledger.record(
            stage="training_mode",
            subject="shared_train_rows",
            decision=f"rows={rows_used}; mode=OUT_OF_CORE",
            reasons=[
                "The user explicitly selected an out-of-core trainer; the approved "
                "training partition will be read through verified bounded shards"
            ],
            evidence={"batch_training": True, "search_strategy": search.strategy},
        )
    else:
        rows_used, training_mode = _select_shared_rows(
            candidates, train_rows, budget, profile, ledger
        )
    code_version = _code_version()
    configs: dict[str, ExperimentConfig] = {}
    for item in candidates:
        name = item["model"].name
        configs[name] = ExperimentConfig(
            dataset_hash=dataset_hash,
            schema_hash=schema_hash,
            problem=problem,
            split=split,
            preprocessing=item["preprocessing"].model_copy(
                update={"training_mode": training_mode}
            ),
            training_mode=cast(TrainingMode, training_mode),
            training_mode_decision=training_mode_decision,
            sample_rows=rows_used,
            sample_seed=seed,
            model=item["model"],
            search=search,
            budget=budget,
            incremental_training=(
                IncrementalTrainingConfig()
                if model_name in {"sgd_classifier", "sgd_regressor"}
                else None
            ),
            lightgbm_sequence=(
                LightGBMSequenceConfig() if out_of_core_lightgbm else None
            ),
            xgboost_external_memory=(
                XGBoostExternalMemoryConfig() if out_of_core_xgboost else None
            ),
            seed=seed,
            primary_metric=problem.primary_metric,
            glassbox_version=__version__,
            code_version=code_version,
            preset_provenance=preset_provenance,
        )
    return configs


def _code_version() -> str:
    import subprocess

    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"
