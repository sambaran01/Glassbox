"""Review and import advisory feature recommendations into pending plans."""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.staging import publish_file_no_replace
from glassbox.eda.models import AnalysisBundle
from glassbox.features.discovery import verify_artifact_identity
from glassbox.features.execution import (
    ExplicitFeatureSelection,
    FeatureEngineeringConfig,
    FeatureEngineeringProvenance,
)
from glassbox.features.models import FeatureRecommendationArtifact, Recommendation
from glassbox.features.specs import TransformOperation, TransformSpec
from glassbox.modeling.experiment import ExperimentConfig
from glassbox.plans.schema import (
    PlanApproval,
    PlanDocument,
    PlanOverride,
    plan_identity,
)

MAX_RECOMMENDATION_BYTES = 20 * 1024 * 1024
MAX_EVIDENCE_BYTES = 20 * 1024 * 1024


class RecommendationReview(BaseModel):
    """Machine-readable classification shown before any import occurs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recommendation_id: str
    transformation: str
    sources: list[str]
    importability: Literal[
        "importable", "needs_configuration", "unsupported", "rejected"
    ]
    reason: str
    operation: dict[str, Any] | None = None
    resulting_outputs: list[str] = Field(default_factory=list)
    dynamic_outputs: bool = False
    review_required: bool = False


def _json_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def read_json_object(path: str | Path, *, max_bytes: int) -> dict[str, Any]:
    """Read a bounded JSON object while rejecting duplicate keys and constants."""
    source = Path(path).expanduser().resolve()
    if not source.is_file() or source.stat().st_size > max_bytes:
        raise ValueError(f"file must exist and be no larger than {max_bytes} bytes")
    try:
        payload = json.loads(
            source.read_text(encoding="utf-8"),
            object_pairs_hook=_json_no_duplicates,
            parse_constant=lambda token: (_ for _ in ()).throw(
                ValueError(f"invalid JSON constant {token}")
            ),
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON file {source}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("JSON artifact root must be an object")
    return payload


def load_recommendation_inputs(
    recommendation_path: str | Path, evidence_path: str | Path
) -> tuple[FeatureRecommendationArtifact, AnalysisBundle, dict[str, Any]]:
    """Validate recommendation integrity and its exact source AnalysisBundle."""
    artifact_raw = read_json_object(
        recommendation_path, max_bytes=MAX_RECOMMENDATION_BYTES
    )
    try:
        artifact = FeatureRecommendationArtifact.model_validate_json(
            json.dumps(artifact_raw, ensure_ascii=False, allow_nan=False)
        )
    except Exception as exc:
        raise ValueError(f"invalid recommendation artifact schema: {exc}") from exc
    if not verify_artifact_identity(artifact):
        raise ValueError("recommendation artifact integrity hash does not match")
    recommendation_ids = [
        item.recommendation_id
        for item in [*artifact.recommendations, *artifact.rejected_candidates]
    ]
    if len(recommendation_ids) != len(set(recommendation_ids)):
        raise ValueError(
            "recommendation artifact contains duplicate recommendation IDs"
        )

    evidence_raw = read_json_object(evidence_path, max_bytes=MAX_EVIDENCE_BYTES)
    try:
        bundle = AnalysisBundle.model_validate_json(
            json.dumps(evidence_raw, ensure_ascii=False, allow_nan=False)
        )
    except Exception as exc:
        raise ValueError(f"invalid source EDA evidence schema: {exc}") from exc
    canonical = json.dumps(
        bundle.model_dump(mode="json"),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    evidence_identity = hashlib.sha256(canonical).hexdigest()
    if evidence_identity != artifact.source_analysis_identity:
        raise ValueError("source EDA evidence identity does not match recommendation")
    if bundle.dataset_hash != artifact.dataset_fingerprint:
        raise ValueError("source EDA dataset fingerprint does not match recommendation")
    return artifact, bundle, evidence_raw


_SIMPLE_TRANSFORMS: dict[str, tuple[str, str]] = {
    "log1p": ("log1p", "fixed"),
    "signed_log1p": ("signed_log1p", "fixed"),
    "standard_scaling": ("standard_scale", "fixed"),
    "robust_scaling": ("robust_scale", "fixed"),
    "missingness_indicator": ("missing_indicator", "missing"),
    "frequency_encoding": ("frequency", "fixed"),
    "rare_category_grouping": ("rare_group", "min_frequency"),
    "one_hot_encoding": ("one_hot", "max_categories"),
    "bounded_hashing_encoding": ("hashing", "hashing"),
    "winsorization_candidate": ("quantile_clip", "quantiles"),
    "bounded_quantile_binning": ("quantile_bins", "n_bins"),
    "datetime_components": ("datetime_parts", "datetime"),
    "cyclical_month_encoding": ("datetime_parts", "cyclical_month"),
}


def _recorded_datetime_format(recommendation: Recommendation) -> str | None:
    prefix = "recorded parse formats: "
    for item in recommendation.compatibility:
        if item.startswith(prefix):
            values = [value.strip() for value in item[len(prefix) :].split(",")]
            values = [value for value in values if value]
            if (
                len(values) == 1
                and "ambiguous formats require" not in recommendation.compatibility
            ):
                return values[0]
    return None


def _output_base(recommendation: Recommendation, suffix: str | None = None) -> str:
    first = recommendation.output_features[0]
    if suffix is not None and first.endswith(suffix):
        return first[: -len(suffix)]
    if "[" in first and first.endswith("]"):
        return first.split("[", 1)[0]
    return first


def _source_type_is_compatible(
    transformation: str, source_type: str, *, source_is_datetime: bool
) -> bool:
    normalized = source_type.upper()
    numeric = any(
        token in normalized for token in ("INT", "FLOAT", "DOUBLE", "DECIMAL")
    )
    categorical = any(
        token in normalized for token in ("STRING", "VARCHAR", "CHAR", "ENUM", "BOOL")
    )
    if transformation in {
        "log1p",
        "signed_log1p",
        "standard_scaling",
        "robust_scaling",
        "winsorization_candidate",
        "bounded_quantile_binning",
    }:
        return numeric
    if transformation in {
        "rare_category_grouping",
        "one_hot_encoding",
        "frequency_encoding",
        "bounded_hashing_encoding",
    }:
        return categorical
    if transformation in {"datetime_components", "cyclical_month_encoding"}:
        return source_is_datetime or categorical
    return True


def _operation_output_width(operation: TransformOperation) -> int:
    if operation.type == "one_hot":
        return int(operation.params.get("max_categories", 100))
    if operation.type == "hashing":
        return int(operation.params.get("n_features", 1))
    if operation.type == "datetime_parts":
        return len(operation.params.get("parts", []))
    return 1


def _build_operation(
    recommendation: Recommendation,
    *,
    parameters: Mapping[str, Any],
    source_is_datetime: bool,
) -> tuple[TransformOperation | None, list[str], bool, str]:
    mapping = _SIMPLE_TRANSFORMS.get(recommendation.transformation)
    if mapping is None:
        return None, [], False, "no equivalent executable TransformOperation exists"
    operation_type, parameter_kind = mapping
    operation_id = "rec_" + recommendation.recommendation_id.removeprefix("FR-")
    params: dict[str, Any] = {}
    output: str | None = None
    dynamic = False

    if parameter_kind == "fixed":
        if parameters:
            return None, [], False, "this transformation has no configurable parameters"
        output = recommendation.output_features[0]
        outputs = [output]
    elif parameter_kind == "missing":
        if parameters:
            return None, [], False, "missingness indicator does not accept overrides"
        params = {"output_name": recommendation.output_features[0]}
        outputs = [recommendation.output_features[0]]
    elif parameter_kind == "min_frequency":
        if set(parameters) != {"min_frequency"}:
            return None, [], False, "requires exactly min_frequency configuration"
        params = dict(parameters)
        output = recommendation.output_features[0]
        outputs = [output]
    elif parameter_kind == "max_categories":
        if set(parameters) != {"max_categories"}:
            return (
                None,
                [],
                False,
                "requires max_categories; outputs are learned on training rows",
            )
        params = {"max_categories": parameters["max_categories"], "sparse": True}
        output = _output_base(recommendation, "[0]")
        outputs = []
        dynamic = True
    elif parameter_kind == "hashing":
        if set(parameters) != {"n_features", "seed"}:
            return None, [], False, "requires n_features and deterministic seed"
        params = dict(parameters)
        output = _output_base(recommendation, "__hash_000")
        count = parameters.get("n_features")
        if (
            isinstance(count, bool)
            or not isinstance(count, int)
            or not 1 <= count <= 10_000
        ):
            return None, [], False, "n_features must be an integer from 1 to 10000"
        outputs = [f"{output}__hash_{index:04d}" for index in range(count)]
    elif parameter_kind == "quantiles":
        if set(parameters) != {"lower_quantile", "upper_quantile"}:
            return (
                None,
                [],
                False,
                "requires explicit lower_quantile and upper_quantile",
            )
        params = dict(parameters)
        output = recommendation.output_features[0]
        outputs = [output]
    elif parameter_kind == "n_bins":
        if set(parameters) != {"n_bins"}:
            return None, [], False, "requires an explicit n_bins parameter"
        params = dict(parameters)
        output = recommendation.output_features[0]
        outputs = [output]
    elif parameter_kind in {"datetime", "cyclical_month"}:
        allowed = {"format", "timezone", "invalid_policy"}
        if set(parameters) - allowed:
            return (
                None,
                [],
                False,
                f"unsupported datetime parameters: {sorted(set(parameters) - allowed)}",
            )
        if not source_is_datetime and parameters.get("format") is None:
            recovered = _recorded_datetime_format(recommendation)
            if recovered is None:
                return (
                    None,
                    [],
                    False,
                    "string datetime needs an explicit recorded format or "
                    "user parameter",
                )
            params["format"] = recovered
        params.update(parameters)
        if parameter_kind == "datetime":
            parts = ["year", "month", "day_of_week"]
            output = _output_base(recommendation, "__year")
        else:
            parts = ["month_sin", "month_cos"]
            output = _output_base(recommendation, "__month_sin")
        params["parts"] = parts
        outputs = [f"{output}__{part}" for part in parts]
    else:  # pragma: no cover - mapping table is exhaustive
        return None, [], False, "unsupported recommendation mapping"

    try:
        operation = TransformOperation(
            operation_id=operation_id,
            type=operation_type,  # type: ignore[arg-type]
            sources=recommendation.source_columns,
            output=output,
            params=params,
            recommendation_id=recommendation.recommendation_id,
        )
    except Exception as exc:
        return None, [], dynamic, f"invalid executable parameters: {exc}"
    return operation, outputs, dynamic, "equivalent existing transformation"


def review_recommendations(
    artifact: FeatureRecommendationArtifact,
    evidence: Mapping[str, Any],
    *,
    plan: PlanDocument,
    schema_types: Mapping[str, str],
    parameters_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[RecommendationReview]:
    """Classify recommendations without importing or changing a plan."""
    if not verify_artifact_identity(artifact):
        raise ValueError("recommendation artifact integrity hash does not match")
    if artifact.dataset_fingerprint != plan.dataset.fingerprint:
        raise ValueError("recommendation dataset fingerprint does not match plan")
    if artifact.schema_fingerprint != plan.dataset.schema_fingerprint:
        raise ValueError("recommendation schema fingerprint does not match plan")
    if artifact.provenance.get("validation_or_test_accessed") is not False:
        raise ValueError("recommendation provenance does not prove held-out isolation")
    if artifact.provenance.get("models_trained") is not False:
        raise ValueError("recommendation artifact must remain advisory")
    parameters = parameters_by_id or {}
    known_ids = {
        item.recommendation_id
        for item in [*artifact.recommendations, *artifact.rejected_candidates]
    }
    if set(parameters) - known_ids:
        raise ValueError("parameters supplied for unknown recommendation IDs")

    bundle = AnalysisBundle.model_validate(evidence)
    bundle_payload = json.dumps(
        bundle.model_dump(mode="json"),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if hashlib.sha256(bundle_payload).hexdigest() != artifact.source_analysis_identity:
        raise ValueError("source EDA evidence identity does not match recommendation")
    if bundle.dataset_hash != artifact.dataset_fingerprint:
        raise ValueError("source EDA dataset fingerprint does not match recommendation")
    analyzers = {result.analyzer: result for result in bundle.results}
    reviews: list[RecommendationReview] = []
    excluded_by_config: set[str] = set()
    targets: set[str] = set()
    included_by_config: list[set[str]] = []
    for config in plan.configurations.values():
        targets.add(config.problem.target)
        if config.model.name != "dummy":
            included_by_config.append(set(config.preprocessing.included_columns))
            excluded_by_config.update(
                item.name for item in config.preprocessing.excluded_columns
            )
            if config.feature_engineering is not None:
                engineering = FeatureEngineeringConfig.model_validate(
                    config.feature_engineering
                )
                excluded_by_config.update(engineering.transformations.excluded_columns)

    for recommendation in [*artifact.recommendations, *artifact.rejected_candidates]:
        if recommendation.status.value == "rejected":
            reviews.append(
                RecommendationReview(
                    recommendation_id=recommendation.recommendation_id,
                    transformation=recommendation.transformation,
                    sources=recommendation.source_columns,
                    importability="rejected",
                    reason=recommendation.rejection_reason
                    or "discovery rejected this candidate",
                    review_required=True,
                )
            )
            continue
        missing_refs = [
            reference
            for reference in recommendation.evidence_references
            if not _evidence_reference_exists(reference, evidence, analyzers)
        ]
        if not recommendation.evidence_references or missing_refs:
            reason = (
                "recommendation has no evidence references"
                if not recommendation.evidence_references
                else f"source evidence references are missing: {missing_refs}"
            )
            reviews.append(
                RecommendationReview(
                    recommendation_id=recommendation.recommendation_id,
                    transformation=recommendation.transformation,
                    sources=recommendation.source_columns,
                    importability="rejected",
                    reason=reason,
                    review_required=True,
                )
            )
            continue
        source_set = set(recommendation.source_columns)
        status: Literal["importable", "needs_configuration", "unsupported", "rejected"]
        if not source_set <= set(plan.dataset.columns):
            missing = sorted(source_set - set(plan.dataset.columns))
            reason = f"source columns are absent from registered dataset: {missing}"
            status = "rejected"
        elif source_set & targets:
            reason = "target columns cannot be imported as predictors"
            status = "rejected"
        elif source_set & excluded_by_config:
            excluded = sorted(source_set & excluded_by_config)
            reason = f"source columns are excluded by the plan: {excluded}"
            status = "rejected"
        elif not included_by_config or any(
            not source_set <= included for included in included_by_config
        ):
            reason = (
                "source columns are not included predictors in every model candidate"
            )
            status = "rejected"
        else:
            op: TransformOperation | None
            outputs: list[str]
            dynamic: bool
            source_is_datetime = all(
                "TIMESTAMP" in schema_types.get(source, "").upper()
                or "DATETIME" in schema_types.get(source, "").upper()
                or "DATE" == schema_types.get(source, "").upper()
                for source in recommendation.source_columns
            )
            incompatible = any(
                not _source_type_is_compatible(
                    recommendation.transformation,
                    schema_types.get(source, ""),
                    source_is_datetime=(
                        "TIMESTAMP" in schema_types.get(source, "").upper()
                        or "DATETIME" in schema_types.get(source, "").upper()
                        or schema_types.get(source, "").upper() == "DATE"
                    ),
                )
                for source in recommendation.source_columns
            )
            if incompatible:
                op, outputs, dynamic = None, [], False
                reason = "source dtype is incompatible with the proposed transformation"
                status = "rejected"
            else:
                op, outputs, dynamic, reason = _build_operation(
                    recommendation,
                    parameters=parameters.get(recommendation.recommendation_id, {}),
                    source_is_datetime=source_is_datetime,
                )
                status = (
                    "unsupported"
                    if op is None
                    and recommendation.transformation not in _SIMPLE_TRANSFORMS
                    else "needs_configuration"
                    if op is None
                    else "importable"
                )
            reviews.append(
                RecommendationReview(
                    recommendation_id=recommendation.recommendation_id,
                    transformation=recommendation.transformation,
                    sources=recommendation.source_columns,
                    importability=status,
                    reason=reason,
                    operation=op.model_dump(mode="json") if op is not None else None,
                    resulting_outputs=outputs,
                    dynamic_outputs=dynamic,
                    review_required=(
                        recommendation.approval_required
                        or recommendation.leakage_risk.value != "none_identified"
                    ),
                )
            )
            continue
        reviews.append(
            RecommendationReview(
                recommendation_id=recommendation.recommendation_id,
                transformation=recommendation.transformation,
                sources=recommendation.source_columns,
                importability=status,
                reason=reason,
                review_required=True,
            )
        )
    return reviews


def _evidence_reference_exists(
    reference: str,
    evidence: Mapping[str, Any],
    analyzers: Mapping[str, Any],
) -> bool:
    if reference.startswith("classification:"):
        parts = reference.split(":")
        classifications = evidence.get("classifications", {})
        return (
            len(parts) >= 2
            and isinstance(classifications, Mapping)
            and parts[1] in classifications
        )
    if reference == "eda:correlation:associations":
        return "correlation" in analyzers or "associations" in analyzers
    if reference.startswith("eda:leakage:finding:"):
        try:
            index = int(reference.rsplit(":", 1)[1])
        except ValueError:
            return False
        result = analyzers.get("leakage")
        return result is not None and 0 <= index < len(result.findings)
    if reference.startswith("eda:"):
        parts = reference.split(":", 2)
        if len(parts) != 3 or parts[1] not in analyzers:
            return False
        result = analyzers[parts[1]]
        return parts[2] in result.columns
    return False


def import_recommendations(
    plan: PlanDocument,
    artifact: FeatureRecommendationArtifact,
    *,
    selection: list[str],
    reviews: list[RecommendationReview],
    parameters_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    actor: str = "user",
) -> tuple[PlanDocument, dict[str, Any]]:
    """Build a new pending plan with only explicitly selected valid operations."""
    if not selection:
        raise ValueError("select at least one recommendation explicitly")
    if len(selection) != len(set(selection)):
        raise ValueError("recommendation selection contains duplicate IDs")
    if (
        plan.dataset.fingerprint != artifact.dataset_fingerprint
        or plan.dataset.schema_fingerprint != artifact.schema_fingerprint
    ):
        raise ValueError("recommendation dataset/schema identity does not match plan")
    if not verify_artifact_identity(artifact):
        raise ValueError("recommendation artifact integrity hash does not match")
    review_by_id = {item.recommendation_id: item for item in reviews}
    unknown = sorted(set(selection) - set(review_by_id))
    if unknown:
        raise ValueError(f"unknown recommendation IDs: {unknown}")
    unusable = {
        item.recommendation_id: f"{item.importability}: {item.reason}"
        for item in (review_by_id[identity] for identity in selection)
        if item.importability != "importable" or item.operation is None
    }
    if unusable:
        raise ValueError(f"selected recommendations are not importable: {unusable}")

    selected = [review_by_id[identity] for identity in selection]
    imported_ops = [
        TransformOperation.model_validate(item.operation) for item in selected
    ]
    recommendations_by_id = {
        item.recommendation_id: item
        for item in [*artifact.recommendations, *artifact.rejected_candidates]
    }
    for review, operation in zip(selected, imported_ops, strict=True):
        recommendation = recommendations_by_id.get(review.recommendation_id)
        if (
            recommendation is None
            or operation.recommendation_id != review.recommendation_id
            or operation.sources != recommendation.source_columns
        ):
            raise ValueError(
                "reviewed operation does not match its source recommendation"
            )
    all_non_dummy = [
        (name, config)
        for name, config in plan.configurations.items()
        if name != "dummy"
    ]
    if not all_non_dummy:
        raise ValueError("plan has no non-dummy candidate for feature engineering")
    existing_configs = [
        (
            FeatureEngineeringConfig.model_validate(config.feature_engineering)
            if config.feature_engineering is not None
            else None
        )
        for _, config in all_non_dummy
    ]
    if any(item != existing_configs[0] for item in existing_configs[1:]):
        raise ValueError(
            "non-dummy candidates have conflicting feature engineering configuration"
        )
    base = existing_configs[0]
    old_spec = (
        base.transformations if base is not None else TransformSpec(operations=[])
    )
    existing_ops = list(old_spec.operations)
    existing_ids = {operation.operation_id for operation in existing_ops}
    existing_source_types: dict[tuple[str, str], str] = {}
    for operation in existing_ops:
        key = (operation.sources[0], operation.type)
        existing_source_types[key] = json.dumps(operation.params, sort_keys=True)
    for operation in imported_ops:
        if operation.operation_id in existing_ids:
            raise ValueError(f"operation ID already exists: {operation.operation_id}")
        key = (operation.sources[0], operation.type)
        if key in existing_source_types:
            raise ValueError(
                f"conflicting operation for source/type {key}; review or edit "
                "the plan explicitly"
            )
        existing_ids.add(operation.operation_id)
        existing_source_types[key] = json.dumps(operation.params, sort_keys=True)

    added_width = sum(
        recommendations_by_id[item.recommendation_id].dimensionality
        for item in selected
    )
    if (
        sum(_operation_output_width(item) for item in existing_ops) + added_width
        > old_spec.max_output_features
    ):
        raise ValueError(
            "selected recommendations exceed the approved transformation "
            "feature-width cap"
        )
    estimated_memory = sum(
        recommendations_by_id[item.recommendation_id].estimated_memory_bytes
        for item in selected
    )
    budget = all_non_dummy[0][1].budget
    if estimated_memory > int(budget.memory_gb * 1024**3 * 0.1):
        raise ValueError(
            "selected recommendations exceed the conservative 10% memory "
            "admission estimate"
        )

    selection_config: ExplicitFeatureSelection | None
    if base is not None and base.selection is not None:
        dynamic_ids = [
            item.recommendation_id for item in selected if item.dynamic_outputs
        ]
        if dynamic_ids:
            raise ValueError(
                "import conflicts with the existing explicit selected-output schema; "
                f"dynamic outputs need a deliberate selection edit: {dynamic_ids}"
            )
        retained = list(base.selection.retained_features)
        for item in selected:
            assert item.operation is not None
            for output_name in item.resulting_outputs:
                if output_name not in retained:
                    retained.append(output_name)
        selection_config = ExplicitFeatureSelection(
            mode="explicit", retained_features=retained
        )
    else:
        selection_config = base.selection if base is not None else None

    new_spec = old_spec.model_copy(
        update={"operations": [*existing_ops, *imported_ops]}
    )
    prior_provenance = (
        base.provenance if base is not None else FeatureEngineeringProvenance()
    )
    recommendation_ids = list(prior_provenance.recommendation_ids)
    evidence_references = dict(prior_provenance.recommendation_evidence_references)
    for recommendation_id in selection:
        if recommendation_id not in recommendation_ids:
            recommendation_ids.append(recommendation_id)
        evidence_references[recommendation_id] = list(
            recommendations_by_id[recommendation_id].evidence_references
        )
    provenance = prior_provenance.model_copy(
        update={
            "discovery_artifact_hash": artifact.artifact_identity,
            "recommendation_ids": recommendation_ids,
            "recommendation_evidence_references": evidence_references,
            "manual_modifications": [
                *prior_provenance.manual_modifications,
                *[
                    f"{identity}: user-supplied import parameters"
                    for identity in selection
                    if parameters_by_id and parameters_by_id.get(identity)
                ],
            ],
        }
    )
    feature_config = FeatureEngineeringConfig(
        transformations=new_spec,
        selection=selection_config,
        provenance=provenance,
    )

    configs = dict(plan.configurations)
    override_items = [
        item
        for item in plan.overrides
        if not item.field.endswith(".feature_engineering")
    ]
    reason = (
        "User explicitly imported selected advisory recommendations into a "
        "pending draft"
    )
    for model_name, config in all_non_dummy:
        raw = config.model_dump(mode="json")
        raw["feature_engineering"] = feature_config.model_dump(mode="json")
        configs[model_name] = ExperimentConfig.model_validate(raw)
        suggested = plan.suggested_configurations[model_name]
        previous_config = (
            FeatureEngineeringConfig.model_validate(suggested.feature_engineering)
            if suggested.feature_engineering is not None
            else None
        )
        previous = (
            previous_config.model_dump(mode="json")
            if previous_config is not None
            else None
        )
        replacement = feature_config.model_dump(mode="json")
        if previous != replacement:
            override_items.append(
                PlanOverride(
                    field=f"configurations.{model_name}.feature_engineering",
                    previous_value=previous,
                    new_value=replacement,
                    actor=actor,
                    reason=reason,
                )
            )

    operations_by_id = [operation.model_dump(mode="json") for operation in imported_ops]
    result = {
        "schema_version": 1,
        "source_plan_identity": plan_identity(plan),
        "draft_plan_identity": None,
        "approval_status": "pending",
        "recommendation_artifact_identity": artifact.artifact_identity,
        "source_analysis_identity": artifact.source_analysis_identity,
        "selected_recommendation_ids": list(selection),
        "imported_operations": operations_by_id,
        "reviews": [item.model_dump(mode="json") for item in reviews],
    }
    draft = plan.model_copy(
        update={
            "configurations": configs,
            "overrides": override_items,
            "approval": PlanApproval(),
        }
    )
    draft = PlanDocument.model_validate(
        draft.model_dump(mode="python")
    ).validate_consistency()
    result["draft_plan_identity"] = plan_identity(draft)
    return draft, result


def publish_pending_plan(plan: PlanDocument, destination: str | Path) -> Path:
    """Publish a YAML plan atomically without replacing an existing file."""
    output = Path(destination).expanduser().resolve()
    if output.exists():
        raise ValueError(f"plan output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="glassbox-rec-plan-", dir=output.parent
    ) as temp_dir:
        staged = Path(temp_dir) / output.name
        from glassbox.plans.schema import save_plan

        save_plan(plan, staged)
        try:
            publish_file_no_replace(staged, output)
        except FileExistsError as exc:
            raise ValueError(f"plan output already exists: {output}") from exc
    return output
