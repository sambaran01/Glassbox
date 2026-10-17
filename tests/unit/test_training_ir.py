"""Tests for the data-only IR compiled from approved execution plans."""

from __future__ import annotations

import json

import pytest

from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec, ProblemTask
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec
from glassbox.plans.schema import (
    PlanDataset,
    PlanDecision,
    PlanDocument,
    approve_plan,
    plan_identity,
)


def _approved_plan() -> PlanDocument:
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
            excluded_columns=[ExcludedColumn(name="leaky", reason="reviewed")],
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
    baseline_preprocessing = config.preprocessing.model_copy(
        update={
            "included_columns": [],
            "excluded_columns": [
                ExcludedColumn(name="x", reason="baseline"),
                ExcludedColumn(name="leaky", reason="baseline"),
            ],
            "numeric_columns": [],
            "feature_use_reason": "Dummy estimator ignores predictor feature values",
        }
    )
    baseline = config.model_copy(
        update={
            "model": ModelSpec(name="dummy", params={"task": "binary_classification"}),
            "preprocessing": baseline_preprocessing,
        }
    )
    draft = PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference="registered-dataset",
            fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
            columns=["x", "leaky", "y"],
        ),
        configurations={"dummy": baseline, "logistic": config},
        suggested_configurations={"dummy": baseline, "logistic": config},
        decisions=[
            PlanDecision(
                decision_id="decision-1",
                ledger_run_id="run-1",
                ledger_sequence=1,
                evidence_reference="eda.column.x",
                action="include numeric feature",
                explanation="The approved profile classifies x as numeric.",
                evidence_summary={"source_dtype": "DOUBLE"},
                confidence=0.9,
                alternatives=["exclude feature"],
            )
        ],
    ).validate_consistency()
    return approve_plan(draft)


def _approved_plan_for_task(task: ProblemTask) -> PlanDocument:
    plan = _approved_plan()
    metric = "mae" if task == "regression" else "f1_macro"
    direction = "minimize" if task == "regression" else "maximize"
    classes = [] if task == "regression" else ["a", "b", "c"]
    configurations: dict[str, ExperimentConfig] = {}
    for name, config in plan.configurations.items():
        problem = ProblemSpec(
            target="y",
            task=task,
            classes=classes,
            positive_class=None,
            primary_metric=metric,
            metric_direction=direction,
            n_target_rows_dropped=0,
        )
        model = config.model.model_copy(update={"params": {"task": task}})
        configurations[name] = config.model_copy(
            update={"problem": problem, "primary_metric": metric, "model": model}
        )
    draft = plan.model_copy(
        update={
            "configurations": configurations,
            "suggested_configurations": configurations,
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    return approve_plan(draft)


def test_ir_is_deterministic_and_preserves_approved_execution_choices() -> None:
    plan = _approved_plan()
    first = compile_training_ir(plan, "logistic")
    second = compile_training_ir(plan, "logistic")

    assert first.canonical_bytes() == second.canonical_bytes()
    assert first.identity == second.identity
    assert first.plan_identity == plan.approval.executable_hash
    assert first.approval_identity == plan.approval.approval_identity
    assert first.dataset.columns == ("x", "leaky", "y")
    assert first.target == "y"
    assert first.task == "binary_classification"
    assert [(item.name, item.reason) for item in first.approved_exclusions] == [
        ("leaky", "reviewed")
    ]
    assert first.model.name == "logistic"
    assert first.evaluation.recorded_metric_names == (
        "accuracy",
        "confusion_matrix",
        "precision",
        "recall",
        "f1",
        "roc_auc",
        "average_precision",
        "log_loss",
        "threshold",
    )
    assert "source/training.py" in first.artifact_outputs
    assert "model/model.joblib" in first.artifact_outputs
    assert "scikit-learn" in first.runtime_dependencies
    assert "experiment.ipynb" not in first.artifact_outputs
    payload = json.loads(first.canonical_json())
    assert payload["execution_config"]["problem"]["target"] == "y"


def test_ir_rejects_unapproved_or_stale_plan() -> None:
    approved = _approved_plan()
    draft = approved.model_copy(
        update={"approval": approved.approval.model_copy(update={"status": "pending"})}
    )
    with pytest.raises(ValueError, match="approval is pending"):
        compile_training_ir(draft, "logistic")

    approved = _approved_plan()
    config = approved.configurations["logistic"].model_copy(update={"seed": 99})
    stale = approved.model_copy(
        update={"configurations": {**approved.configurations, "logistic": config}}
    )
    with pytest.raises(ValueError, match="approval is stale"):
        compile_training_ir(stale, "logistic")


def test_ir_rejects_a_model_not_present_in_the_approved_plan() -> None:
    with pytest.raises(ValueError, match="not present in the approved plan"):
        compile_training_ir(_approved_plan(), "random_forest")


def test_ir_binds_review_evidence_without_changing_executable_plan_identity() -> None:
    plan = _approved_plan()
    decision = plan.decisions[0].model_copy(
        update={"explanation": "Updated recorded explanation."}
    )
    changed_evidence = plan.model_copy(update={"decisions": [decision]})

    assert plan_identity(plan) == plan_identity(changed_evidence)
    assert (
        compile_training_ir(plan, "logistic").identity
        != compile_training_ir(changed_evidence, "logistic").identity
    )


def test_ir_keeps_hostile_column_names_as_json_data() -> None:
    hostile_name = "__import__('pathlib').Path('should-not-run')"
    # The IR serializes approved identifiers as data; it never evaluates them.
    plan = _approved_plan()
    config = plan.configurations["logistic"]
    preprocessing = config.preprocessing.model_copy(
        update={
            "included_columns": [hostile_name],
            "numeric_columns": [hostile_name],
        }
    )
    modified = config.model_copy(update={"preprocessing": preprocessing})
    baseline = plan.configurations["dummy"]
    baseline_preprocessing = baseline.preprocessing.model_copy(
        update={
            "excluded_columns": [
                *baseline.preprocessing.excluded_columns,
                ExcludedColumn(name=hostile_name, reason="baseline"),
            ]
        }
    )
    modified_baseline = baseline.model_copy(
        update={"preprocessing": baseline_preprocessing}
    )
    draft = plan.model_copy(
        update={
            "dataset": plan.dataset.model_copy(
                update={"columns": [*plan.dataset.columns, hostile_name]}
            ),
            "configurations": {
                "dummy": modified_baseline,
                "logistic": modified,
            },
            "suggested_configurations": {
                "dummy": modified_baseline,
                "logistic": modified,
            },
            "approval": plan.approval.model_copy(update={"status": "pending"}),
        }
    ).validate_consistency()
    approved = approve_plan(draft)

    ir = compile_training_ir(approved, "logistic")
    decoded = json.loads(ir.canonical_json())
    assert hostile_name in decoded["preprocessing"]["included_columns"]
    assert "should-not-run" in decoded["preprocessing"]["included_columns"][0]


def test_ir_rechecks_nested_configuration_before_serializing() -> None:
    ir = compile_training_ir(_approved_plan(), "logistic")
    ir.execution_config.model.params["unexpected"] = "changed after approval"

    with pytest.raises(ValueError, match="configuration hash does not match"):
        ir.canonical_json()


@pytest.mark.parametrize(
    ("task", "expected_metrics"),
    [
        (
            "regression",
            ("mae", "mse", "rmse", "r2", "mape"),
        ),
        (
            "multiclass_classification",
            (
                "accuracy",
                "confusion_matrix",
                "f1_macro",
                "f1_weighted",
                "roc_auc_ovr",
                "log_loss",
            ),
        ),
    ],
)
def test_ir_exposes_task_appropriate_evaluation_metrics(
    task: ProblemTask, expected_metrics: tuple[str, ...]
) -> None:
    ir = compile_training_ir(_approved_plan_for_task(task), "logistic")

    assert ir.task == task
    assert ir.evaluation.recorded_metric_names == expected_metrics
