"""Self-contained learned transforms suitable for copying into generated code."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin  # type: ignore[import-untyped]
from sklearn.preprocessing import QuantileTransformer  # type: ignore[import-untyped]
from sklearn.utils.validation import check_is_fitted  # type: ignore[import-untyped]


class BoundedQuantileTransformer(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Normal-score transform fitted on train rows with bounded tail influence."""

    def __init__(
        self,
        n_quantiles: int = 1000,
        random_state: int = 42,
        subsample: int = 100_000,
    ) -> None:
        self.n_quantiles = n_quantiles
        self.random_state = random_state
        self.subsample = subsample

    def fit(self, X: object, y: object = None) -> BoundedQuantileTransformer:
        del y
        values = np.asarray(X, dtype=np.float32)
        if values.ndim != 2:
            raise ValueError("BoundedQuantileTransformer expects a 2D array")
        if len(values) > self.subsample:
            selected = np.sort(
                np.random.default_rng(self.random_state).choice(
                    len(values), size=self.subsample, replace=False
                )
            )
            fit_values = values[selected]
        else:
            fit_values = values
        self.transformer_ = QuantileTransformer(
            n_quantiles=min(self.n_quantiles, max(1, len(fit_values))),
            output_distribution="normal",
            random_state=self.random_state,
            subsample=len(fit_values),
        ).fit(fit_values)
        self.n_features_in_ = values.shape[1]
        self.feature_names_in_ = np.asarray(
            X.columns
            if isinstance(X, pd.DataFrame)
            else [f"x{i}" for i in range(values.shape[1])],
            dtype=object,
        )
        return self

    def transform(self, X: object) -> pd.DataFrame | np.ndarray:
        check_is_fitted(self, "transformer_")
        values = np.asarray(
            self.transformer_.transform(np.asarray(X)), dtype=np.float32
        )
        if isinstance(X, pd.DataFrame):
            return pd.DataFrame(values, index=X.index, columns=self.feature_names_in_)
        return values

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "n_features_in_")
        if input_features is not None:
            return np.asarray(input_features, dtype=object)
        return np.asarray(self.feature_names_in_, dtype=object)


class FrequencyEncoder(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Train-only smoothed category frequency encoding; unseen values map to zero."""

    def __init__(self, smoothing: float = 1.0) -> None:
        self.smoothing = smoothing

    def fit(self, X: pd.DataFrame, y: object = None) -> FrequencyEncoder:
        del y
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        self.frequencies_: dict[str, dict[object, float]] = {}
        for name in X.columns:
            values = X[name].dropna()
            counts = values.value_counts(dropna=True)
            denominator = len(values) + self.smoothing * (len(counts) + 1)
            self.frequencies_[str(name)] = {
                key: float((count + self.smoothing) / denominator)
                for key, count in counts.items()
            }
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "frequencies_")
        output = pd.DataFrame(index=X.index)
        for name in self.feature_names_in_:
            key = str(name)
            mapping = self.frequencies_[key]
            output[key] = (
                X[key].astype(object).map(mapping).fillna(0.0).astype(np.float32)
            )
        return output

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "feature_names_in_")
        if input_features is None:
            names = self.feature_names_in_
        else:
            names = np.asarray(input_features, dtype=object)
        return np.asarray([f"{name}__frequency" for name in names], dtype=object)


class DatetimeFeatures(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Extract calendar parts and days relative to the training minimum."""

    _PARTS = ("year", "month", "day", "weekday", "hour", "days_since_train_min")

    def fit(self, X: pd.DataFrame, y: object = None) -> DatetimeFeatures:
        del y
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        self.training_min_: dict[str, pd.Timestamp | None] = {}
        for name in X.columns:
            parsed = pd.to_datetime(X[name], errors="coerce", utc=True)
            minimum = parsed.min()
            self.training_min_[str(name)] = (
                None if pd.isna(minimum) else pd.Timestamp(minimum)
            )
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "training_min_")
        output = pd.DataFrame(index=X.index)
        for name in self.feature_names_in_:
            key = str(name)
            parsed = pd.to_datetime(X[key], errors="coerce", utc=True)
            minimum = self.training_min_[key]
            parts = {
                "year": parsed.dt.year,
                "month": parsed.dt.month,
                "day": parsed.dt.day,
                "weekday": parsed.dt.weekday,
                "hour": parsed.dt.hour,
                "days_since_train_min": (
                    (parsed - minimum).dt.total_seconds() / 86400
                    if minimum is not None
                    else pd.Series(np.nan, index=X.index)
                ),
            }
            for part_name, values in parts.items():
                output[f"{key}__{part_name}"] = pd.Series(values, index=X.index).astype(
                    np.float32
                )
        return output

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "feature_names_in_")
        names = (
            self.feature_names_in_
            if input_features is None
            else np.asarray(input_features, dtype=object)
        )
        return np.asarray(
            [f"{name}__{part}" for name in names for part in self._PARTS],
            dtype=object,
        )


class CategoryCaster(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Learn training categories and map unseen validation values to missing."""

    def fit(self, X: pd.DataFrame, y: object = None) -> CategoryCaster:
        del y
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        self.categories_: dict[str, pd.Index] = {
            str(name): pd.Categorical(X[name]).categories for name in X.columns
        }
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "categories_")
        output = pd.DataFrame(index=X.index)
        for name in self.feature_names_in_:
            key = str(name)
            values = X[key].astype(object)
            categories = self.categories_[key]
            known = values.isna() | values.isin(categories)
            output[key] = pd.Categorical(values.where(known), categories=categories)
        return output

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "feature_names_in_")
        names = (
            self.feature_names_in_
            if input_features is None
            else np.asarray(input_features, dtype=object)
        )
        return np.asarray(names, dtype=object)


class MissingIndicator(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Boolean missing-value flags that support mixed and all-null columns."""

    def fit(self, X: pd.DataFrame, y: object = None) -> MissingIndicator:
        del y
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "feature_names_in_")
        return (
            X.loc[:, list(self.feature_names_in_)]
            .isna()
            .astype(np.float32)
            .rename(
                columns={name: f"{name}__missing" for name in self.feature_names_in_}
            )
        )

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "feature_names_in_")
        names = (
            self.feature_names_in_
            if input_features is None
            else np.asarray(input_features, dtype=object)
        )
        return np.asarray([f"{name}__missing" for name in names], dtype=object)


class BooleanCaster(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Convert nullable boolean columns to float32 without mutating input."""

    def fit(self, X: pd.DataFrame, y: object = None) -> BooleanCaster:
        del y
        if not isinstance(X, pd.DataFrame):
            raise TypeError("BooleanCaster expects a pandas DataFrame")
        self.feature_names_in_ = np.asarray(X.columns, dtype=object)
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        check_is_fitted(self, "feature_names_in_")
        if not isinstance(X, pd.DataFrame):
            raise TypeError("BooleanCaster expects a pandas DataFrame")
        result = X.copy(deep=True)
        for name in result.columns:
            result[name] = pd.to_numeric(result[name], errors="coerce").astype(
                np.float32
            )
        return result

    def get_feature_names_out(self, input_features: object = None) -> np.ndarray:
        check_is_fitted(self, "feature_names_in_")
        names = (
            self.feature_names_in_
            if input_features is None
            else np.asarray(input_features, dtype=object)
        )
        return np.asarray(names, dtype=object)
