"""Train-only fit/transform tests for the explicit M3 transformation engine."""

import copy

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from scipy import sparse

from glassbox.core.budget import ResourceBudget
from glassbox.features import FeaturePipeline, TransformOperation, TransformSpec


def budget(memory_gb: float = 2) -> ResourceBudget:
    return ResourceBudget(memory_gb=memory_gb, threads=1, time_minutes=5)


def operation(kind: str, source: str, **params: object) -> TransformOperation:
    return TransformOperation(
        operation_id=f"op_{kind}",
        type=kind,  # type: ignore[arg-type]
        sources=[source],
        params=params,
    )


def test_numeric_fit_uses_training_only_and_state_replays() -> None:
    spec = TransformSpec(
        operations=[
            operation("standard_scale", "x"),
            operation("quantile_clip", "x", lower_quantile=0.25, upper_quantile=0.75),
            operation("missing_indicator", "x"),
        ]
    )
    train = pd.DataFrame({"x": [1.0, 2.0, 3.0, np.nan]})
    test = pd.DataFrame({"x": [1000.0, np.nan]})
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(train)
    before = pipeline.state_document()
    first = pipeline.transform(test)
    second = pipeline.transform(test)
    assert isinstance(first, pd.DataFrame)
    pd.testing.assert_frame_equal(first, second)
    assert first.iloc[0, 0] > 100
    assert first.iloc[0, 1] == pytest.approx(2.5)
    assert first.iloc[1, 2] == 1
    assert pipeline.state_document() == before
    restored = FeaturePipeline.from_state_document(before, resource_budget=budget())
    pd.testing.assert_frame_equal(first, restored.transform(test))


def test_categorical_unknowns_sparse_order_and_stable_names() -> None:
    spec = TransformSpec(
        operations=[
            operation("frequency", "kind"),
            operation("one_hot", "kind", max_categories=5, sparse=True),
        ]
    )
    train = pd.DataFrame({"kind": ["b", "a", None, "b"]})
    heldout = pd.DataFrame({"kind": ["new", "a", None]})
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(train)
    matrix = pipeline.transform(heldout)
    assert sparse.isspmatrix_csr(matrix)
    assert matrix.shape == (3, 4)
    assert matrix[0, 0] == 0
    assert matrix[1, 0] == pytest.approx(0.25)
    assert pipeline.output_names[0] == "kind__frequency"


def test_missing_token_does_not_collide_with_user_category() -> None:
    value = "__GLASSBOX_MISSING__"
    spec = TransformSpec(operations=[operation("one_hot", "kind", max_categories=5)])
    frame = pd.DataFrame({"kind": [value, None]})
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(frame)
    result = pipeline.transform(frame)
    assert sparse.isspmatrix_csr(result)
    assert result.shape[1] == 2
    assert result[0].nnz == 1 and result[1].nnz == 1
    assert (result[0] != result[1]).nnz == 2


def test_hashing_is_stable_and_datetime_parts_are_bounded() -> None:
    spec = TransformSpec(
        operations=[
            operation("hashing", "category", n_features=8, seed=3),
            operation(
                "datetime_parts",
                "date",
                parts=["month", "month_sin", "weekend"],
                format="%Y-%m-%d",
                timezone="utc",
            ),
        ]
    )
    frame = pd.DataFrame({"category": ["alpha", "beta"], "date": ["2024-02-29", "bad"]})
    fitted = FeaturePipeline(spec, resource_budget=budget()).fit(frame.iloc[:1])
    first = fitted.transform(frame)
    second = fitted.transform(frame)
    assert sparse.isspmatrix_csr(first)
    np.testing.assert_allclose(first.toarray(), second.toarray(), equal_nan=True)
    assert first.shape == (2, 11)
    assert not np.isfinite(first.toarray()).all()  # invalid date remains null/NaN


def test_rejects_target_excluded_sources_and_domain_errors() -> None:
    with pytest.raises(ValueError, match="target column"):
        FeaturePipeline(
            TransformSpec(operations=[operation("log1p", "y")], target="y"),
            resource_budget=budget(),
        ).fit(pd.DataFrame({"y": [1.0]}))
    excluded = FeaturePipeline(
        TransformSpec(operations=[operation("log1p", "x")], excluded_columns=["x"]),
        resource_budget=budget(),
    )
    with pytest.raises(ValueError, match="excluded"):
        excluded.fit(pd.DataFrame({"x": [1.0]}))
    with pytest.raises(ValueError, match="non-negative"):
        FeaturePipeline(
            TransformSpec(operations=[operation("log1p", "x")]),
            resource_budget=budget(),
        ).fit(pd.DataFrame({"x": [-1.0]}))


def test_specs_reject_unknown_parameters_and_duplicate_ids() -> None:
    with pytest.raises(ValidationError, match="unknown parameters"):
        operation("standard_scale", "x", magic=1)
    op = operation("log1p", "x")
    with pytest.raises(ValidationError, match="duplicate operation_id"):
        TransformSpec(operations=[op, op])


def test_pipeline_isolates_mutable_nested_spec_parameters() -> None:
    spec = TransformSpec(
        operations=[operation("one_hot", "kind", max_categories=3, sparse=False)]
    )
    pipeline = FeaturePipeline(spec, resource_budget=budget())
    spec.operations[0].params["max_categories"] = 1
    pipeline.spec.operations[0].params["max_categories"] = 1
    pipeline.fit(pd.DataFrame({"kind": ["a", "b"]}))
    result = pipeline.transform(pd.DataFrame({"kind": ["b"]}))
    assert isinstance(result, pd.DataFrame)
    assert result.shape == (1, 2)


def test_quantile_transforms_learn_thresholds_from_train_only() -> None:
    spec = TransformSpec(
        operations=[
            operation("quantile_clip", "x", lower_quantile=0.25, upper_quantile=0.75),
            operation("quantile_bins", "x", n_bins=4),
        ]
    )
    train = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0]})
    validation = pd.DataFrame({"x": [10000.0]})
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(train)
    result = pipeline.transform(validation)
    assert result.iloc[0, 0] == pytest.approx(3.25)
    assert result.iloc[0, 1] == 3


def test_fixed_bins_and_ordinal_have_explicit_unknown_rules() -> None:
    spec = TransformSpec(
        operations=[
            operation("fixed_bins", "x", edges=[0.0, 1.0, 2.0], out_of_range="extend"),
            operation("ordinal", "grade", categories=["low", "medium", "high"]),
        ]
    )
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(
        pd.DataFrame({"x": [0.5, 1.5], "grade": ["low", "high"]})
    )
    result = pipeline.transform(
        pd.DataFrame({"x": [-1.0, 3.0], "grade": ["other", "medium"]})
    )
    assert result.iloc[:, 0].tolist() == [-1.0, 2.0]
    assert result.iloc[:, 1].tolist() == [-1.0, 1.0]


def test_lineage_inherits_leakage_and_refit_is_rejected() -> None:
    spec = TransformSpec(
        operations=[operation("signed_log1p", "amount")],
        known_leakage={"amount": ["semantic_post_outcome_warning"]},
    )
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(
        pd.DataFrame({"amount": [-1.0, 0.0, 2.0]})
    )
    assert pipeline.lineage[0]["source_leakage_warnings"] == [
        "semantic_post_outcome_warning"
    ]
    assert pipeline.lineage[0]["fitted_state_identity"] == pipeline.state_identity
    with pytest.raises(RuntimeError, match="already fitted"):
        pipeline.fit(pd.DataFrame({"amount": [1.0]}))


def test_state_tampering_and_resource_caps_are_rejected() -> None:
    spec = TransformSpec(operations=[operation("one_hot", "x", max_categories=20)])
    pipeline = FeaturePipeline(spec, resource_budget=budget()).fit(
        pd.DataFrame({"x": [f"c{i}" for i in range(10)]})
    )
    changed = copy.deepcopy(pipeline.state_document())
    changed["output_names"][0] = "tampered"
    with pytest.raises(ValueError, match="integrity"):
        FeaturePipeline.from_state_document(changed, resource_budget=budget())
    limited = TransformSpec(
        operations=[operation("hashing", "x", n_features=4)],
        max_output_features=2,
    )
    with pytest.raises(ValueError, match="output width"):
        FeaturePipeline(limited, resource_budget=budget()).fit(
            pd.DataFrame({"x": ["a", "b"]})
        )


def test_transform_before_fit_and_all_null_numeric() -> None:
    pipeline = FeaturePipeline(
        TransformSpec(operations=[operation("standard_scale", "x")]),
        resource_budget=budget(),
    )
    frame = pd.DataFrame({"x": [None, None]})
    with pytest.raises(RuntimeError, match="fit"):
        pipeline.transform(frame)
    fitted = pipeline.fit(frame)
    result = fitted.transform(frame)
    assert result.isna().all().all()
