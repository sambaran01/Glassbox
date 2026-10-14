"""Strict safe-YAML and hash-bound plan approval tests."""

from __future__ import annotations

import json

import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
from glassbox.features.execution import (
    FeatureEngineeringConfig,
    validate_feature_engineering_config,
)
from glassbox.features.specs import TransformOperation, TransformSpec
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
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
