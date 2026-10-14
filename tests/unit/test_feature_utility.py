"""Integrity checks for feature utility comparison artifacts."""

from __future__ import annotations

import json

import pytest

from glassbox.experiments.feature_utility import verify_utility_comparison


def test_utility_comparison_integrity_detects_edits(tmp_path) -> None:
    path = tmp_path / "comparison.json"
    payload = {"schema_version": 1, "metric": "average_precision"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert verify_utility_comparison(path) == [
        "utility artifact integrity check failed"
    ]


def test_utility_comparison_rejects_invalid_json(tmp_path) -> None:
    path = tmp_path / "comparison.json"
    path.write_text("{", encoding="utf-8")
    assert verify_utility_comparison(path) == ["utility artifact is missing or invalid"]


def _approved_plan():
    from glassbox.core.budget import ResourceBudget
    from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
    from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
    from glassbox.modeling.preprocessing.spec import ExcludedColumn, PreprocessingSpec
    from glassbox.modeling.problem import ProblemSpec
    from glassbox.modeling.search import SearchSpec
    from glassbox.modeling.split import SplitSpec
    from glassbox.plans import PlanDataset, PlanDocument, approve_plan

    preprocessing = PreprocessingSpec(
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
        min_frequency=1,
        frequency_smoothing=1.0,
        missing_indicator_columns=[],
        nan_policy="impute_and_indicate",
        low_cardinality_max=30,
        gbdt_category_max_levels=100,
    )
    problem = ProblemSpec(
        target="y",
        task="binary_classification",
        classes=["no", "yes"],
        positive_class="yes",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=0,
    )
    config = ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=problem,
        split=SplitSpec(seed=13),
        preprocessing=preprocessing,
        training_mode="IN_MEMORY",
        model=ModelSpec(name="logistic", params={"task": "binary_classification"}),
        search=SearchSpec(seed=13),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=2),
        seed=13,
        primary_metric="roc_auc",
        cleaning=CleaningConfig(
            columns=[
                ColumnCleaningPolicy(
                    column="x",
                    kind="numeric",
                    imputation="numeric_median",
                )
            ]
        ).model_dump(mode="json"),
    )
    dummy = config.model_copy(
        update={
            "model": ModelSpec(name="dummy", params={"task": "binary_classification"}),
            "preprocessing": preprocessing.model_copy(
                update={
                    "included_columns": [],
                    "excluded_columns": [ExcludedColumn(name="x", reason="dummy")],
                    "numeric_columns": [],
                    "feature_use_reason": "dummy baseline",
                }
            ),
            "cleaning": None,
        }
    )
    document = PlanDocument(
        schema_version=1,
        dataset=PlanDataset(
            reference="a" * 12,
            fingerprint="a" * 64,
            schema_fingerprint="b" * 64,
            columns=["x", "y"],
        ),
        configurations={"dummy": dummy, "logistic": config},
        suggested_configurations={"dummy": dummy, "logistic": config},
    ).validate_consistency()
    return approve_plan(document)


@pytest.mark.parametrize(
    (
        "baseline_status",
        "engineered_status",
        "baseline_partition",
        "engineered_partition",
        "expected_comparable",
        "expected_delta",
    ),
    [
        ("succeeded", "succeeded", "same", "same", True, -0.2),
        ("succeeded", "succeeded", "base-split", "different-split", False, None),
        ("failed", "succeeded", None, "same", False, None),
    ],
)
def test_utility_comparison_preserves_negative_and_failure_evidence(
    tmp_path,
    monkeypatch,
    baseline_status,
    engineered_status,
    baseline_partition,
    engineered_partition,
    expected_comparable,
    expected_delta,
) -> None:
    import glassbox.experiments.feature_utility as utility

    dataset = tmp_path / "registered.parquet"
    dataset.write_bytes(b"test-fixture")
    monkeypatch.setattr(utility, "dataset_hash", lambda _path: "a" * 64)
    monkeypatch.setattr(utility, "parquet_schema", lambda _path: object())
    monkeypatch.setattr(utility, "schema_hash", lambda _schema: "b" * 64)
    partition_by_label = {
        "baseline": baseline_partition,
        "engineered": engineered_partition,
    }

    def fake_arm(config, _data, _work, *, label):
        if partition_by_label[label] is None:
            raise RuntimeError("injected arm failure")
        return {
            "status": baseline_status if label == "baseline" else engineered_status,
            "validation_metrics": {
                "roc_auc": 0.8 if label == "baseline" else 0.6,
            },
            "partition_identity": partition_by_label[label],
            "config_identity": config.config_hash,
            "manifest_verified": True,
        }

    monkeypatch.setattr(utility, "_arm", fake_arm)
    output = tmp_path / "comparison.json"
    result = utility.compare_approved_feature_utility(
        _approved_plan(), "logistic", dataset, output
    )
    assert result["comparable"] is expected_comparable
    if expected_delta is None:
        assert result["metric_difference_engineered_minus_baseline"] is None
    else:
        assert result["metric_difference_engineered_minus_baseline"] == pytest.approx(
            expected_delta
        )
    assert result["test_partition_accessed"] is False
    assert verify_utility_comparison(output) == []
    if baseline_status == "failed":
        assert result["arms"]["baseline"]["status"] == "failed"
        assert "injected arm failure" in result["arms"]["baseline"]["failure_reason"]
