"""Strict YAML schema, canonical identity, and explicit plan approval."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from yaml.events import AliasEvent  # type: ignore[import-untyped]
from yaml.nodes import MappingNode  # type: ignore[import-untyped]

from glassbox.features.cleaning import validate_cleaning_config
from glassbox.features.execution import validate_feature_engineering_config
from glassbox.ledger.models import LedgerEntry
from glassbox.modeling.experiment import ExperimentConfig

MAX_PLAN_BYTES = 2 * 1024 * 1024
_REFERENCE = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")
_SUPPORTED_MODELS = {
    "dummy",
    "logistic",
    "lightgbm",
    "random_forest",
    "hist_gradient_boosting",
    "sgd_classifier",
    "sgd_regressor",
    "xgboost",
}


class PlanDataset(BaseModel):
    """Immutable registered dataset identity and known column names."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reference: str
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    columns: list[str] = Field(min_length=1)

    @field_validator("reference")
    @classmethod
    def safe_reference(cls, value: str) -> str:
        if not _REFERENCE.fullmatch(value) or value in {".", ".."}:
            raise ValueError("dataset reference must be a safe registered identifier")
        return value

    @field_validator("columns")
    @classmethod
    def unique_columns(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)) or any(not item for item in value):
            raise ValueError("dataset column names must be unique and non-empty")
        return value


class PlanDecision(BaseModel):
    """Compact review explanation linked to the append-only Decision Ledger."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_id: str
    ledger_run_id: str
    ledger_sequence: int = Field(ge=1)
    evidence_reference: str
    action: str
    explanation: str
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    alternatives: list[str] = Field(default_factory=list)
    override_eligible: bool = False


class PlanOverride(BaseModel):
    """Explicit user change with before/after values for ledger provenance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field: str
    previous_value: Any
    new_value: Any
    actor: str = "user"
    reason: str = Field(min_length=1)
    ledger_run_id: str | None = None
    ledger_sequence: int | None = Field(default=None, ge=1)


class PlanApproval(BaseModel):
    """Hash binding indicating pending or approved local review state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["pending", "approved"] = "pending"
    executable_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    approval_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    actor: str | None = None
    ledger_run_id: str | None = None
    ledger_sequence: int | None = Field(default=None, ge=1)


class PlanDocument(BaseModel):
    """Human-readable plan that retains canonical ExperimentConfig objects."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    dataset: PlanDataset
    configurations: dict[str, ExperimentConfig] = Field(min_length=1)
    suggested_configurations: dict[str, ExperimentConfig] = Field(min_length=1)
    decisions: list[PlanDecision] = Field(default_factory=list)
    overrides: list[PlanOverride] = Field(default_factory=list)
    approval: PlanApproval = Field(default_factory=PlanApproval)

    @field_validator("configurations", "suggested_configurations")
    @classmethod
    def matching_config_keys(
        cls, value: dict[str, ExperimentConfig]
    ) -> dict[str, ExperimentConfig]:
        if any(name != config.model.name for name, config in value.items()):
            raise ValueError("configuration keys must match each model name")
        unsupported = sorted(set(value) - _SUPPORTED_MODELS)
        for name in unsupported:
            config = value[name]
            if not isinstance(config.model.params.get("__glassbox_plugin__"), dict):
                raise ValueError(f"unsupported model families: {unsupported}")
        return value

    @field_validator("decisions")
    @classmethod
    def unique_decision_ids(cls, value: list[PlanDecision]) -> list[PlanDecision]:
        ids = [item.decision_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("plan decision IDs must be unique")
        return value

    def validate_consistency(self) -> PlanDocument:
        columns = set(self.dataset.columns)
        from glassbox.modeling.trainers import default_registry

        trainer_registry = default_registry()
        targets = {config.problem.target for config in self.configurations.values()}
        tasks = {config.problem.task for config in self.configurations.values()}
        if len(targets) != 1 or len(tasks) != 1:
            raise ValueError("all candidate configurations must share target and task")
        for name, config in self.configurations.items():
            if name not in _SUPPORTED_MODELS:
                binding = config.model.params.get("__glassbox_plugin__")
                plugin_config = config.model.params.get("__glassbox_plugin_config__")
                if not isinstance(binding, dict) or not isinstance(plugin_config, dict):
                    raise ValueError(
                        f"{name}: plugin identity/configuration is missing"
                    )
                trainer_registry.register_plugin(name)
                trainer = trainer_registry.get(name)
                if getattr(trainer, "plugin_binding", None) != binding:
                    raise ValueError(f"{name}: installed plugin identity changed")
                from glassbox.plugins.registry import validate_structured_config

                plugin_impl = getattr(trainer, "plugin", None)
                if plugin_impl is None:
                    raise ValueError(f"{name}: trainer plugin adapter is invalid")
                if (
                    validate_structured_config(plugin_impl, plugin_config)
                    != plugin_config
                ):
                    raise ValueError(f"{name}: plugin configuration is not canonical")
                if not trainer.supports_in_memory:
                    raise ValueError(f"{name}: plugin does not support in-memory mode")
                if config.search.strategy == "successive_halving":
                    raise ValueError(f"{name}: trainer plugins do not support search")
                if config.training_mode == "OUT_OF_CORE":
                    raise ValueError(
                        f"{name}: plugin out-of-core execution is unsupported"
                    )
            trainer = trainer_registry.get(name)
            if config.problem.task not in trainer.tasks:
                raise ValueError(
                    f"{name}: trainer does not support task {config.problem.task!r}"
                )
            if (
                config.training_mode == "OUT_OF_CORE"
                and not trainer.supports_out_of_core
            ):
                raise ValueError(f"{name}: trainer does not support out-of-core mode")
            if config.training_mode != "OUT_OF_CORE" and not trainer.supports_in_memory:
                raise ValueError(f"{name}: trainer does not support in-memory mode")
            if config.dataset_hash != self.dataset.fingerprint:
                raise ValueError(f"{name}: dataset fingerprint does not match plan")
            if config.schema_hash != self.dataset.schema_fingerprint:
                raise ValueError(f"{name}: schema fingerprint does not match plan")
            if config.problem.target not in columns:
                raise ValueError(f"{name}: target is absent from dataset columns")
            if config.preprocessing.target != config.problem.target:
                raise ValueError(f"{name}: preprocessing target does not match problem")
            if config.primary_metric != config.problem.primary_metric:
                raise ValueError(f"{name}: primary metric does not match problem")
            if config.training_mode_decision is not None:
                decision = config.training_mode_decision
                if decision.selected_model not in self.configurations:
                    raise ValueError(
                        f"{name}: planner decision's selected model is absent"
                    )
                if (
                    decision.dataset_identity != self.dataset.fingerprint
                    or decision.schema_identity != self.dataset.schema_fingerprint
                ):
                    raise ValueError(
                        f"{name}: planner decision dataset identity does not match plan"
                    )
                if decision.task != config.problem.task:
                    raise ValueError(f"{name}: planner decision task does not match")
                selected_config = self.configurations[decision.selected_model]
                if selected_config.training_mode != decision.resolved_mode:
                    raise ValueError(
                        f"{name}: selected model mode does not match planner decision"
                    )
            if (
                config.problem.task == "binary_classification"
                and config.problem.positive_class not in config.problem.classes
            ):
                raise ValueError(f"{name}: positive class is not in target classes")
            if config.problem.target in config.preprocessing.included_columns:
                raise ValueError("target cannot be included as a predictor")
            if set(config.preprocessing.included_columns) & {
                item.name for item in config.preprocessing.excluded_columns
            }:
                raise ValueError(f"{name}: included and excluded features overlap")
            referenced = {
                *config.preprocessing.included_columns,
                *(item.name for item in config.preprocessing.excluded_columns),
                *config.preprocessing.numeric_columns,
                *config.preprocessing.boolean_columns,
                *config.preprocessing.categorical_low_columns,
                *config.preprocessing.categorical_high_columns,
                *config.preprocessing.datetime_columns,
                *config.preprocessing.gbdt_categorical_columns,
            }
            unknown = sorted(referenced - columns)
            if unknown:
                raise ValueError(f"{name}: unknown dataset columns: {unknown}")
            if config.feature_engineering is not None:
                if config.model.name == "dummy":
                    raise ValueError(
                        "feature engineering cannot be enabled for the dummy baseline"
                    )
                validate_feature_engineering_config(
                    config.feature_engineering,
                    target=config.problem.target,
                    included_columns=config.preprocessing.included_columns,
                    excluded_columns=[
                        item.name for item in config.preprocessing.excluded_columns
                    ],
                    dataset_fingerprint=self.dataset.fingerprint,
                    schema_fingerprint=self.dataset.schema_fingerprint,
                    model_name=config.model.name,
                )
            if config.cleaning is not None:
                if config.model.name == "dummy":
                    raise ValueError(
                        "cleaning cannot be enabled for the dummy baseline"
                    )
                cleaning_sources = set(config.preprocessing.included_columns)
                if config.feature_engineering is not None:
                    feature_payload = config.feature_engineering
                    transformations = feature_payload.get("transformations", {})
                    operations = transformations.get("operations", [])
                    cleaning_sources.update(
                        source
                        for operation in operations
                        for source in operation.get("sources", [])
                    )
                validate_cleaning_config(
                    config.cleaning,
                    columns=sorted(cleaning_sources),
                    target=config.problem.target,
                    excluded_columns=[
                        item.name for item in config.preprocessing.excluded_columns
                    ],
                )
            if config.model.name != "dummy":
                represented = {
                    *config.preprocessing.numeric_columns,
                    *config.preprocessing.boolean_columns,
                    *config.preprocessing.categorical_low_columns,
                    *config.preprocessing.categorical_high_columns,
                    *config.preprocessing.datetime_columns,
                    *config.preprocessing.gbdt_categorical_columns,
                }
                if represented != set(config.preprocessing.included_columns):
                    raise ValueError(
                        f"{name}: included features must match the preprocessing "
                        "type-specific feature lists"
                    )
        if set(self.configurations) - set(self.suggested_configurations):
            raise ValueError("a candidate cannot be added without a planner proposal")
        if "dummy" not in self.configurations and any(
            config.training_mode != "OUT_OF_CORE"
            for config in self.configurations.values()
        ):
            raise ValueError("the dummy baseline must remain a plan candidate")
        changes: dict[str, tuple[Any, Any]] = {}
        before_models = sorted(self.suggested_configurations)
        after_models = sorted(self.configurations)
        if before_models != after_models:
            changes["configurations.candidate_models"] = (before_models, after_models)
        for name in sorted(
            set(self.configurations) & set(self.suggested_configurations)
        ):
            before = self.suggested_configurations[name].model_dump(mode="json")
            after = self.configurations[name].model_dump(mode="json")
            changes.update(
                _leaf_differences(
                    before,
                    after,
                    f"configurations.{name}",
                )
            )
        recorded = {item.field: item for item in self.overrides}
        for field, (before, after) in changes.items():
            override = recorded.get(field)
            if override is None:
                raise ValueError(f"unrecorded user override: {field}")
            if override.previous_value != before or override.new_value != after:
                raise ValueError(f"override values do not match plan edit: {field}")
        extra_overrides = sorted(set(recorded) - set(changes))
        if extra_overrides:
            raise ValueError(f"stale or unused override records: {extra_overrides}")
        return self


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]
    """SafeLoader variant rejecting duplicate mapping keys."""

    def construct_mapping(
        self, node: MappingNode, deep: bool = False
    ) -> dict[Any, Any]:
        if not isinstance(node, MappingNode):
            raise yaml.constructor.ConstructorError(
                None, None, "expected a mapping node", node.start_mark
            )
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in mapping
            except TypeError as exc:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "mapping keys must be scalar values",
                    key_node.start_mark,
                ) from exc
            if duplicate:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _UniqueKeyLoader.construct_mapping,
)


def _reject_unknown_fields(value: Any, model: type[BaseModel], path: str) -> None:
    if not isinstance(value, dict):
        return
    fields = model.model_fields
    unknown = set(value) - set(fields)
    if unknown:
        raise ValueError(f"unknown fields at {path}: {sorted(unknown)}")
    for name, field in fields.items():
        if name not in value:
            continue
        _check_nested(value[name], field.annotation, f"{path}.{name}")


def _check_nested(value: Any, annotation: Any, path: str) -> None:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        _reject_unknown_fields(value, annotation, path)
        return
    for argument in get_args(annotation):
        origin = get_origin(annotation)
        if origin is dict and len(get_args(annotation)) == 2:
            if isinstance(value, dict):
                _check_nested(value, argument, path)
            return
        if origin in (list, tuple, set, frozenset) and isinstance(value, list):
            for index, item in enumerate(value):
                _check_nested(item, argument, f"{path}[{index}]")
        elif isinstance(argument, type) and issubclass(argument, BaseModel):
            _reject_unknown_fields(value, argument, path)


def _json_types(value: Any, path: str = "plan") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite numeric value at {path}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _json_types(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError(f"non-string mapping key at {path}")
        for key, item in value.items():
            _json_types(item, f"{path}.{key}")
        return
    raise ValueError(f"unsupported YAML value {type(value).__name__} at {path}")


def _leaf_differences(before: Any, after: Any, path: str) -> dict[str, tuple[Any, Any]]:
    if isinstance(before, dict) and isinstance(after, dict):
        result: dict[str, tuple[Any, Any]] = {}
        for key in sorted(set(before) | set(after)):
            if key not in before or key not in after:
                result[f"{path}.{key}"] = (before.get(key), after.get(key))
            else:
                result.update(
                    _leaf_differences(before[key], after[key], f"{path}.{key}")
                )
        return result
    if before != after:
        return {path: (before, after)}
    return {}


def parse_plan(text: str) -> PlanDocument:
    """Parse bounded safe YAML and validate strict plan/canonical config schemas."""
    if len(text.encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError(f"plan exceeds {MAX_PLAN_BYTES}-byte limit")
    if any(isinstance(event, AliasEvent) for event in yaml.parse(text)):
        raise ValueError("YAML aliases are not supported in plans")
    try:
        raw = yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid safe YAML plan: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("plan YAML root must be a mapping")
    _json_types(raw)
    _reject_unknown_fields(raw, PlanDocument, "plan")
    _reject_unknown_fields(raw.get("dataset"), PlanDataset, "plan.dataset")
    _reject_unknown_fields(raw.get("approval"), PlanApproval, "plan.approval")
    for field_name in ("configurations", "suggested_configurations"):
        for name, config in (raw.get(field_name) or {}).items():
            _reject_unknown_fields(
                config, ExperimentConfig, f"plan.{field_name}.{name}"
            )
    try:
        return PlanDocument.model_validate(raw).validate_consistency()
    except ValidationError as exc:
        raise ValueError(f"invalid plan schema: {exc}") from exc


def executable_payload(plan: PlanDocument) -> dict[str, Any]:
    """Return only schema and execution-affecting dataset/configuration data."""
    configurations: dict[str, Any] = {}
    for name, config in sorted(plan.configurations.items()):
        payload = config.model_dump(mode="json")
        if payload.get("feature_engineering") is None:
            payload.pop("feature_engineering", None)
        if payload.get("cleaning") is None:
            payload.pop("cleaning", None)
        if payload.get("incremental_training") is None:
            payload.pop("incremental_training", None)
        if payload.get("lightgbm_sequence") is None:
            payload.pop("lightgbm_sequence", None)
        if payload.get("xgboost_external_memory") is None:
            payload.pop("xgboost_external_memory", None)
        if payload.get("preset_provenance") is None:
            payload.pop("preset_provenance", None)
        if payload.get("training_mode_decision") is None:
            payload.pop("training_mode_decision", None)
        search_payload = payload.get("search")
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
        configurations[name] = payload
    return {
        "schema_version": plan.schema_version,
        "dataset": plan.dataset.model_dump(mode="json"),
        "configurations": configurations,
    }


def plan_identity(plan: PlanDocument) -> str:
    canonical = json.dumps(
        executable_payload(plan),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def validate_executable_compatibility(plan: PlanDocument) -> None:
    """Reject candidate sets with inconsistent shared execution settings."""
    shared_fields = (
        "problem",
        "split",
        "search",
        "budget",
        "seed",
        "sample_seed",
        "sample_rows",
        "training_mode",
        "incremental_training",
        "lightgbm_sequence",
        "xgboost_external_memory",
        "training_mode_decision",
        "primary_metric",
        "code_version",
    )
    configs = list(plan.configurations.items())
    if not configs:
        raise ValueError("plan has no executable candidates")
    reference_name, reference = configs[0]
    for name, candidate in configs[1:]:
        for field_name in shared_fields:
            if getattr(candidate, field_name) != getattr(reference, field_name):
                raise ValueError(
                    f"candidate {name!r} disagrees with {reference_name!r} on "
                    f"shared execution field {field_name!r}"
                )
    # The baseline intentionally has no predictors. Every model that can use
    # features must share the same approval-bound feature program.
    feature_configs = {
        json.dumps(
            {
                "feature_engineering": config.feature_engineering,
                "cleaning": config.cleaning,
            },
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        for name, config in configs
        if name != "dummy"
    }
    if len(feature_configs) > 1:
        raise ValueError(
            "non-dummy candidates disagree on shared cleaning/feature config"
        )


def apply_plan_override(
    plan: PlanDocument,
    *,
    field: str,
    new_value: Any,
    reason: str,
    actor: str = "user",
) -> PlanDocument:
    """Apply one allowlisted typed override and persist its before/after record."""
    if not reason.strip():
        raise ValueError("override reason must not be empty")
    _json_types(new_value, "override.new_value")
    override_path = field.split(".")
    if field == "configurations.candidate_models":
        if not isinstance(new_value, list) or any(
            not isinstance(name, str) for name in new_value
        ):
            raise ValueError("candidate_models override must be a list of model names")
        selected = list(dict.fromkeys(new_value))
        if "dummy" not in selected and any(
            config.training_mode != "OUT_OF_CORE"
            for config in plan.configurations.values()
        ):
            raise ValueError("the dummy baseline cannot be removed")
        if set(selected) - set(plan.configurations):
            raise ValueError(
                "candidate override selects a model without a planned config"
            )
        original_value: Any = sorted(plan.suggested_configurations)
        result_configs = {name: plan.configurations[name] for name in selected}
        field_name = field
    elif len(override_path) in {1, 2} and override_path[0] in {
        "split",
        "search",
        "budget",
        "problem",
        "seed",
        "sample_rows",
        "sample_seed",
        "training_mode",
        "incremental_training",
        "lightgbm_sequence",
        "xgboost_external_memory",
    }:
        component_path = override_path
        if len(component_path) == 1 and component_path[0] in {
            "split",
            "search",
            "budget",
            "problem",
        }:
            raise ValueError("shared object overrides must name one field")
        override_records: list[PlanOverride] = []
        shared_configs: dict[str, ExperimentConfig] = {}
        for model_name, config in plan.configurations.items():
            raw_config = config.model_dump(mode="json")
            shared_parent: dict[str, Any] = raw_config
            for component in component_path[:-1]:
                next_value = shared_parent.get(component)
                if not isinstance(next_value, dict):
                    raise ValueError(f"override path does not exist: {field}")
                shared_parent = next_value
            leaf = component_path[-1]
            if leaf not in shared_parent:
                raise ValueError(f"override field does not exist: {field}")
            shared_parent[leaf] = new_value
            try:
                shared_configs[model_name] = ExperimentConfig.model_validate(raw_config)
            except ValidationError as exc:
                raise ValueError(f"invalid override for {field}: {exc}") from exc
            qualified_field = f"configurations.{model_name}.{field}"
            suggested = plan.suggested_configurations[model_name].model_dump(
                mode="json"
            )
            shared_baseline: Any = suggested
            for component in component_path[:-1]:
                shared_baseline = shared_baseline[component]
            original_value = shared_baseline[leaf]
            if new_value != original_value:
                override_records.append(
                    PlanOverride(
                        field=qualified_field,
                        previous_value=original_value,
                        new_value=new_value,
                        actor=actor,
                        reason=reason,
                    )
                )
        replaced_fields = {
            f"configurations.{name}.{field}" for name in plan.configurations
        }
        overrides = [
            item for item in plan.overrides if item.field not in replaced_fields
        ]
        overrides.extend(override_records)
        updated = plan.model_copy(
            update={
                "configurations": shared_configs,
                "overrides": overrides,
                "approval": PlanApproval(),
            }
        )
        try:
            return PlanDocument.model_validate(
                updated.model_dump(mode="python")
            ).validate_consistency()
        except ValidationError as exc:
            raise ValueError(f"invalid overridden plan: {exc}") from exc
    else:
        if len(override_path) < 3 or override_path[0] != "configurations":
            raise ValueError("override field is not supported")
        model_name = override_path[1]
        if model_name not in plan.configurations:
            raise ValueError(f"unknown planned model {model_name!r}")
        section = override_path[2]
        if section not in {
            "split",
            "preprocessing",
            "search",
            "budget",
            "problem",
            "model",
        }:
            if len(override_path) != 3 or section not in {
                "seed",
                "sample_rows",
                "sample_seed",
                "training_mode",
                "feature_engineering",
                "cleaning",
                "incremental_training",
                "lightgbm_sequence",
                "xgboost_external_memory",
            }:
                raise ValueError(f"override section {section!r} is not supported")
        elif len(override_path) != 4:
            raise ValueError("nested overrides must name one configuration field")
        config = plan.configurations[model_name]
        raw_config = config.model_dump(mode="json")
        parent: dict[str, Any] = raw_config
        for component in override_path[2:-1]:
            value = parent.get(component)
            if not isinstance(value, dict):
                raise ValueError(f"override path does not exist: {field}")
            parent = value
        leaf = override_path[-1]
        if leaf not in parent:
            raise ValueError(f"override field does not exist: {field}")
        parent[leaf] = new_value
        try:
            replacement = ExperimentConfig.model_validate(raw_config)
        except ValidationError as exc:
            raise ValueError(f"invalid override for {field}: {exc}") from exc
        result_configs = {**plan.configurations, model_name: replacement}
        field_name = field
        suggested = plan.suggested_configurations[model_name].model_dump(mode="json")
        baseline: Any = suggested
        for component in override_path[2:-1]:
            baseline = baseline[component]
        original_value = baseline[leaf]

    overrides = [item for item in plan.overrides if item.field != field_name]
    if new_value != original_value:
        overrides.append(
            PlanOverride(
                field=field_name,
                previous_value=original_value,
                new_value=new_value,
                actor=actor,
                reason=reason,
            )
        )
    updated = plan.model_copy(
        update={
            "configurations": result_configs,
            "overrides": overrides,
            "approval": PlanApproval(),
        }
    )
    try:
        return PlanDocument.model_validate(
            updated.model_dump(mode="python")
        ).validate_consistency()
    except ValidationError as exc:
        raise ValueError(f"invalid overridden plan: {exc}") from exc


def approve_plan(plan: PlanDocument, *, actor: str = "local_user") -> PlanDocument:
    """Bind approval to the current canonical executable plan hash."""
    plan.validate_consistency()
    validate_executable_compatibility(plan)
    identity = plan_identity(plan)
    approval_id = hashlib.sha256(
        f"glassbox-approval-v1:{identity}".encode("ascii")
    ).hexdigest()
    approved = plan.model_copy(
        update={
            "approval": PlanApproval(
                status="approved",
                executable_hash=identity,
                approval_identity=approval_id,
                actor=actor,
            )
        }
    )
    return approved


def propose_feature_exclusions(
    plan: PlanDocument, columns: tuple[str, ...], *, reason: str
) -> PlanDocument:
    """Create a pending, fully validated copy with only selected predictors removed."""
    if not columns or len(columns) != len(set(columns)) or not reason.strip():
        raise ValueError("exclusions must be unique, nonempty, and explained")
    selected = set(columns)
    targets = {config.problem.target for config in plan.configurations.values()}
    if selected & targets:
        raise ValueError("target cannot be excluded")
    active = {
        name
        for config in plan.configurations.values()
        for name in config.preprocessing.included_columns
    }
    if selected - active:
        raise ValueError(
            f"columns are not active predictors: {sorted(selected - active)}"
        )
    lists = (
        "included_columns",
        "numeric_columns",
        "numeric_quantile_columns",
        "numeric_standard_columns",
        "boolean_columns",
        "categorical_low_columns",
        "categorical_high_columns",
        "datetime_columns",
        "gbdt_categorical_columns",
        "missing_indicator_columns",
    )
    configurations: dict[str, ExperimentConfig] = {}
    for name, config in plan.configurations.items():
        raw = config.model_dump(mode="json")
        preprocessing = raw["preprocessing"]
        removed = selected & set(preprocessing["included_columns"])
        for field in lists:
            preprocessing[field] = [
                value for value in preprocessing[field] if value not in selected
            ]
        preprocessing["datetime_formats"] = {
            key: value
            for key, value in preprocessing["datetime_formats"].items()
            if key not in selected
        }
        preprocessing["excluded_columns"].extend(
            {"name": column, "reason": reason} for column in sorted(removed)
        )
        if name != "dummy" and not preprocessing["included_columns"]:
            raise ValueError(f"{name}: exclusion would leave no active predictors")
        configurations[name] = ExperimentConfig.model_validate(raw)
    previous = {item.field: item for item in plan.overrides}
    overrides: list[PlanOverride] = []
    for name, config in configurations.items():
        before = plan.suggested_configurations[name].model_dump(mode="json")
        after = config.model_dump(mode="json")
        for field, (old, new) in _leaf_differences(
            before, after, f"configurations.{name}"
        ).items():
            existing = previous.get(field)
            overrides.append(
                existing
                if existing is not None
                and existing.previous_value == old
                and existing.new_value == new
                else PlanOverride(
                    field=field,
                    previous_value=old,
                    new_value=new,
                    reason=reason,
                )
            )
    proposed = PlanDocument.model_validate(
        plan.model_copy(
            update={
                "configurations": configurations,
                "overrides": overrides,
                "approval": PlanApproval(),
            }
        ).model_dump(mode="json")
    ).validate_consistency()
    validate_executable_compatibility(proposed)
    return proposed


def executable_plan_diff(
    base: PlanDocument, proposed: PlanDocument
) -> list[dict[str, Any]]:
    """Describe actual executable changes in stable path order."""
    return [
        {"path": path, "operation": "replace", "before": before, "after": after}
        for path, (before, after) in sorted(
            _leaf_differences(
                executable_payload(base), executable_payload(proposed), "plan"
            ).items()
        )
    ]


def validate_approved_plan(plan: PlanDocument) -> str:
    """Reject pending, stale, or malformed approval and return plan identity."""
    identity = plan_identity(plan)
    approval = plan.approval
    if approval.status != "approved":
        raise ValueError("plan approval is pending; approve the validated plan first")
    if approval.executable_hash != identity:
        raise ValueError("plan approval is stale: executable fields have changed")
    expected = hashlib.sha256(
        f"glassbox-approval-v1:{identity}".encode("ascii")
    ).hexdigest()
    if approval.approval_identity != expected:
        raise ValueError("plan approval identity is invalid")
    plan.validate_consistency()
    validate_executable_compatibility(plan)
    return identity


def load_plan(path: str | Path) -> PlanDocument:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"plan file does not exist: {source}")
    if source.stat().st_size > MAX_PLAN_BYTES:
        raise ValueError(f"plan exceeds {MAX_PLAN_BYTES}-byte limit")
    return parse_plan(source.read_text(encoding="utf-8"))


def save_plan(plan: PlanDocument, path: str | Path) -> Path:
    destination = Path(path).expanduser().resolve()
    if destination.exists():
        raise ValueError(f"plan output exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        plan.model_dump(mode="json"),
        allow_unicode=True,
        sort_keys=True,
        default_flow_style=False,
    )
    if len(text.encode("utf-8")) > MAX_PLAN_BYTES:
        raise ValueError(f"serialized plan exceeds {MAX_PLAN_BYTES}-byte limit")
    destination.write_text(text, encoding="utf-8", newline="\n")
    return destination


def plan_from_configurations(
    *,
    reference: str,
    fingerprint: str,
    schema_fingerprint: str,
    columns: list[str],
    configurations: dict[str, ExperimentConfig],
    ledger_entries: list[LedgerEntry],
) -> PlanDocument:
    """Create a pending review plan linked to existing compact Ledger evidence."""
    decisions: list[PlanDecision] = []
    for entry in ledger_entries:
        evidence_summary = {
            key: value
            for key, value in sorted(entry.evidence.items())
            if isinstance(value, (str, int, float, bool)) or value is None
        }
        decisions.append(
            PlanDecision(
                decision_id=entry.display_id,
                ledger_run_id=entry.run_id,
                ledger_sequence=entry.seq,
                evidence_reference=f"ledger:{entry.run_id}:{entry.seq}",
                action=entry.decision,
                explanation="; ".join(entry.reasons),
                evidence_summary=evidence_summary,
                confidence=entry.confidence,
                alternatives=entry.alternatives,
                override_eligible=entry.overridable,
            )
        )
    return PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference=reference,
            fingerprint=fingerprint,
            schema_fingerprint=schema_fingerprint,
            columns=columns,
        ),
        configurations=configurations,
        suggested_configurations=configurations,
        decisions=decisions,
        approval=PlanApproval(),
    ).validate_consistency()
