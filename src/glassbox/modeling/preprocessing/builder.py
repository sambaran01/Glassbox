"""Build sklearn preprocessing pipelines from portable specs only."""

from __future__ import annotations

from typing import cast

import numpy as np
from sklearn.compose import ColumnTransformer  # type: ignore[import-untyped]
from sklearn.impute import SimpleImputer  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sklearn.preprocessing import (  # type: ignore[import-untyped]
    FunctionTransformer,
    MaxAbsScaler,
    OneHotEncoder,
    StandardScaler,
)

from glassbox.core.errors import DataError
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.preprocessing.transformers import (
    BooleanCaster,
    BoundedQuantileTransformer,
    CategoryCaster,
    DatetimeFeatures,
    FrequencyEncoder,
    MissingIndicator,
)


def _imputer(strategy: str) -> SimpleImputer:
    return SimpleImputer(strategy=strategy, keep_empty_features=True)


def build_preprocessor_from_dict(spec: dict[str, object]) -> ColumnTransformer:
    """Build the portable preprocessor from a JSON-decoded plain dictionary."""
    transforms: list[tuple[str, object, list[str]]] = []
    numeric_columns = cast(list[str], spec["numeric_columns"])
    boolean_columns = cast(list[str], spec["boolean_columns"])
    categorical_low_columns = cast(list[str], spec["categorical_low_columns"])
    categorical_high_columns = cast(list[str], spec["categorical_high_columns"])
    datetime_columns = cast(list[str], spec["datetime_columns"])
    gbdt_categorical_columns = cast(list[str], spec["gbdt_categorical_columns"])
    missing_indicator_columns = cast(list[str], spec["missing_indicator_columns"])
    if numeric_columns:
        steps: list[tuple[str, object]] = [
            ("impute", _imputer(str(spec["numeric_impute_strategy"])))
        ]
        if bool(spec["log_transform_numeric"]):
            steps.append(
                (
                    "log1p",
                    FunctionTransformer(np.log1p, feature_names_out="one-to-one"),
                )
            )
        if spec["model_family"] == "linear":
            steps.append(
                (
                    "quantile_scale",
                    BoundedQuantileTransformer(
                        n_quantiles=1000,
                        random_state=int(cast(int, spec.get("seed", 42))),
                        subsample=100_000,
                    ),
                )
            )
        if bool(spec["scale_numeric"]):
            steps.append(("scale", StandardScaler()))
        transforms.append(("numeric", Pipeline(steps), numeric_columns))

    if boolean_columns:
        transformer: object
        if spec["nan_policy"] == "preserve":
            transformer = "passthrough"
        else:
            boolean_steps: list[tuple[str, object]] = [
                ("float32", BooleanCaster()),
                ("impute", _imputer("most_frequent")),
            ]
            if spec["model_family"] == "linear":
                boolean_steps.append(("scale", StandardScaler()))
            transformer = Pipeline(boolean_steps)
        transforms.append(("boolean", transformer, boolean_columns))

    if categorical_low_columns:
        transforms.append(
            (
                "categorical_low",
                OneHotEncoder(
                    handle_unknown="ignore",
                    min_frequency=spec["min_frequency"],
                    sparse_output=False,
                    dtype=np.float32,
                ),
                categorical_low_columns,
            )
        )

    if categorical_high_columns:
        frequency_transformer: object = FrequencyEncoder(
            smoothing=cast(float, spec["frequency_smoothing"])
        )
        if spec["model_family"] == "linear":
            frequency_transformer = Pipeline(
                [
                    ("encode", frequency_transformer),
                    ("scale", MaxAbsScaler()),
                ]
            )
        transforms.append(
            (
                "categorical_high",
                frequency_transformer,
                categorical_high_columns,
            )
        )

    if datetime_columns:
        datetime_steps: list[tuple[str, object]] = [("parts", DatetimeFeatures())]
        if spec["nan_policy"] == "impute_and_indicate":
            datetime_steps.append(("impute", _imputer("median")))
        if spec["model_family"] == "linear":
            datetime_steps.append(("scale", StandardScaler()))
        transforms.append(("datetime", Pipeline(datetime_steps), datetime_columns))

    if gbdt_categorical_columns:
        transforms.append(
            (
                "gbdt_categorical",
                CategoryCaster(),
                gbdt_categorical_columns,
            )
        )

    if missing_indicator_columns:
        indicator_transformer: object = MissingIndicator()
        if spec["model_family"] == "linear":
            indicator_transformer = Pipeline(
                [("indicator", indicator_transformer), ("scale", MaxAbsScaler())]
            )
        transforms.append(
            (
                "missing_indicator",
                indicator_transformer,
                missing_indicator_columns,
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


def build_preprocessor(spec: PreprocessingSpec) -> ColumnTransformer:
    """Construct a deterministic sklearn transformer graph from a typed spec."""
    return build_preprocessor_from_dict(spec.model_dump(mode="json"))
