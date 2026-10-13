from __future__ import annotations

import json

import numpy as np
import pytest
from scipy import sparse
from sklearn.linear_model import LogisticRegression

from glassbox.core.budget import ResourceBudget
from glassbox.features import (
    SelectionConfig,
    load_selection_artifact,
    select_features,
    verify_selection_artifact,
)
from glassbox.ledger import InMemoryLedgerStore, Ledger

DATASET = "a" * 64
STATE = "b" * 64


def _case(
    matrix: np.ndarray[object, object] | sparse.csr_matrix,
    *,
    config: SelectionConfig | None = None,
    ledger: Ledger | None = None,
    **kwargs: object,
):
    names = [f"f{i}" for i in range(matrix.shape[1])]
    lineage = [
        {
            "output_name": name,
            "source_columns": [name],
            "operation_id": "identity",
            "transformation": "identity",
            "parameters": {},
            "fitted_state_identity": STATE,
            "recommendation_id": None,
            "source_leakage_warnings": [],
            "source_excluded": False,
            "output_dtype": "float64",
        }
        for name in names
    ]
    return select_features(
        matrix,
        kwargs.pop("y_train"),
        feature_names=names,
        lineage=lineage,
        dataset_fingerprint=DATASET,
        transformation_state_identity=STATE,
        partition_identity="split-identity-1",
        target_column="target",
        problem_type="binary_classification",
        config=config,
        resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        ledger=ledger,
        **kwargs,
    )


def test_variance_redundancy_univariate_and_artifact_are_explainable() -> None:
    rng = np.random.default_rng(43)
    x = rng.normal(size=800)
    y = (x > 0).astype(int)
    noise = rng.normal(size=800)
    matrix = np.column_stack(
        [np.ones(800), np.r_[np.ones(799), 0.0], x, x.copy(), noise]
    )
    store = InMemoryLedgerStore()
    ledger = Ledger(store, "selection-fixture")
    artifact = _case(
        matrix,
        y_train=y,
        ledger=ledger,
        config=SelectionConfig(binary_prevalence_threshold=0.002),
    )
    by_name = {item.feature_name: item for item in artifact.feature_results}
    assert by_name["f0"].recommendation == "remove"
    assert by_name["f1"].recommendation == "review"
    assert by_name["f2"].univariate_score > by_name["f4"].univariate_score
    assert artifact.redundancy_groups
    assert artifact.partition_identity == "split-identity-1"
    assert verify_selection_artifact(artifact)
    assert len(ledger.query(stage="feature_selection")) == matrix.shape[1]
    assert all(entry.evidence["advisory_only"] for entry in ledger.query())
    assert any(
        entry.evidence["redundant_with"]
        for entry in ledger.query(stage="feature_selection")
    )


def test_sparse_input_and_deterministic_content_identity() -> None:
    rng = np.random.default_rng(12)
    matrix = sparse.csr_matrix(rng.integers(0, 2, size=(250, 8)))
    labels = np.asarray(matrix[:, 0].toarray()).reshape(-1)
    config = SelectionConfig(max_samples=100, random_seed=99, max_pairs=12)
    first = _case(matrix, y_train=labels, config=config)
    second = _case(matrix, y_train=labels, config=config)
    assert first.artifact_identity == second.artifact_identity
    assert first.sampled is True
    assert first.resource_estimates["matrix_sparse"] is True
    assert first.resource_estimates["evaluated_pairs"] == 12


def test_lineage_leakage_and_exclusion_cannot_be_overridden_by_score() -> None:
    x = np.arange(20, dtype=float)
    matrix = np.column_stack([x, x])
    y = (x > 9).astype(int)
    names = ["leak", "excluded"]
    lineage = [
        {
            "output_name": "leak",
            "source_columns": ["post_outcome"],
            "transformation": "identity",
            "source_leakage_warnings": ["semantic_post_outcome"],
            "source_excluded": False,
        },
        {
            "output_name": "excluded",
            "source_columns": ["excluded_source"],
            "transformation": "identity",
            "source_leakage_warnings": [],
            "source_excluded": True,
        },
    ]
    artifact = select_features(
        matrix,
        y,
        feature_names=names,
        lineage=lineage,
        dataset_fingerprint=DATASET,
        transformation_state_identity=STATE,
        partition_identity="split-id",
        target_column="label",
        problem_type="binary_classification",
        resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    result = {item.feature_name: item for item in artifact.feature_results}
    assert result["leak"].recommendation == "review"
    assert result["leak"].leakage_warnings == ["semantic_post_outcome"]
    assert result["excluded"].recommendation == "review"
    assert result["excluded"].univariate_score is None
    with pytest.raises(ValueError, match="target-derived"):
        select_features(
            matrix[:, :1],
            y,
            feature_names=["target_signal"],
            lineage=[{"output_name": "target_signal", "source_columns": ["label"]}],
            dataset_fingerprint=DATASET,
            transformation_state_identity=STATE,
            partition_identity="split-id",
            target_column="label",
            problem_type="binary_classification",
            resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )


def test_non_finite_policy_and_schema_validation() -> None:
    matrix = np.asarray([[0.0, np.nan], [1.0, 2.0], [0.0, 3.0]])
    labels = np.asarray([0, 1, 0])
    with pytest.raises(ValueError, match="non-finite"):
        _case(matrix, y_train=labels)
    filled = _case(
        matrix,
        y_train=labels,
        config=SelectionConfig(non_finite_policy="zero"),
    )
    assert filled.rows_evaluated == 3
    with pytest.raises(ValueError, match="lineage"):
        select_features(
            np.ones((3, 1)),
            labels,
            feature_names=["duplicate"],
            lineage=[],
            dataset_fingerprint=DATASET,
            transformation_state_identity=STATE,
            partition_identity="split-id",
            target_column="label",
            problem_type="binary_classification",
            resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )


def test_permutation_is_opt_in_and_labeled_validation_diagnostic() -> None:
    rng = np.random.default_rng(7)
    train_x = rng.normal(size=(300, 3))
    train_y = (train_x[:, 0] > 0).astype(int)
    estimator = LogisticRegression(random_state=1).fit(train_x, train_y)
    valid_x = rng.normal(size=(80, 3))
    valid_y = (valid_x[:, 0] > 0).astype(int)
    artifact = _case(
        train_x,
        y_train=train_y,
        config=SelectionConfig(
            enable_permutation_importance=True,
            importance_partition="validation",
            importance_metric="accuracy",
            importance_max_features=1,
            importance_repeats=2,
        ),
        fitted_estimator=estimator,
        X_validation=valid_x,
        y_validation=valid_y,
    )
    assert artifact.diagnostics[0].partition == "validation"
    assert artifact.diagnostics[0].automatic_selection_input is False
    assert artifact.diagnostics[0].repetitions == 2
    baseline_artifact = _case(train_x, y_train=train_y)
    assert [
        (item.feature_name, item.recommendation, item.univariate_score)
        for item in artifact.feature_results
    ] == [
        (item.feature_name, item.recommendation, item.univariate_score)
        for item in baseline_artifact.feature_results
    ]
    string_train_y = np.where(train_y == 1, "paid", "loss")
    string_model = LogisticRegression(random_state=1).fit(train_x, string_train_y)
    string_valid_y = np.where(valid_y == 1, "paid", "loss")
    average_precision = _case(
        train_x,
        y_train=string_train_y,
        config=SelectionConfig(
            enable_permutation_importance=True,
            importance_partition="validation",
            importance_metric="average_precision",
            positive_class="paid",
            importance_max_features=1,
            importance_repeats=1,
        ),
        fitted_estimator=string_model,
        X_validation=valid_x,
        y_validation=string_valid_y,
    )
    assert average_precision.diagnostics[0].status == "completed"
    assert average_precision.diagnostics[0].metric == "average_precision"


def test_multiclass_and_regression_association_methods() -> None:
    rng = np.random.default_rng(19)
    values = rng.normal(size=360)
    classes = np.where(values < -0.4, "low", np.where(values > 0.4, "high", "mid"))
    multiclass = select_features(
        np.column_stack([values, rng.normal(size=360)]),
        classes,
        feature_names=["x", "noise"],
        lineage=[
            {"output_name": name, "source_columns": [name]} for name in ["x", "noise"]
        ],
        dataset_fingerprint=DATASET,
        transformation_state_identity=STATE,
        partition_identity="multiclass-train",
        target_column="label",
        problem_type="multiclass_classification",
        config=SelectionConfig(univariate_method="f_score"),
        resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    assert multiclass.feature_results[0].univariate_score is not None
    numeric_target = 4 * values + rng.normal(0, 0.1, 360)
    regression = select_features(
        np.column_stack([values, rng.normal(size=360)]),
        numeric_target,
        feature_names=["x", "noise"],
        lineage=[
            {"output_name": name, "source_columns": [name]} for name in ["x", "noise"]
        ],
        dataset_fingerprint=DATASET,
        transformation_state_identity=STATE,
        partition_identity="regression-train",
        target_column="target",
        problem_type="regression",
        config=SelectionConfig(univariate_method="f_regression"),
        resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    assert (
        regression.feature_results[0].univariate_score
        > regression.feature_results[1].univariate_score
    )
    assert regression.problem_type == "regression"


def test_selection_config_is_strict_and_artifact_tampering_is_detected() -> None:
    with pytest.raises(ValueError):
        SelectionConfig.model_validate({"schema_version": 1, "unknown": True})
    with pytest.raises(ValueError):
        SelectionConfig(variance_threshold=float("nan"))
    values = np.arange(30, dtype=float).reshape(-1, 1)
    artifact = _case(values, y_train=np.repeat([0, 1], 15))
    changed = artifact.model_copy(
        update={"rows_available": artifact.rows_available + 1}
    )
    assert not verify_selection_artifact(changed)
    document = artifact.model_dump(mode="json")
    document["rows_available"] += 1
    with pytest.raises(ValueError, match="integrity"):
        load_selection_artifact(json.dumps(document))
    unknown = artifact.feature_results[0].model_dump(mode="json")
    unknown["unreviewed_action"] = "drop"
    with pytest.raises(ValueError):
        type(artifact.feature_results[0]).model_validate(unknown)
