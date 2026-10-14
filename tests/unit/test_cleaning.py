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
    excluded_config = CleaningConfig(
        columns=[ColumnCleaningPolicy(column="excluded", kind="numeric")]
    )
    with pytest.raises(ValueError, match="excluded"):
        validate_cleaning_config(
            excluded_config,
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


def test_explicit_offset_datetime_format_normalizes_mixed_offsets_to_utc() -> None:
    config = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="when",
                kind="datetime",
                datetime_format="%Y-%m-%dT%H:%M:%S%z",
            )
        ]
    )
    train = pd.DataFrame(
        {
            "when": [
                "2024-03-10T01:30:00-0500",
                "2024-03-10T03:30:00-0400",
                "2024-11-03T01:30:00-0400",
                "2024-11-03T01:30:00-0500",
            ]
        }
    )
    result = CleaningPipeline(config).fit(train).transform(train)
    assert str(result["when"].dtype).startswith("datetime64[")
    assert str(result["when"].dtype).endswith(", UTC]")
    assert result["when"].iloc[0] == pd.Timestamp("2024-03-10T06:30:00Z")
    assert result["when"].iloc[1] == pd.Timestamp("2024-03-10T07:30:00Z")
    assert result["when"].iloc[2] != result["when"].iloc[3]


def test_mean_mode_and_invalid_policies_use_only_training_values() -> None:
    config = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="amount",
                kind="numeric",
                imputation="numeric_mean",
                invalid="as_missing",
                infinity="as_missing",
            ),
            ColumnCleaningPolicy(
                column="region",
                kind="categorical",
                imputation="categorical_most_frequent",
            ),
            ColumnCleaningPolicy(
                column="constant",
                kind="numeric",
                imputation="numeric_constant",
                value=-7.0,
                invalid="as_missing",
                infinity="as_missing",
            ),
        ]
    )
    train = pd.DataFrame(
        {
            "amount": [1.0, "bad", 5.0, float("inf")],
            "region": ["z", "a", "z", None],
            "constant": [None, "bad", 3.0, 4.0],
        }
    )
    pipeline = CleaningPipeline(config).fit(train)
    before = pipeline.state_document()
    assert before["state"]["columns"]["amount"]["imputation_value"] == 3.0
    assert before["state"]["columns"]["region"]["imputation_value"] == "z"

    heldout = pd.DataFrame(
        {
            "amount": [1_000_000.0, "invalid", None],
            "region": ["validation-only", None, "test-only"],
            "constant": [float("inf"), None, 9.0],
        },
        index=[13, 4, 21],
    )
    result = pipeline.transform(heldout)
    assert result["amount"].tolist() == [1_000_000.0, 3.0, 3.0]
    assert result["region"].tolist() == ["validation-only", "z", "test-only"]
    assert result["constant"].tolist() == [-7.0, -7.0, 9.0]
    assert result.index.tolist() == [13, 4, 21]
    assert pipeline.state_document() == before
    restored = CleaningPipeline.from_state_document(json.loads(json.dumps(before)))
    pd.testing.assert_frame_equal(restored.transform(heldout), result)


def test_cleaning_rejects_missing_required_and_unexpected_null_values() -> None:
    policy = ColumnCleaningPolicy(
        column="x", kind="numeric", nullable=False, invalid="as_missing"
    )
    pipeline = CleaningPipeline(CleaningConfig(columns=[policy])).fit(
        pd.DataFrame({"x": [1.0, 2.0]})
    )
    with pytest.raises(ValueError, match="missing columns"):
        pipeline.transform(pd.DataFrame({"other": [1.0]}))
    with pytest.raises(ValueError, match="unexpected null"):
        pipeline.transform(pd.DataFrame({"x": [None]}))
