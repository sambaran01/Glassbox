"""Strict safe-YAML and hash-bound plan approval tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.eda.models import (
    AnalysisBundle,
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
)
from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
from glassbox.features.discovery import discover_features
from glassbox.features.execution import (
    FeatureEngineeringConfig,
    validate_feature_engineering_config,
)
from glassbox.features.specs import TransformOperation, TransformSpec
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.incremental_config import IncrementalTrainingConfig
from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.training_mode import resolve_training_mode
from glassbox.plans import (
    MAX_PLAN_BYTES,
    PlanDataset,
    PlanDocument,
    apply_plan_override,
    approve_plan,
    parse_plan,
    plan_identity,
    validate_approved_plan,
    validate_executable_compatibility,
)
from glassbox.plans.recommendations import (
    import_recommendations,
    load_recommendation_inputs,
    publish_pending_plan,
    review_recommendations,
)
from glassbox.profiling.models import ColumnClassification, ColumnRole


def _plan() -> PlanDocument:
    config = ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=ProblemSpec(
            target="y",
            task="binary_classification",
            classes=["no", "yes"],
            positive_class="yes",
            primary_metric="roc_auc",
            metric_direction="maximize",
            n_target_rows_dropped=0,
        ),
        split=SplitSpec(seed=7),
        preprocessing=PreprocessingSpec(
            model_family="linear",
            included_columns=["x"],
            excluded_columns=[],
            numeric_columns=["x"],
            boolean_columns=[],
            categorical_low_columns=[],
            categorical_high_columns=[],
            datetime_columns=[],
            gbdt_categorical_columns=[],
            target="y",
            numeric_impute_strategy="median",
            scale_numeric=True,
            log_transform_numeric=False,
            min_frequency=10,
            frequency_smoothing=1.0,
            missing_indicator_columns=[],
            nan_policy="impute_and_indicate",
            low_cardinality_max=30,
            gbdt_category_max_levels=5000,
        ),
        training_mode="IN_MEMORY",
        sample_rows=60,
        sample_seed=7,
        model=ModelSpec(name="logistic", params={"task": "binary_classification"}),
        search=SearchSpec(seed=7),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=10),
        seed=7,
        primary_metric="roc_auc",
    )
    dummy_preprocessing = config.preprocessing.model_copy(
        update={
            "included_columns": [],
            "excluded_columns": [ExcludedColumn(name="x", reason="baseline")],
            "numeric_columns": [],
            "feature_use_reason": "Dummy estimator ignores predictor feature values",
        }
    )
    dummy_config = config.model_copy(
        update={
            "model": ModelSpec(name="dummy", params={"task": "binary_classification"}),
            "preprocessing": dummy_preprocessing,
        }
    )
    return PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference="a" * 12,
            fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
            columns=["x", "y"],
        ),
        configurations={"dummy": dummy_config, "logistic": config},
        suggested_configurations={"dummy": dummy_config, "logistic": config},
    ).validate_consistency()


def test_ooc_search_approval_binds_search_space_and_tie_policy() -> None:
    source = _plan().configurations["logistic"]
    raw = source.model_dump(mode="json")
    raw.update(
        {
            "training_mode": "OUT_OF_CORE",
            "preprocessing": {
                **raw["preprocessing"],
                "training_mode": "OUT_OF_CORE",
                "numeric_impute_strategy": "mean",
                "nan_policy": "impute_and_indicate",
            },
            "model": {
                **raw["model"],
                "name": "sgd_classifier",
                "params": {
                    "loss": "log_loss",
                    "task": "binary_classification",
                },
            },
            "search": {
                **raw["search"],
                "strategy": "successive_halving",
                "out_of_core_parameter_space": "sgd_v1",
                "tie_break_policy": "candidate_id_lexicographic",
            },
            "incremental_training": IncrementalTrainingConfig().model_dump(mode="json"),
        }
    )
    config = ExperimentConfig.model_validate(raw)
    plan = PlanDocument(
        schema_version=1,
        dataset=_plan().dataset,
        configurations={"sgd_classifier": config},
        suggested_configurations={"sgd_classifier": config},
    ).validate_consistency()
    approved = approve_plan(plan)
    assert validate_approved_plan(approved) == plan_identity(plan)

    changed_config = config.model_copy(
        update={
            "search": config.search.model_copy(
                update={"out_of_core_parameter_space": "lightgbm_v1"}
            )
        }
    )
    changed = approved.model_copy(
        update={"configurations": {"sgd_classifier": changed_config}}
    )
    with pytest.raises(ValueError, match="approval is stale"):
        validate_approved_plan(changed)

    with pytest.raises(ValueError, match="requires the approved parameter space"):
        ExperimentConfig.model_validate(
            {
                **raw,
                "search": {
                    **raw["search"],
                    "out_of_core_parameter_space": "lightgbm_v1",
                },
            }
        )


def test_preset_provenance_is_approval_bound_and_legacy_hash_is_unchanged() -> None:
    plan = _plan()
    config = plan.configurations["logistic"]
    assert (
        config.config_hash
        == config.model_copy(update={"preset_provenance": None}).config_hash
    )

    provenance = {
        "preset_id": "fast-classification",
        "schema_version": 1,
        "content_sha256": "c" * 64,
        "resolved_values": {"seed": 42},
        "explicit_overrides": {},
    }
    bound_config = config.model_copy(update={"preset_provenance": provenance})
    bound = plan.model_copy(
        update={
            "configurations": {
                "dummy": plan.configurations["dummy"],
                "logistic": bound_config,
            },
            "suggested_configurations": {
                "dummy": plan.suggested_configurations["dummy"],
                "logistic": bound_config,
            },
        }
    ).validate_consistency()
    approved = approve_plan(bound)
    changed_config = bound_config.model_copy(
        update={
            "preset_provenance": {
                **provenance,
                "content_sha256": "d" * 64,
            }
        }
    )
    mutated = approved.model_copy(
        update={
            "configurations": {**approved.configurations, "logistic": changed_config}
        }
    )
    with pytest.raises(ValueError, match="approval is stale"):
        validate_approved_plan(mutated)


def _recommendation_inputs(tmp_path: Path) -> tuple[PlanDocument, Path, Path, object]:
    plan = _plan()
    bundle = AnalysisBundle(
        dataset_hash=plan.dataset.fingerprint,
        config_hash="c" * 64,
        results=[
            AnalysisResult(
                analyzer="numerical",
                version="1",
                status=AnalysisStatus.SUCCESS,
                mode=AnalysisMode.EXACT,
                columns={"x": {"skewness": 0.2, "null_pct": 0.0}},
            )
        ],
    )
    classification = ColumnClassification(
        name="x",
        role=ColumnRole.NUMERICAL,
        confidence=0.9,
        reasons=["fixture"],
        evidence={"dtype": "DOUBLE"},
    )
    target = ColumnClassification(
        name="y",
        role=ColumnRole.TARGET,
        confidence=1.0,
        reasons=["fixture target"],
        evidence={"dtype": "VARCHAR"},
    )
    evidence = {
        **bundle.model_dump(mode="json"),
        "schema_fingerprint": plan.dataset.schema_fingerprint,
        "target": "y",
        "dataset_profile": {"rows": 100, "columns": 2},
        "classifications": {
            "x": classification.model_dump(mode="json"),
            "y": target.model_dump(mode="json"),
        },
        "ledger": [],
    }
    artifact = discover_features(
        evidence,
        dataset_fingerprint=plan.dataset.fingerprint,
        schema_fingerprint=plan.dataset.schema_fingerprint,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=5),
    )
    evidence_path = tmp_path / "evidence.json"
    artifact_path = tmp_path / "recommendations.json"
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    artifact_path.write_text(artifact.model_dump_json(), encoding="utf-8")
    return plan, artifact_path, evidence_path, artifact


def _rehash_recommendation_artifact(artifact: object) -> object:
    from glassbox.features.models import FeatureRecommendationArtifact

    assert isinstance(artifact, FeatureRecommendationArtifact)
    payload = artifact.model_dump(mode="json")
    payload.pop("artifact_identity")
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return artifact.model_copy(
        update={"artifact_identity": hashlib.sha256(canonical).hexdigest()}
    )


def test_plan_round_trip_identity_and_approval() -> None:
    plan = _plan()
    restored = parse_plan(
        __import__("yaml").safe_dump(plan.model_dump(mode="json"), sort_keys=True)
    )
    assert plan_identity(restored) == plan_identity(plan)
    with pytest.raises(ValueError, match="pending"):
        validate_approved_plan(plan)
    approved = approve_plan(plan)
    assert validate_approved_plan(approved) == plan_identity(plan)


def test_feature_engineering_configuration_is_approval_bound() -> None:
    plan = _plan()
    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="scale_x",
                    type="standard_scale",
                    sources=["x"],
                )
            ],
            target="y",
            dataset_fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
        )
    )
    enabled = apply_plan_override(
        plan,
        field="configurations.logistic.feature_engineering",
        new_value=feature_config.model_dump(mode="json"),
        reason="Approve the reviewed explicit feature program",
    )
    approved = approve_plan(enabled)
    assert validate_approved_plan(approved) == plan_identity(enabled)

    config = enabled.configurations["logistic"]
    changed_transform = config.model_copy(
        update={
            "feature_engineering": {
                **feature_config.model_dump(mode="json"),
                "transformations": {
                    **feature_config.transformations.model_dump(mode="json"),
                    "operations": [
                        {
                            "operation_id": "scale_x",
                            "type": "robust_scale",
                            "sources": ["x"],
                        }
                    ],
                },
            }
        }
    )
    stale = approved.model_copy(
        update={
            "configurations": {**approved.configurations, "logistic": changed_transform}
        }
    )
    with pytest.raises(ValueError, match="stale"):
        validate_approved_plan(stale)


def test_cleaning_configuration_is_approval_bound() -> None:
    plan = _plan()
    cleaning = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="x", kind="numeric", imputation="numeric_median"
            )
        ]
    )
    cleaning_only = apply_plan_override(
        plan,
        field="configurations.logistic.cleaning",
        new_value=cleaning.model_dump(mode="json"),
        reason="Impute missing numeric values from training rows only",
    )
    cleaning_approved = approve_plan(cleaning_only)
    assert validate_approved_plan(cleaning_approved) == plan_identity(cleaning_only)

    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="scale_x",
                    type="standard_scale",
                    sources=["x"],
                )
            ],
            target="y",
        )
    )
    plan = apply_plan_override(
        plan,
        field="configurations.logistic.feature_engineering",
        new_value=feature_config.model_dump(mode="json"),
        reason="Enable the reviewed feature adapter for cleaning",
    )
    plan = apply_plan_override(
        plan,
        field="configurations.logistic.cleaning",
        new_value=cleaning.model_dump(mode="json"),
        reason="Fit the approved imputation policy on train only",
    )
    approved = approve_plan(plan)
    changed = approved.configurations["logistic"].model_copy(
        update={
            "cleaning": CleaningConfig(
                columns=[
                    ColumnCleaningPolicy(
                        column="x",
                        kind="numeric",
                        imputation="numeric_constant",
                        value=0.0,
                    )
                ]
            ).model_dump(mode="json")
        }
    )
    stale = approved.model_copy(
        update={"configurations": {**approved.configurations, "logistic": changed}}
    )
    with pytest.raises(ValueError, match="stale"):
        validate_approved_plan(stale)


def test_selected_output_schema_edit_invalidates_approved_plan() -> None:
    from glassbox.features.execution import ExplicitFeatureSelection

    plan = _plan()
    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="scale_x",
                    type="standard_scale",
                    sources=["x"],
                )
            ],
            target="y",
        ),
        selection=ExplicitFeatureSelection(
            mode="explicit", retained_features=["x__standard_scale"]
        ),
    )
    plan = apply_plan_override(
        plan,
        field="configurations.logistic.feature_engineering",
        new_value=feature_config.model_dump(mode="json"),
        reason="Approve the exact selected transformed schema",
    )
    approved = approve_plan(plan)
    edited_feature_config = feature_config.model_copy(
        update={
            "selection": ExplicitFeatureSelection(
                mode="explicit", retained_features=["x__other"]
            )
        }
    )
    edited_config = approved.configurations["logistic"].model_copy(
        update={"feature_engineering": edited_feature_config.model_dump(mode="json")}
    )
    stale = approved.model_copy(
        update={
            "configurations": {
                **approved.configurations,
                "logistic": edited_config,
            }
        }
    )
    with pytest.raises(ValueError, match="stale"):
        validate_approved_plan(stale)


@pytest.mark.parametrize(
    ("feature_config", "message"),
    [
        (
            {
                "schema_version": 1,
                "transformations": {
                    "schema_version": 1,
                    "operations": [
                        {"operation_id": "bad", "type": "no_such_op", "sources": ["x"]}
                    ],
                },
            },
            "type|invalid",
        ),
        (
            {
                "schema_version": 1,
                "transformations": {
                    "schema_version": 1,
                    "operations": [
                        {
                            "operation_id": "target",
                            "type": "standard_scale",
                            "sources": ["y"],
                        }
                    ],
                },
            },
            "target-derived",
        ),
    ],
)
def test_plan_rejects_invalid_feature_engineering(feature_config, message) -> None:
    plan = _plan()
    with pytest.raises(ValueError, match=message):
        apply_plan_override(
            plan,
            field="configurations.logistic.feature_engineering",
            new_value=feature_config,
            reason="Test invalid feature configuration",
        )


def test_feature_engineering_rejects_sparse_hist_gradient_boosting_input() -> None:
    feature_config = {
        "schema_version": 1,
        "transformations": {
            "schema_version": 1,
            "operations": [
                {"operation_id": "region", "type": "one_hot", "sources": ["x"]}
            ],
        },
    }
    with pytest.raises(ValueError, match="HistGradientBoosting does not accept sparse"):
        validate_feature_engineering_config(
            feature_config,
            target="y",
            included_columns=["x"],
            excluded_columns=[],
            dataset_fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
            model_name="hist_gradient_boosting",
        )


@pytest.mark.parametrize(
    "edit",
    [
        lambda config: config.model_copy(update={"seed": 11}),
        lambda config: config.model_copy(
            update={"budget": config.budget.model_copy(update={"memory_gb": 3})}
        ),
        lambda config: config.model_copy(
            update={"split": config.split.model_copy(update={"strategy": "random"})}
        ),
        lambda config: config.model_copy(
            update={"search": config.search.model_copy(update={"max_rounds": 2})}
        ),
        lambda config: config.model_copy(
            update={
                "preprocessing": config.preprocessing.model_copy(
                    update={
                        "excluded_columns": [ExcludedColumn(name="x", reason="review")],
                        "included_columns": [],
                    }
                )
            }
        ),
    ],
)
def test_execution_edits_invalidate_approval(edit) -> None:
    approved = approve_plan(_plan())
    config = edit(approved.configurations["logistic"])
    edited = approved.model_copy(update={"configurations": {"logistic": config}})
    with pytest.raises(ValueError, match="stale"):
        validate_approved_plan(edited)


@pytest.mark.parametrize(
    "text, message",
    [
        ("schema_version: 1\nschema_version: 1\n", "duplicate key"),
        (
            "schema_version: !!python/object/apply:os.system ['whoami']",
            "invalid safe YAML",
        ),
        ("schema_version: 1\ndataset: &d {}\ncopy: *d\n", "aliases"),
        ("schema_version: 1\nunknown: true\n", "unknown fields"),
    ],
)
def test_unsafe_ambiguous_and_unknown_yaml_is_rejected(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_plan(text)


@pytest.mark.parametrize(
    "text, message",
    [
        ("schema_version: 99\n", "schema_version"),
        ("schema_version: 1\n", "dataset"),
    ],
)
def test_unknown_version_and_missing_fields_are_rejected(
    text: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        parse_plan(text)


def test_oversized_plan_is_rejected() -> None:
    with pytest.raises(ValueError, match="byte limit"):
        parse_plan(" " * (MAX_PLAN_BYTES + 1))


def test_changed_dataset_identity_invalidates_approval() -> None:
    approved = approve_plan(_plan())
    changed_dataset = approved.dataset.model_copy(update={"fingerprint": "f" * 64})
    changed = approved.model_copy(update={"dataset": changed_dataset})
    with pytest.raises(ValueError, match="stale"):
        validate_approved_plan(changed)


def test_nonfinite_values_and_target_predictor_are_rejected() -> None:
    raw = _plan().model_dump(mode="json")
    raw["configurations"]["logistic"]["budget"]["time_minutes"] = float("nan")
    with pytest.raises(ValueError, match="finite|non-finite"):
        parse_plan(json.dumps(raw))
    invalid = _plan().model_dump(mode="json")
    invalid["configurations"]["logistic"]["preprocessing"]["included_columns"] = ["y"]
    with pytest.raises(ValueError, match="target cannot"):
        parse_plan(json.dumps(invalid))


def test_typed_overrides_are_recorded_and_reapproval_is_required() -> None:
    plan = _plan()
    edited = apply_plan_override(
        plan,
        field="split.strategy",
        new_value="random",
        reason="Random splitting is required for this reviewed fixture.",
    )
    assert all(
        config.split.strategy == "random" for config in edited.configurations.values()
    )
    assert edited.approval.status == "pending"
    assert all(item.previous_value == "stratified" for item in edited.overrides)
    assert all(item.new_value == "random" for item in edited.overrides)
    approved = approve_plan(edited)
    assert validate_approved_plan(approved) == plan_identity(edited)


def test_shared_split_override_and_candidate_compatibility() -> None:
    plan = _plan()
    one_candidate_changed = apply_plan_override(
        plan,
        field="configurations.logistic.split.strategy",
        new_value="random",
        reason="Fixture mismatch before applying the shared split decision.",
    )
    with pytest.raises(ValueError, match="shared execution field 'split'"):
        validate_executable_compatibility(one_candidate_changed)
    with pytest.raises(ValueError, match="shared execution field 'split'"):
        approve_plan(one_candidate_changed)

    shared = apply_plan_override(
        one_candidate_changed,
        field="split.strategy",
        new_value="random",
        reason="Use one reviewed split strategy for every candidate.",
    )
    assert all(
        config.split.strategy == "random" for config in shared.configurations.values()
    )
    assert {override.field for override in shared.overrides} == {
        "configurations.dummy.split.strategy",
        "configurations.logistic.split.strategy",
    }
    assert validate_executable_compatibility(shared) is None


def test_overrides_reject_unknown_columns_and_incompatible_values() -> None:
    with pytest.raises(ValueError, match="unknown dataset columns"):
        apply_plan_override(
            _plan(),
            field="configurations.logistic.preprocessing.included_columns",
            new_value=["absent"],
            reason="test",
        )
    with pytest.raises(ValueError, match="does not exist"):
        apply_plan_override(
            _plan(),
            field="configurations.logistic.preprocessing.encoding",
            new_value="target",
            reason="test",
        )


def test_candidate_selection_override_keeps_dummy_and_requires_reapproval() -> None:
    plan = _plan()
    with pytest.raises(ValueError, match="dummy baseline"):
        apply_plan_override(
            plan,
            field="configurations.candidate_models",
            new_value=[],
            reason="test",
        )


def test_recommendation_import_is_explicit_pending_and_deterministic(
    tmp_path: Path,
) -> None:
    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    loaded, _bundle, evidence = load_recommendation_inputs(artifact_path, evidence_path)
    assert loaded.artifact_identity == artifact.artifact_identity
    reviews = review_recommendations(
        loaded,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    recommended = next(
        item
        for item in loaded.recommendations
        if item.transformation == "standard_scaling"
    )
    review = next(
        item
        for item in reviews
        if item.recommendation_id == recommended.recommendation_id
    )
    assert review.importability == "importable"

    draft, summary = import_recommendations(
        plan,
        loaded,
        selection=[review.recommendation_id],
        reviews=reviews,
    )
    repeated, repeated_summary = import_recommendations(
        plan,
        loaded,
        selection=[review.recommendation_id],
        reviews=reviews,
    )
    assert plan.configurations["logistic"].feature_engineering is None
    assert plan.approval.status == "pending"
    assert draft.approval.status == "pending"
    assert plan_identity(draft) == plan_identity(repeated)
    assert summary["imported_operations"] == repeated_summary["imported_operations"]
    feature_config = draft.configurations["logistic"].feature_engineering
    assert feature_config is not None
    assert feature_config["provenance"]["recommendation_ids"] == [
        review.recommendation_id
    ]

    approved = approve_plan(draft)
    validate_approved_plan(approved)
    changed = approved.model_copy(
        update={
            "configurations": {
                **approved.configurations,
                "logistic": approved.configurations["logistic"].model_copy(
                    update={
                        "feature_engineering": {
                            **feature_config,
                            "transformations": {
                                **feature_config["transformations"],
                                "operations": [
                                    {
                                        **feature_config["transformations"][
                                            "operations"
                                        ][0],
                                        "type": "robust_scale",
                                    }
                                ],
                            },
                        }
                    }
                ),
            }
        }
    )
    with pytest.raises(ValueError, match="approval"):
        validate_approved_plan(changed)


def test_recommendation_import_rejects_tampering_and_empty_selection(
    tmp_path: Path,
) -> None:
    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    raw = json.loads(artifact_path.read_text(encoding="utf-8"))
    raw["rows"] += 1
    artifact_path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="integrity hash"):
        load_recommendation_inputs(artifact_path, evidence_path)

    with pytest.raises(ValueError, match="select at least one"):
        import_recommendations(plan, artifact, selection=[], reviews=[])


def test_recommendation_import_rejects_excluded_and_incompatible_sources(
    tmp_path: Path,
) -> None:
    from glassbox.modeling.preprocessing.spec import ExcludedColumn

    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    _, _bundle, evidence = load_recommendation_inputs(artifact_path, evidence_path)
    configs = dict(plan.configurations)
    logistic = configs["logistic"]
    preprocessing = logistic.preprocessing.model_copy(
        update={
            "included_columns": [],
            "numeric_columns": [],
            "excluded_columns": [ExcludedColumn(name="x", reason="reviewed exclusion")],
        }
    )
    configs["logistic"] = logistic.model_copy(update={"preprocessing": preprocessing})
    excluded_plan = plan.model_copy(update={"configurations": configs})
    reviews = review_recommendations(
        artifact,
        evidence,
        plan=excluded_plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    scaling = next(
        item for item in reviews if item.transformation == "standard_scaling"
    )
    assert scaling.importability == "rejected"
    assert "excluded" in scaling.reason or "included predictors" in scaling.reason

    incompatible = review_recommendations(
        artifact,
        evidence,
        plan=plan,
        schema_types={"x": "VARCHAR", "y": "VARCHAR"},
    )
    scaling = next(
        item for item in incompatible if item.transformation == "standard_scaling"
    )
    assert scaling.importability == "rejected"
    assert "dtype" in scaling.reason


def test_recommendation_review_keeps_unsupported_and_rejects_bad_provenance(
    tmp_path: Path,
) -> None:
    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    _, _bundle, evidence = load_recommendation_inputs(artifact_path, evidence_path)
    recommendation = artifact.recommendations[0]

    unsupported_recommendation = recommendation.model_copy(
        update={"transformation": "numeric_product_interaction"}
    )
    unsupported_artifact = _rehash_recommendation_artifact(
        artifact.model_copy(update={"recommendations": [unsupported_recommendation]})
    )
    unsupported_reviews = review_recommendations(
        unsupported_artifact,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    assert unsupported_reviews[0].importability == "unsupported"
    assert "no equivalent" in unsupported_reviews[0].reason

    missing_reference_recommendation = recommendation.model_copy(
        update={"evidence_references": ["eda:numerical:not_a_column"]}
    )
    missing_reference_artifact = _rehash_recommendation_artifact(
        artifact.model_copy(
            update={"recommendations": [missing_reference_recommendation]}
        )
    )
    missing_reference_reviews = review_recommendations(
        missing_reference_artifact,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    assert missing_reference_reviews[0].importability == "rejected"
    assert "evidence references are missing" in missing_reference_reviews[0].reason

    target_recommendation = recommendation.model_copy(update={"source_columns": ["y"]})
    target_artifact = _rehash_recommendation_artifact(
        artifact.model_copy(update={"recommendations": [target_recommendation]})
    )
    target_reviews = review_recommendations(
        target_artifact,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    assert target_reviews[0].importability == "rejected"
    assert "target" in target_reviews[0].reason


def test_recommendation_import_conflict_and_atomic_publish_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    _, _bundle, evidence = load_recommendation_inputs(artifact_path, evidence_path)
    reviews = review_recommendations(
        artifact,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    scaling = next(
        item for item in reviews if item.transformation == "standard_scaling"
    )
    existing = FeatureEngineeringConfig(
        transformations=TransformSpec(
            operations=[
                TransformOperation(
                    operation_id="already_scale_x",
                    type="standard_scale",
                    sources=["x"],
                )
            ]
        )
    )
    configs = dict(plan.configurations)
    configs["logistic"] = configs["logistic"].model_copy(
        update={"feature_engineering": existing.model_dump(mode="json")}
    )
    conflict_plan = plan.model_copy(update={"configurations": configs})
    with pytest.raises(ValueError, match="conflicting operation"):
        import_recommendations(
            conflict_plan,
            artifact,
            selection=[scaling.recommendation_id],
            reviews=reviews,
        )

    def fail_publish(_source: Path, _target: Path) -> None:
        raise OSError("injected atomic publication failure")

    monkeypatch.setattr(
        "glassbox.plans.recommendations.publish_file_no_replace", fail_publish
    )
    destination = tmp_path / "failed-draft.yaml"
    with pytest.raises(OSError, match="injected"):
        publish_pending_plan(plan, destination)
    assert not destination.exists()


def test_pending_recommendation_plan_publication_is_no_overwrite(
    tmp_path: Path,
) -> None:
    plan, artifact_path, evidence_path, artifact = _recommendation_inputs(tmp_path)
    _, _bundle, evidence = load_recommendation_inputs(artifact_path, evidence_path)
    reviews = review_recommendations(
        artifact,
        evidence,
        plan=plan,
        schema_types={"x": "DOUBLE", "y": "VARCHAR"},
    )
    scaling = next(
        item for item in reviews if item.transformation == "standard_scaling"
    )
    draft, _ = import_recommendations(
        plan,
        artifact,
        selection=[scaling.recommendation_id],
        reviews=reviews,
    )
    destination = tmp_path / "draft.yaml"
    publish_pending_plan(draft, destination)
    with pytest.raises(ValueError, match="already exists"):
        publish_pending_plan(draft, destination)


def test_resolved_training_mode_is_approval_bound() -> None:
    plan = _plan()
    decision = resolve_training_mode(
        requested_mode="auto",
        selected_model="logistic",
        task="binary_classification",
        dataset_identity=plan.dataset.fingerprint,
        schema_identity=plan.dataset.schema_fingerprint,
        preprocessing_identity="c" * 64,
        model_estimate_identity="f" * 64,
        split_identity="d" * 64,
        training_rows=60,
        validation_rows=20,
        tasks=("binary_classification",),
        supports_in_memory=True,
        supports_out_of_core=False,
        capability_id="e" * 64,
        estimated_in_memory_peak_bytes=100,
        estimated_out_of_core_peak_bytes=None,
        configured_budget_bytes=2 * 1024**3,
        configured_threads=1,
        configured_time_minutes=10.0,
        planning_host_available_bytes=4 * 1024**3,
        host_headroom_bytes=0,
    )
    configs = {
        name: config.model_copy(update={"training_mode_decision": decision})
        for name, config in plan.configurations.items()
    }
    proposed = plan.model_copy(
        update={
            "configurations": configs,
            "suggested_configurations": configs,
        }
    ).validate_consistency()
    approved = approve_plan(proposed, actor="test")
    changed_decision = decision.model_copy(update={"resolved_mode": "OUT_OF_CORE"})
    changed_configs = {
        name: config.model_copy(update={"training_mode_decision": changed_decision})
        for name, config in approved.configurations.items()
    }
    changed = approved.model_copy(update={"configurations": changed_configs})
    assert plan_identity(changed) != plan_identity(approved)
    with pytest.raises(ValueError, match="approval|hash"):
        validate_approved_plan(changed)
