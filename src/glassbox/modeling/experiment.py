"""Frozen, render-ready experiment configuration objects."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.incremental_config import (
    IncrementalTrainingConfig,
    LightGBMSequenceConfig,
    XGBoostExternalMemoryConfig,
)
from glassbox.modeling.preprocessing.spec import PreprocessingSpec, TrainingMode
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.training_mode import (
    TrainingModeDecision,
    verify_training_mode_decision,
)


class ModelSpec(BaseModel):
    """Model constructor choices without learned estimator state."""

    model_config = ConfigDict(frozen=True)

    name: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int = 42
    threads: int = 1
    early_stopping: dict[str, Any] = Field(default_factory=dict)

    @field_validator("params", "early_stopping")
    @classmethod
    def json_safe(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            json.dumps(value, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("model configuration must be JSON serializable") from exc
        return value


class ExperimentConfig(BaseModel):
    """Complete immutable input needed to reproduce and render an experiment."""

    model_config = ConfigDict(frozen=True)

    dataset_hash: str
    schema_hash: str
    problem: ProblemSpec
    split: SplitSpec
    preprocessing: PreprocessingSpec
    training_mode: TrainingMode
    # Absent on legacy plans so their canonical identities and behavior remain
    # unchanged. New mode-planned documents bind the resolved mode and evidence.
    training_mode_decision: TrainingModeDecision | None = None
    sample_rows: int | None = None
    sample_seed: int | None = None
    model: ModelSpec
    search: SearchSpec = Field(default_factory=SearchSpec)
    budget: ResourceBudget
    seed: int = 42
    primary_metric: str
    # Kept as JSON at the modeling seam so the lower-level modeling package
    # does not depend on the higher-level feature-engineering subsystem.
    feature_engineering: dict[str, Any] | None = None
    # JSON-safe approved cleaning policy; kept at this seam to avoid a modeling
    # dependency on the feature-engineering layer.
    cleaning: dict[str, Any] | None = None
    # Present only when a declarative experiment preset contributed values.
    # Kept optional so legacy approval identities remain unchanged.
    preset_provenance: dict[str, Any] | None = None
    incremental_training: IncrementalTrainingConfig | None = None
    lightgbm_sequence: LightGBMSequenceConfig | None = None
    xgboost_external_memory: XGBoostExternalMemoryConfig | None = None
    glassbox_version: str = "0.0.1"
    code_version: str = "unknown"

    @model_validator(mode="after")
    def valid_incremental_mode(self) -> ExperimentConfig:
        if self.preset_provenance is not None:
            try:
                json.dumps(self.preset_provenance, sort_keys=True, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError("preset provenance must be JSON serializable") from exc
        if self.training_mode_decision is not None:
            if self.training_mode not in {"IN_MEMORY", "OUT_OF_CORE"}:
                raise ValueError(
                    "a resolved training mode decision cannot use legacy SAMPLED mode"
                )
            if self.training_mode_decision.resolved_mode != self.training_mode:
                raise ValueError(
                    "resolved training mode does not match its planner decision"
                )
            if not verify_training_mode_decision(self.training_mode_decision):
                raise ValueError("training mode decision identity is invalid")
        if self.training_mode == "OUT_OF_CORE":
            if self.preprocessing.training_mode != "OUT_OF_CORE":
                raise ValueError(
                    "preprocessing training mode must match OUT_OF_CORE experiment mode"
                )
            if (
                self.incremental_training is not None
                and self.lightgbm_sequence is not None
                or self.incremental_training is not None
                and self.xgboost_external_memory is not None
                or self.lightgbm_sequence is not None
                and self.xgboost_external_memory is not None
            ):
                raise ValueError(
                    "an out-of-core plan cannot enable two trainer settings"
                )
            if self.model.name == "sgd_classifier" and (
                self.problem.task != "binary_classification"
            ):
                raise ValueError("sgd_classifier requires binary classification")
            if self.model.name == "sgd_regressor" and self.problem.task != "regression":
                raise ValueError("sgd_regressor requires a regression problem")
            if self.model.name == "lightgbm":
                if (
                    self.incremental_training is not None
                    or self.lightgbm_sequence is None
                ):
                    raise ValueError(
                        "out-of-core LightGBM requires lightgbm_sequence settings only"
                    )
                if self.problem.task not in {"binary_classification", "regression"}:
                    raise ValueError(
                        "out-of-core LightGBM supports binary classification "
                        "and regression"
                    )
                if (
                    self.problem.task == "binary_classification"
                    and len(self.problem.classes) != 2
                ):
                    raise ValueError(
                        "out-of-core LightGBM requires exactly two approved classes"
                    )
                allowed = {
                    "task",
                    "input_features",
                    "dataset_rows",
                    "num_leaves",
                    "max_depth",
                    "learning_rate",
                    "n_estimators",
                    "min_child_samples",
                    "min_data_in_leaf",
                    "max_bin",
                    "feature_fraction",
                    "bagging_fraction",
                    "bagging_freq",
                    "reg_alpha",
                    "reg_lambda",
                    "lambda_l1",
                    "lambda_l2",
                    "verbosity",
                    "deterministic",
                    "force_row_wise",
                    "num_threads",
                    "seed",
                    "feature_fraction_seed",
                    "bagging_seed",
                    "data_random_seed",
                    "drop_seed",
                    "extra_seed",
                    "objective_seed",
                }
                unsupported = sorted(set(self.model.params) - allowed)
                if unsupported:
                    raise ValueError(
                        f"unsupported out-of-core LightGBM parameters: {unsupported}"
                    )
                if self.model.early_stopping.get("enabled", False):
                    raise ValueError(
                        "out-of-core LightGBM early stopping is unsupported"
                    )
                from glassbox.modeling.lightgbm_sequence import _lightgbm_params

                _lightgbm_params(
                    self.model,
                    self.problem.task,
                    self.budget.threads,
                    self.seed,
                )
            elif self.model.name == "xgboost":
                if (
                    self.incremental_training is not None
                    or self.lightgbm_sequence is not None
                    or self.xgboost_external_memory is None
                ):
                    raise ValueError(
                        "out-of-core XGBoost requires "
                        "xgboost_external_memory settings only"
                    )
                if self.problem.task not in {"binary_classification", "regression"}:
                    raise ValueError(
                        "out-of-core XGBoost supports binary classification "
                        "and regression"
                    )
                if (
                    self.problem.task == "binary_classification"
                    and len(self.problem.classes) != 2
                ):
                    raise ValueError(
                        "out-of-core XGBoost requires exactly two approved classes"
                    )
                if self.model.early_stopping.get("enabled", False):
                    raise ValueError(
                        "out-of-core XGBoost early stopping is unsupported"
                    )
                try:
                    from glassbox.modeling.xgboost_external_memory import (
                        xgboost_parameters,
                    )
                except ImportError as exc:
                    raise ValueError(
                        "out-of-core XGBoost requires the optional dependency; "
                        "install requirements-extras.txt"
                    ) from exc

                xgboost_parameters(
                    self.model,
                    task=self.problem.task,
                    threads=self.budget.threads,
                    seed=self.seed,
                )
            elif self.model.name not in {"sgd_classifier", "sgd_regressor"}:
                raise ValueError(
                    "OUT_OF_CORE mode supports only SGD classifier and regressor "
                    "or explicitly selected LightGBM Sequence"
                )
            if self.model.name in {"sgd_classifier", "sgd_regressor"}:
                if (
                    self.incremental_training is None
                    or self.lightgbm_sequence is not None
                ):
                    raise ValueError(
                        "SGD out-of-core mode requires incremental_training "
                        "settings only"
                    )
                expected_loss = (
                    "log_loss"
                    if self.model.name == "sgd_classifier"
                    else "squared_error"
                )
                if self.model.params.get("loss") != expected_loss:
                    raise ValueError(
                        f"{self.model.name} requires loss={expected_loss!r}"
                    )
                allowed_params = {"loss", "task", "input_features", "dataset_rows"}
                unsupported = sorted(set(self.model.params) - allowed_params)
                if unsupported:
                    raise ValueError(
                        "SGD optimizer settings belong in incremental_training; "
                        f"unsupported model parameters: {unsupported}"
                    )
                if self.model.early_stopping.get("enabled", False):
                    raise ValueError("SGD out-of-core early stopping is unsupported")
            search_spaces = {
                "sgd_classifier": "sgd_v1",
                "sgd_regressor": "sgd_v1",
                "lightgbm": "lightgbm_v1",
                "xgboost": "xgboost_v1",
            }
            parameter_space = self.search.out_of_core_parameter_space
            if self.search.strategy == "successive_halving":
                if self.search.max_candidates > 4:
                    raise ValueError(
                        "out-of-core parameter grids support at most 4 candidates"
                    )
                expected_space = search_spaces.get(self.model.name)
                if expected_space is None:
                    raise ValueError(
                        "out-of-core search supports only SGD, LightGBM, and XGBoost"
                    )
                if parameter_space != expected_space:
                    raise ValueError(
                        f"{self.model.name} search requires the approved "
                        f"parameter space {expected_space!r}"
                    )
                supported_metrics = (
                    {"roc_auc", "average_precision", "log_loss"}
                    if self.problem.task == "binary_classification"
                    else {"rmse", "mae", "r2"}
                )
                if self.primary_metric not in supported_metrics:
                    raise ValueError(
                        "out-of-core search metric is unsupported for the task: "
                        f"{self.primary_metric!r}"
                    )
            elif parameter_space is not None:
                raise ValueError(
                    "out_of_core_parameter_space requires successive_halving"
                )
            if self.search.strategy == "successive_halving":
                if self.search.tie_break_policy != "candidate_id_lexicographic":
                    raise ValueError(
                        "out-of-core search requires lexical candidate-ID tie-breaking"
                    )
            elif self.search.tie_break_policy is not None:
                raise ValueError("tie_break_policy requires successive_halving")
            if self.search.bootstrap_repetitions:
                raise ValueError(
                    "OUT_OF_CORE bootstrap intervals are not supported yet"
                )
            if self.feature_engineering is not None or self.cleaning is not None:
                raise ValueError(
                    "OUT_OF_CORE mode does not yet support approved cleaning or "
                    "feature engineering"
                )
        elif (
            self.incremental_training is not None
            or self.lightgbm_sequence is not None
            or self.xgboost_external_memory is not None
        ):
            raise ValueError(
                "out-of-core trainer settings require training_mode=OUT_OF_CORE"
            )
        elif self.search.out_of_core_parameter_space is not None:
            raise ValueError(
                "out_of_core_parameter_space requires OUT_OF_CORE training"
            )
        if self.model.name == "xgboost" and self.training_mode != "OUT_OF_CORE":
            raise ValueError(
                "XGBoost is available only in explicitly approved OUT_OF_CORE mode"
            )
        return self

    @property
    def config_hash(self) -> str:
        """SHA-256 of canonical JSON for all experiment-defining inputs."""
        config = self.model_dump(mode="json")
        if config.get("preset_provenance") is None:
            config.pop("preset_provenance", None)
        # Omit the new optional field when absent so legacy config identities
        # retain their pre-feature-engineering canonical payload.
        if config.get("feature_engineering") is None:
            config.pop("feature_engineering", None)
        if config.get("cleaning") is None:
            config.pop("cleaning", None)
        if config.get("incremental_training") is None:
            config.pop("incremental_training", None)
        if config.get("lightgbm_sequence") is None:
            config.pop("lightgbm_sequence", None)
        if config.get("xgboost_external_memory") is None:
            config.pop("xgboost_external_memory", None)
        search_payload = config.get("search")
        if (
            isinstance(search_payload, dict)
            and search_payload.get("out_of_core_parameter_space") is None
        ):
            search_payload.pop("out_of_core_parameter_space", None)
        if (
            isinstance(search_payload, dict)
            and search_payload.get("tie_break_policy") is None
        ):
            search_payload.pop("tie_break_policy", None)
        if config.get("training_mode_decision") is None:
            config.pop("training_mode_decision", None)
        payload = json.dumps(
            config,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
