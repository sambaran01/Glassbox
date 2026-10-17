"""Canonical, approved-plan representation for generated training code.

This module defines the validated boundary for the plan-aware generator. It
does not generate Python or alter the legacy execution path yet.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import (
    ExcludedColumn,
    PreprocessingSpec,
    TrainingMode,
)
from glassbox.modeling.problem import ProblemTask
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.plans.schema import (
    PlanDecision,
    PlanDocument,
    PlanOverride,
    validate_approved_plan,
)

IR_COMPILER_VERSION: Literal["glassbox-training-ir/1"] = "glassbox-training-ir/1"

_METRICS_BY_TASK: dict[ProblemTask, tuple[str, ...]] = {
    "regression": ("mae", "mse", "rmse", "r2", "mape"),
    "binary_classification": (
        "accuracy",
        "confusion_matrix",
        "precision",
        "recall",
        "f1",
        "roc_auc",
        "average_precision",
        "log_loss",
        "threshold",
    ),
    "multiclass_classification": (
        "accuracy",
        "confusion_matrix",
        "f1_macro",
        "f1_weighted",
        "roc_auc_ovr",
        "log_loss",
    ),
}


class DatasetBinding(BaseModel):
    """Dataset identity and ordered schema frozen into the reviewed plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference: str = Field(min_length=1, max_length=160)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    columns: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_schema(self) -> DatasetBinding:
        if re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", self.reference) is None:
            raise ValueError("dataset reference is not a safe registered identifier")
        if any(not column for column in self.columns):
            raise ValueError("dataset columns must be non-empty")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("dataset columns must be unique")
        return self


class EvaluationContract(BaseModel):
    """Task-appropriate metrics and the existing holdout evaluation policy."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task: ProblemTask
    primary_metric: str = Field(min_length=1)
    direction: Literal["maximize", "minimize"]
    recorded_metric_names: tuple[str, ...] = Field(min_length=1)
    selection_partition: Literal["validation"] = "validation"
    final_test_policy: Literal["single_use_after_selection"] = (
        "single_use_after_selection"
    )

    @model_validator(mode="after")
    def validate_metrics(self) -> EvaluationContract:
        if self.recorded_metric_names != _METRICS_BY_TASK[self.task]:
            raise ValueError("evaluation metrics do not match the approved task")
        if self.primary_metric not in self.recorded_metric_names:
            raise ValueError("primary metric is not available for the approved task")
        return self


class RuntimeIdentity(BaseModel):
    """Glassbox source/runtime versions frozen by the approved config."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    glassbox_version: str = Field(min_length=1)
    code_version: str = Field(min_length=1)


class ReviewEvidence(BaseModel):
    """Recorded Ledger decisions and user overrides for explanatory outputs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decisions: tuple[PlanDecision, ...]
    overrides: tuple[PlanOverride, ...]
    identity: str = Field(pattern=r"^[0-9a-f]{64}$")

    @staticmethod
    def digest(
        decisions: tuple[PlanDecision, ...], overrides: tuple[PlanOverride, ...]
    ) -> str:
        payload = {
            "decisions": [item.model_dump(mode="json") for item in decisions],
            "overrides": [item.model_dump(mode="json") for item in overrides],
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @model_validator(mode="after")
    def validate_identity(self) -> ReviewEvidence:
        if self.identity != self.digest(self.decisions, self.overrides):
            raise ValueError("review evidence identity does not match its records")
        return self


class PlanAwareTrainingIR(BaseModel):
    """Stable typed IR compiled from one model in an approved plan.

    The full ExperimentConfig is retained as canonical execution data. Named
    fields make important choices directly consumable by a future specialized
    code generator without trying to rediscover them from generic config JSON.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ir_schema_version: Literal[1] = 1
    compiler_version: Literal["glassbox-training-ir/1"] = IR_COMPILER_VERSION
    plan_schema_version: Literal[1]
    plan_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    approval_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    configuration_name: str = Field(min_length=1, max_length=160)
    dataset: DatasetBinding
    configuration_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: str = Field(min_length=1)
    task: ProblemTask
    approved_exclusions: tuple[ExcludedColumn, ...]
    split: SplitSpec
    preprocessing: PreprocessingSpec
    feature_engineering: dict[str, Any] | None
    cleaning: dict[str, Any] | None
    model: ModelSpec
    training_mode: TrainingMode
    search: SearchSpec
    evaluation: EvaluationContract
    resource_requirements: ResourceBudget
    review_evidence: ReviewEvidence
    artifact_outputs: tuple[str, ...] = Field(min_length=1)
    runtime_dependencies: tuple[str, ...] = Field(min_length=1)
    runtime_identity: RuntimeIdentity
    execution_config: ExperimentConfig

    @model_validator(mode="after")
    def validate_bindings(self) -> PlanAwareTrainingIR:
        config = self.execution_config
        if self.configuration_name != self.model.name:
            raise ValueError("configuration name does not match the model")
        if self.configuration_hash != config.config_hash:
            raise ValueError("configuration hash does not match execution config")
        if self.dataset.fingerprint != config.dataset_hash:
            raise ValueError("dataset fingerprint does not match execution config")
        if self.dataset.schema_fingerprint != config.schema_hash:
            raise ValueError("schema fingerprint does not match execution config")
        if (
            self.target != config.problem.target
            or self.target != self.preprocessing.target
        ):
            raise ValueError("target does not match approved preprocessing config")
        if self.task != config.problem.task or self.task != self.evaluation.task:
            raise ValueError("task does not match approved evaluation config")
        if self.split != config.split:
            raise ValueError("split does not match approved execution config")
        if self.preprocessing != config.preprocessing:
            raise ValueError("preprocessing does not match approved execution config")
        if self.model != config.model:
            raise ValueError("model does not match approved execution config")
        if self.training_mode != config.training_mode:
            raise ValueError("training mode does not match approved execution config")
        if self.search != config.search:
            raise ValueError("search does not match approved execution config")
        if self.resource_requirements != config.budget:
            raise ValueError("resource requirements do not match approved config")
        if self.runtime_identity != RuntimeIdentity(
            glassbox_version=config.glassbox_version,
            code_version=config.code_version,
        ):
            raise ValueError("runtime identity does not match approved config")
        if self.approved_exclusions != tuple(config.preprocessing.excluded_columns):
            raise ValueError("excluded features do not match approved preprocessing")
        if self.feature_engineering != config.feature_engineering:
            raise ValueError("feature operations do not match approved config")
        if self.cleaning != config.cleaning:
            raise ValueError("cleaning operations do not match approved config")
        if self.evaluation.primary_metric != config.primary_metric:
            raise ValueError("evaluation metric does not match approved config")
        if self.evaluation.direction != config.problem.metric_direction:
            raise ValueError("evaluation direction does not match approved config")
        if len(set(self.artifact_outputs)) != len(self.artifact_outputs):
            raise ValueError("artifact output names must be unique")
        if len(set(self.runtime_dependencies)) != len(self.runtime_dependencies):
            raise ValueError("runtime dependencies must be unique")
        return self

    def canonical_json(self) -> str:
        """Return deterministic UTF-8-compatible JSON with no local paths/time."""
        # Pydantic's frozen models are shallow. Revalidate a fresh document so
        # nested JSON dictionaries cannot be changed after plan compilation and
        # silently produce an IR whose approved hash no longer matches.
        validated = PlanAwareTrainingIR.model_validate(self.model_dump(mode="python"))
        return json.dumps(
            validated.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    def canonical_bytes(self) -> bytes:
        return self.canonical_json().encode("utf-8")

    @property
    def identity(self) -> str:
        """SHA-256 identity of this canonical IR document."""
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def compile_training_ir(
    plan: PlanDocument, configuration_name: str
) -> PlanAwareTrainingIR:
    """Compile one selected candidate from a validated, approved plan.

    The output intentionally contains no timestamp, local dataset path, or
    executable user expression. It is a data-only boundary; Python generation
    remains on the legacy generator until the specialized backend is complete.
    """
    approved_identity = validate_approved_plan(plan)
    approval_identity = plan.approval.approval_identity
    if approval_identity is None:
        raise ValueError("approved plan does not include an approval identity")
    try:
        config = plan.configurations[configuration_name]
    except KeyError as exc:
        raise ValueError(
            f"configuration {configuration_name!r} is not present in the approved plan"
        ) from exc

    dependencies = {
        "joblib",
        "numpy",
        "pandas",
        "pyarrow",
        "scikit-learn",
    }
    if (
        config.feature_engineering is not None
        or config.cleaning is not None
        or config.training_mode == "OUT_OF_CORE"
    ):
        dependencies.update({"pydantic", "scipy"})
    if config.search.strategy == "successive_halving":
        dependencies.add("psutil")
    if config.model.name == "lightgbm":
        dependencies.add("lightgbm")
    if config.model.name == "xgboost":
        dependencies.add("xgboost")
    plugin_binding = config.model.params.get("__glassbox_plugin__")
    if isinstance(plugin_binding, dict):
        distribution = plugin_binding.get("distribution")
        if isinstance(distribution, str) and distribution:
            dependencies.update({distribution, "glassbox"})

    decisions = tuple(plan.decisions)
    overrides = tuple(plan.overrides)
    review_evidence = ReviewEvidence(
        decisions=decisions,
        overrides=overrides,
        identity=ReviewEvidence.digest(decisions, overrides),
    )

    model_filename = "model.ubj" if config.model.name == "xgboost" else "model.joblib"
    outputs = {
        "source/training.py",
        "source/preprocessing.py",
        "source/evaluation.py",
        "source/predict.py",
        "source/diagnostics.py",
        "config/config.json",
        f"model/{model_filename}",
        "metrics.json",
        "comparison.json",
        "metadata/plan.json",
        "metadata/diagnostics.json",
        "requirements.txt",
        "environment.json",
        "manifest.json",
    }
    if config.training_mode == "OUT_OF_CORE":
        outputs.add("source/out_of_core.py")
    if config.feature_engineering is not None or config.cleaning is not None:
        outputs.add("metadata/feature-engineering.json")
    if config.training_mode == "OUT_OF_CORE" and config.model.name != "dummy":
        outputs.add("metadata/incremental-preprocessing.json")

    return PlanAwareTrainingIR(
        plan_schema_version=plan.schema_version,
        plan_identity=approved_identity,
        approval_identity=approval_identity,
        configuration_name=configuration_name,
        dataset=DatasetBinding(
            reference=plan.dataset.reference,
            fingerprint=plan.dataset.fingerprint,
            schema_fingerprint=plan.dataset.schema_fingerprint,
            columns=tuple(plan.dataset.columns),
        ),
        configuration_hash=config.config_hash,
        target=config.problem.target,
        task=config.problem.task,
        approved_exclusions=tuple(config.preprocessing.excluded_columns),
        split=config.split,
        preprocessing=config.preprocessing,
        feature_engineering=config.feature_engineering,
        cleaning=config.cleaning,
        model=config.model,
        training_mode=config.training_mode,
        search=config.search,
        evaluation=EvaluationContract(
            task=config.problem.task,
            primary_metric=config.primary_metric,
            direction=config.problem.metric_direction,
            recorded_metric_names=_METRICS_BY_TASK[config.problem.task],
        ),
        resource_requirements=config.budget,
        review_evidence=review_evidence,
        artifact_outputs=tuple(sorted(outputs)),
        runtime_dependencies=tuple(sorted(dependencies)),
        runtime_identity=RuntimeIdentity(
            glassbox_version=config.glassbox_version,
            code_version=config.code_version,
        ),
        execution_config=config,
    )
