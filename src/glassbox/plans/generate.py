"""Build frozen candidate configurations using the existing trainer planner."""

from __future__ import annotations

from typing import Any, cast

from glassbox import __version__
from glassbox.core.budget import ResourceBudget
from glassbox.ledger.ledger import Ledger
from glassbox.modeling.experiment import ExperimentConfig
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
) -> dict[str, ExperimentConfig]:
    """Reuse the production preprocessing, trainer, and memory planners."""
    from glassbox.experiments.run_experiment import (
        _model_spec,
        _planned_feature_count,
        _select_shared_rows,
    )

    registry = default_registry()
    candidate_names = ["dummy", "logistic" if family == "linear" else "lightgbm"]
    family_plans: dict[ModelFamily, Any] = {}
    candidates: list[dict[str, Any]] = []
    for name in candidate_names:
        trainer = registry.get(name)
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
                PreprocessingConfig(),
                overrides=overrides,
                ledger=ledger,
            )
            family_plans[selected_family] = preprocessing
        model = _model_spec(name, trainer, profile, problem, budget, seed)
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
            sample_rows=rows_used,
            sample_seed=seed,
            model=item["model"],
            search=search,
            budget=budget,
            seed=seed,
            primary_metric=problem.primary_metric,
            glassbox_version=__version__,
            code_version=code_version,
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
