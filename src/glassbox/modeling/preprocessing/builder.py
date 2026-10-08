"""Build sklearn preprocessing pipelines from portable specs only."""

from __future__ import annotations

import numpy as np
from sklearn.compose import ColumnTransformer  # type: ignore[import-untyped]
from sklearn.impute import SimpleImputer  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sklearn.preprocessing import (  # type: ignore[import-untyped]
    FunctionTransformer,
    OneHotEncoder,
    StandardScaler,
)

from glassbox.core.errors import DataError
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.preprocessing.transformers import (
    BooleanCaster,
    CategoryCaster,
    DatetimeFeatures,
    FrequencyEncoder,
    MissingIndicator,
)


def _imputer(strategy: str) -> SimpleImputer:
    return SimpleImputer(strategy=strategy, keep_empty_features=True)


def build_preprocessor(spec: PreprocessingSpec) -> ColumnTransformer:
    """Construct a deterministic sklearn transformer graph from a JSON spec."""
    transforms: list[tuple[str, object, list[str]]] = []
    if spec.numeric_columns:
        steps: list[tuple[str, object]] = [
            ("impute", _imputer(spec.numeric_impute_strategy))
        ]
        if spec.log_transform_numeric:
            steps.append(
                (
                    "log1p",
                    FunctionTransformer(np.log1p, feature_names_out="one-to-one"),
                )
            )
        if spec.scale_numeric:
            steps.append(("scale", StandardScaler()))
        transforms.append(("numeric", Pipeline(steps), spec.numeric_columns))

    if spec.boolean_columns:
        transformer: object
        if spec.nan_policy == "preserve":
            transformer = "passthrough"
        else:
            transformer = Pipeline(
                [
                    (
                        "float32",
                        BooleanCaster(),
                    ),
                    ("impute", _imputer("most_frequent")),
                ]
            )
        transforms.append(("boolean", transformer, spec.boolean_columns))

    if spec.categorical_low_columns:
        transforms.append(
            (
                "categorical_low",
                OneHotEncoder(
                    handle_unknown="ignore",
                    min_frequency=spec.min_frequency,
                    sparse_output=False,
                    dtype=np.float32,
                ),
                spec.categorical_low_columns,
            )
        )

    if spec.categorical_high_columns:
        transforms.append(
            (
                "categorical_high",
                FrequencyEncoder(smoothing=spec.frequency_smoothing),
                spec.categorical_high_columns,
            )
        )

    if spec.datetime_columns:
        datetime_steps: list[tuple[str, object]] = [("parts", DatetimeFeatures())]
        if spec.nan_policy == "impute_and_indicate":
            datetime_steps.append(("impute", _imputer("median")))
        transforms.append(("datetime", Pipeline(datetime_steps), spec.datetime_columns))

    if spec.gbdt_categorical_columns:
        transforms.append(
            (
                "gbdt_categorical",
                CategoryCaster(),
                spec.gbdt_categorical_columns,
            )
        )

    if spec.missing_indicator_columns:
        transforms.append(
            (
                "missing_indicator",
                MissingIndicator(),
                spec.missing_indicator_columns,
            )
        )
    if not transforms:
        raise DataError("Preprocessing spec has no included feature columns")
    preprocessor = ColumnTransformer(
        transforms,
        remainder="drop",
        verbose_feature_names_out=False,
    )
    preprocessor.set_output(transform="pandas")
    return preprocessor
