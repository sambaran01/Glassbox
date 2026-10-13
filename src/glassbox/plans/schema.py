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

from glassbox.modeling.experiment import ExperimentConfig

MAX_PLAN_BYTES = 2 * 1024 * 1024
_REFERENCE = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")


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
    action: str
    explanation: str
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


class PlanApproval(BaseModel):
    """Hash binding indicating pending or approved local review state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["pending", "approved"] = "pending"
    executable_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    approval_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    actor: str | None = None


class PlanDocument(BaseModel):
    """Human-readable plan that retains canonical ExperimentConfig objects."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    dataset: PlanDataset
    configurations: dict[str, ExperimentConfig] = Field(min_length=1)
    decisions: list[PlanDecision] = Field(default_factory=list)
    overrides: list[PlanOverride] = Field(default_factory=list)
    approval: PlanApproval = Field(default_factory=PlanApproval)

    @field_validator("configurations")
    @classmethod
    def matching_config_keys(
        cls, value: dict[str, ExperimentConfig]
    ) -> dict[str, ExperimentConfig]:
        if any(name != config.model.name for name, config in value.items()):
            raise ValueError("configuration keys must match each model name")
        supported = {
            "dummy",
            "logistic",
            "lightgbm",
            "random_forest",
            "hist_gradient_boosting",
        }
        unsupported = sorted(set(value) - supported)
        if unsupported:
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
        for name, config in self.configurations.items():
            if config.dataset_hash != self.dataset.fingerprint:
                raise ValueError(f"{name}: dataset fingerprint does not match plan")
            if config.schema_hash != self.dataset.schema_fingerprint:
                raise ValueError(f"{name}: schema fingerprint does not match plan")
            if config.problem.target not in columns:
                raise ValueError(f"{name}: target is absent from dataset columns")
            if config.problem.target in config.preprocessing.included_columns:
                raise ValueError("target cannot be included as a predictor")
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
    for name, config in (raw.get("configurations") or {}).items():
        _reject_unknown_fields(config, ExperimentConfig, f"plan.configurations.{name}")
    try:
        return PlanDocument.model_validate(raw).validate_consistency()
    except ValidationError as exc:
        raise ValueError(f"invalid plan schema: {exc}") from exc


def executable_payload(plan: PlanDocument) -> dict[str, Any]:
    """Return only schema and execution-affecting dataset/configuration data."""
    return {
        "schema_version": plan.schema_version,
        "dataset": plan.dataset.model_dump(mode="json"),
        "configurations": {
            name: config.model_dump(mode="json")
            for name, config in sorted(plan.configurations.items())
        },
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


def approve_plan(plan: PlanDocument, *, actor: str = "local_user") -> PlanDocument:
    """Bind approval to the current canonical executable plan hash."""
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
    destination.write_text(text, encoding="utf-8", newline="\n")
    return destination
