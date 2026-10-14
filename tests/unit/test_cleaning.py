"""Train-only cleaning configuration and fitted-state regression tests."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from glassbox.features.cleaning import (
    CleaningConfig,
    CleaningPipeline,
    ColumnCleaningPolicy,
)


def test_numeric_imputation_is_train_fitted_and_replayable() -> None:
    config = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="amount", kind="numeric", imputation="numeric_median"
            ),
            ColumnCleaningPolicy(
                column="region",
                kind="categorical",
                imputation="categorical_most_frequent",
            ),
        ]
    )
    train = pd.DataFrame(
        {"amount": [1.0, None, 5.0], "region": ["west", None, "east"]},
        index=[8, 2, 11],
    )
    pipeline = CleaningPipeline(config).fit(train)
    heldout = pd.DataFrame(
        {"amount": [100_000.0, None], "region": ["validation-only", None]},
        index=[20, 7],
    )
    first = pipeline.transform(heldout)
    second = pipeline.transform(heldout)
    assert first.equals(second)
    assert first.index.tolist() == [20, 7]
    assert first["amount"].tolist() == [100_000.0, 3.0]
    assert first["region"].tolist() == ["validation-only", "east"]

    state = pipeline.state_document()
    restored = CleaningPipeline.from_state_document(json.loads(json.dumps(state)))
    assert restored.state_identity == pipeline.state_identity
    assert restored.transform(heldout).equals(first)


def test_cleaning_rejects_invalid_and_all_null_learned_statistics() -> None:
    policy = ColumnCleaningPolicy(
        column="amount", kind="numeric", imputation="numeric_mean"
    )
    with pytest.raises(ValueError, match="all-null"):
        CleaningPipeline(CleaningConfig(columns=[policy])).fit(
            pd.DataFrame({"amount": [None, None]})
        )
    with pytest.raises(ValueError, match="invalid numeric"):
        CleaningPipeline(CleaningConfig(columns=[policy])).fit(
            pd.DataFrame({"amount": ["bad", "2"]})
        )


def test_cleaning_state_corruption_is_rejected() -> None:
    pipeline = CleaningPipeline(
        CleaningConfig(
            columns=[
                ColumnCleaningPolicy(
                    column="amount",
                    kind="numeric",
                    imputation="numeric_constant",
                    value=0.0,
                )
            ]
        )
    ).fit(pd.DataFrame({"amount": [1.0, None]}))
    state = pipeline.state_document()
    state["state"]["columns"]["amount"]["imputation_value"] = 12.0
    with pytest.raises(ValueError, match="integrity"):
        CleaningPipeline.from_state_document(state)


def test_cleaning_rejects_target_and_excluded_columns() -> None:
    from glassbox.features.cleaning import validate_cleaning_config

    config = CleaningConfig(
        columns=[ColumnCleaningPolicy(column="target", kind="numeric")]
    )
    with pytest.raises(ValueError, match="target"):
        validate_cleaning_config(
            config,
            columns=["target", "excluded"],
            target="target",
            excluded_columns=["excluded"],
        )


def test_datetime_string_cleaning_requires_explicit_format() -> None:
    default = CleaningConfig(
        columns=[ColumnCleaningPolicy(column="when", kind="datetime")]
    )
    pipeline = CleaningPipeline(default).fit(pd.DataFrame({"when": ["2024-01-01"]}))
    with pytest.raises(ValueError, match="explicit datetime_format"):
        pipeline.transform(pd.DataFrame({"when": ["01/02/2024"]}))

    explicit = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="when",
                kind="datetime",
                datetime_format="%Y-%m-%d",
                invalid="as_missing",
            )
        ]
    )
    fitted = CleaningPipeline(explicit).fit(pd.DataFrame({"when": ["2024-01-01"]}))
    result = fitted.transform(pd.DataFrame({"when": ["not-a-date"]}))
    assert result["when"].isna().all()
