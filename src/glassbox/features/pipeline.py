"""Train-fitted deterministic feature transformations for explicit partitions."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from scipy import sparse  # type: ignore[import-untyped]

from glassbox.core.budget import ResourceBudget
from glassbox.features.specs import TransformOperation, TransformSpec

_MISSING = "__GLASSBOX_MISSING__"


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def _float_values(series: pd.Series, operation_id: str) -> np.ndarray[Any, Any]:
    converted = pd.to_numeric(series, errors="coerce")
    invalid = series.notna() & converted.isna()
    if invalid.any():
        raise ValueError(
            f"operation {operation_id}: source contains non-numeric values"
        )
    values = converted.to_numpy(dtype=np.float64, na_value=np.nan)
    if np.isinf(values).any():
        raise ValueError(
            f"operation {operation_id}: infinite numeric input is unsupported"
        )
    return values


def _output_name(op: TransformOperation) -> str:
    return op.output or f"{op.sources[0]}__{op.type}"


def _safe_token(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_")[:32] or "category"
    return f"{slug}_{hashlib.sha256(value.encode()).hexdigest()[:8]}"


def _categories(
    series: pd.Series, limit: int, missing_token: str = _MISSING
) -> list[str]:
    categories: set[str] = set()
    for value in series:
        category = missing_token if pd.isna(value) else str(value)
        if len(category) > 4096:
            raise ValueError("categorical value exceeds the 4096-character limit")
        categories.add(category)
        if len(categories) > limit:
            raise ValueError(f"category vocabulary exceeds configured cap {limit}")
    return sorted(categories)


def _missing_token(series: pd.Series) -> str:
    token = _MISSING
    while any(not pd.isna(value) and str(value) == token for value in series):
        token += "_"
    return token


def _map_rare(
    value: Any, rare: set[str], known: set[str], token: str, missing_token: str
) -> str:
    if pd.isna(value):
        return missing_token
    text = str(value)
    return token if text in rare or text not in known else text


class FeaturePipeline:
    """Fit on a caller-supplied training partition; transform never learns.

    Input frames are bounded partition materializations owned by the caller.
    The pipeline estimates result and scratch memory before allocating output.
    It intentionally does not compute splits or read from a dataset.
    """

    def __init__(
        self,
        spec: TransformSpec,
        *,
        resource_budget: ResourceBudget,
        input_dtypes: Mapping[str, str] | None = None,
    ) -> None:
        self._spec_json = _canonical(spec.model_dump(mode="json")).decode()
        self._spec = TransformSpec.model_validate(json.loads(self._spec_json))
        self.budget = resource_budget
        self.input_dtypes = dict(input_dtypes or {})
        self._state_json: str | None = None
        self._lineage_json: str = "[]"
        self._output_names: tuple[str, ...] = ()
        self._sparse = False
        self.estimated_peak_bytes = 0

    @property
    def spec(self) -> TransformSpec:
        """Return a fresh view so mutable nested Pydantic fields cannot alter fit."""
        return TransformSpec.model_validate(json.loads(self._spec_json))

    @property
    def fitted(self) -> bool:
        return self._state_json is not None

    @property
    def state_identity(self) -> str:
        self._require_fitted()
        assert self._state_json is not None
        return hashlib.sha256(
            _canonical(
                {
                    "spec": self._spec.model_dump(mode="json"),
                    "fitted_state": json.loads(self._state_json),
                }
            )
        ).hexdigest()

    @property
    def output_names(self) -> tuple[str, ...]:
        self._require_fitted()
        return self._output_names

    @property
    def sparse_output(self) -> bool:
        self._require_fitted()
        return self._sparse

    @property
    def lineage(self) -> list[dict[str, Any]]:
        self._require_fitted()
        return json.loads(self._lineage_json)  # type: ignore[no-any-return]

    def _validate_frame(self, frame: pd.DataFrame, *, fitting: bool) -> None:
        if not isinstance(frame, pd.DataFrame):
            raise TypeError("FeaturePipeline expects a pandas DataFrame partition")
        required = {source for op in self._spec.operations for source in op.sources}
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ValueError(f"partition is missing required source columns: {missing}")
        if self._spec.target in required:
            raise ValueError("target column cannot be a transformation source")
        excluded = sorted(required & set(self._spec.excluded_columns))
        if excluded:
            raise ValueError(f"excluded columns cannot be transformed: {excluded}")
        if fitting and len(frame) == 0:
            raise ValueError(
                "cannot fit transformations on an empty training partition"
            )

    def _estimate(self, rows: int, width: int, sparse_output: bool) -> int:
        if sparse_output:
            dense_width = sum(
                len(op.params.get("parts", [])) if op.type == "datetime_parts" else 1
                for op in self._spec.operations
                if op.type not in {"one_hot", "hashing"}
            )
            output_bytes = rows * dense_width * 4 + rows * 32 + width * 16
        else:
            output_bytes = rows * width * 4
        input_bytes = (
            rows * max(1, len(self.input_dtypes) or len(self._spec.operations)) * 32
        )
        return (
            input_bytes + output_bytes + rows * max(1, len(self._spec.operations)) * 8
        )

    def _guard(self, rows: int, width: int, *, sparse_output: bool = False) -> int:
        if width > self._spec.max_output_features:
            raise ValueError(
                f"estimated output width {width} exceeds cap "
                f"{self._spec.max_output_features}"
            )
        estimate = self._estimate(rows, width, sparse_output)
        self.estimated_peak_bytes = max(self.estimated_peak_bytes, estimate)
        limit = int(self.budget.memory_gb * (1024**3) * 0.70)
        if estimate > limit:
            representation = "sparse" if sparse_output else "dense"
            raise MemoryError(
                f"estimated {representation} transformation peak {estimate} bytes "
                f"exceeds 70% budget limit {limit} bytes"
            )
        return estimate

    def fit(self, X_train: pd.DataFrame) -> FeaturePipeline:
        """Learn mappings/statistics using only the explicitly passed training frame."""
        if self.fitted:
            raise RuntimeError(
                "pipeline is already fitted; construct a new pipeline to refit"
            )
        self._validate_frame(X_train, fitting=True)
        started = time.perf_counter()
        state: dict[str, Any] = {"schema_version": 1, "operations": {}}
        lineage: list[dict[str, Any]] = []
        names: list[str] = []
        sparse_output = False
        for op in self._spec.operations:
            self._check_time(started)
            source = op.sources[0]
            series = X_train[source]
            p = op.params
            fitted: dict[str, Any] = {}
            outputs: list[str]
            if op.type in {
                "log1p",
                "signed_log1p",
                "standard_scale",
                "robust_scale",
                "minmax_scale",
                "clip",
                "quantile_clip",
                "quantile_bins",
            }:
                values = _float_values(series, op.operation_id)
                finite = values[np.isfinite(values)]
                if finite.size == 0 and op.type in {
                    "standard_scale",
                    "robust_scale",
                    "minmax_scale",
                    "quantile_clip",
                    "quantile_bins",
                }:
                    if op.type == "quantile_bins":
                        fitted = {"edges": []}
                    elif op.type == "quantile_clip":
                        fitted = {"lower": 0.0, "upper": 0.0}
                    elif op.type == "minmax_scale":
                        fitted = {"minimum": 0.0, "scale": 1.0}
                    else:
                        fitted = {"center": 0.0, "scale": 1.0}
                    outputs = [_output_name(op)]
                    state["operations"][op.operation_id] = fitted
                    names.extend(outputs)
                    lineage.append(
                        {
                            "output_name": outputs[0],
                            "source_columns": [source],
                            "operation_id": op.operation_id,
                            "transformation": op.type,
                            "parameters": p,
                            "fitted_state_identity": None,
                            "recommendation_id": op.recommendation_id,
                            "source_leakage_warnings": self._spec.known_leakage.get(
                                source, []
                            ),
                            "source_excluded": False,
                            "output_dtype": "float32",
                        }
                    )
                    continue
                if op.type == "log1p" and np.any(finite < 0):
                    raise ValueError(
                        f"operation {op.operation_id}: log1p requires "
                        "non-negative values"
                    )
                if op.type == "standard_scale":
                    fitted = {
                        "center": float(np.nanmean(values)),
                        "scale": float(np.nanstd(values)),
                    }
                    if not math.isfinite(fitted["center"]):
                        fitted["center"] = 0.0
                    if not math.isfinite(fitted["scale"]) or fitted["scale"] == 0:
                        fitted["scale"] = 1.0
                elif op.type == "robust_scale":
                    q = np.nanquantile(values, [0.25, 0.5, 0.75])
                    scale = float(q[2] - q[0])
                    fitted = {
                        "center": float(q[1]),
                        "scale": scale if scale > 0 else 1.0,
                    }
                elif op.type == "minmax_scale":
                    lo = float(np.nanmin(values))
                    hi = float(np.nanmax(values))
                    fitted = {"minimum": lo, "scale": hi - lo if hi > lo else 1.0}
                elif op.type == "quantile_clip":
                    fitted = {
                        "lower": float(
                            np.nanquantile(values, p.get("lower_quantile", 0.01))
                        ),
                        "upper": float(
                            np.nanquantile(values, p.get("upper_quantile", 0.99))
                        ),
                    }
                elif op.type == "quantile_bins":
                    edges = np.unique(
                        np.nanquantile(values, np.linspace(0, 1, p["n_bins"] + 1))
                    ).tolist()
                    fitted = {"edges": [float(x) for x in edges]}
                outputs = [_output_name(op)]
            elif op.type == "fixed_bins":
                fitted = {"edges": p["edges"]}
                outputs = [_output_name(op)]
            elif op.type == "hashing":
                fitted = {
                    "n_features": int(p["n_features"]),
                    "seed": int(p.get("seed", 0)),
                    "alternate_sign": bool(p.get("alternate_sign", False)),
                    "missing_token": _missing_token(series),
                }
                outputs = [
                    f"{_output_name(op)}__hash_{i:04d}"
                    for i in range(fitted["n_features"])
                ]
                sparse_output = True
            elif op.type in {"one_hot", "frequency", "rare_group", "ordinal"}:
                missing_token = _missing_token(series)
                cats = _categories(
                    series,
                    min(self._spec.max_categories, self._spec.max_output_features),
                    missing_token,
                )
                if len(cats) > min(
                    self._spec.max_categories, self._spec.max_output_features
                ):
                    raise ValueError(
                        f"operation {op.operation_id}: training vocabulary has "
                        f"{len(cats)} categories, above configured cap"
                    )
                if op.type == "one_hot":
                    maximum = p.get("max_categories", 100)
                    if len(cats) > maximum:
                        raise ValueError(
                            f"operation {op.operation_id}: one-hot vocabulary "
                            f"width {len(cats)} exceeds max_categories={maximum}"
                        )
                    fitted = {"categories": cats, "missing_token": missing_token}
                    outputs = [
                        f"{_output_name(op)}__{_safe_token(cat)}" for cat in cats
                    ]
                    sparse_output = sparse_output or bool(p.get("sparse", True))
                elif op.type == "frequency":
                    frequency_values = series.astype("string").fillna(missing_token)
                    counts = frequency_values.value_counts(dropna=False)
                    denom = len(series)
                    fitted = {
                        "frequencies": {
                            str(k): float(v / denom) for k, v in counts.items()
                        },
                        "missing_token": missing_token,
                    }
                    outputs = [_output_name(op)]
                elif op.type == "rare_group":
                    category_values = series.astype("string")
                    counts = category_values.value_counts(dropna=True)
                    threshold = int(p.get("min_frequency", 2))
                    rare = sorted(
                        str(k) for k, count in counts.items() if count < threshold
                    )
                    token = str(p.get("token", "__GLASSBOX_RARE__"))
                    if token in cats:
                        raise ValueError(
                            f"operation {op.operation_id}: rare token collides "
                            "with training category"
                        )
                    kept = sorted(set(cats) - set(rare) - {missing_token})
                    grouped = sorted([*kept, token, missing_token])
                    fitted = {
                        "rare": rare,
                        "token": token,
                        "known": cats,
                        "grouped_categories": grouped,
                        "missing_token": missing_token,
                    }
                    outputs = [_output_name(op)]
                elif op.type == "ordinal":
                    fitted = {"categories": [str(x) for x in p["categories"]]}
                    outputs = [_output_name(op)]
            elif op.type == "datetime_parts":
                datetime_input = pd.api.types.is_datetime64_any_dtype(series.dtype)
                if not datetime_input and p.get("format") is None:
                    raise ValueError(
                        f"operation {op.operation_id}: string datetime sources "
                        "require an explicit format"
                    )
                outputs = [f"{_output_name(op)}__{part}" for part in p["parts"]]
                fitted = {
                    "format": p.get("format"),
                    "timezone": p.get("timezone", "preserve"),
                    "invalid_policy": p.get("invalid_policy", "coerce"),
                    "datetime_input": datetime_input,
                }
            elif op.type == "missing_indicator":
                outputs = [str(p.get("output_name", _output_name(op)))]
                fitted = {"training_has_missing": bool(series.isna().any())}
            else:  # pragma: no cover - guarded by the literal schema
                raise ValueError(f"unsupported operation: {op.type}")
            if len(set(names + outputs)) != len(names + outputs):
                raise ValueError(f"operation {op.operation_id}: output name collision")
            names.extend(outputs)
            state["operations"][op.operation_id] = fitted
            for output in outputs:
                lineage.append(
                    {
                        "output_name": output,
                        "source_columns": [source],
                        "operation_id": op.operation_id,
                        "transformation": op.type,
                        "parameters": p,
                        "fitted_state_identity": None,
                        "recommendation_id": op.recommendation_id,
                        "source_leakage_warnings": self._spec.known_leakage.get(
                            source, []
                        ),
                        "source_excluded": source in self._spec.excluded_columns,
                        "output_dtype": "float32",
                    }
                )
            self._check_time(started)
        self._guard(len(X_train), len(names), sparse_output=sparse_output)
        state_json = _canonical(state).decode()
        if len(state_json.encode()) > self._spec.max_state_bytes:
            raise ValueError(
                f"fitted state exceeds configured {self._spec.max_state_bytes}-byte cap"
            )
        identity = hashlib.sha256(
            _canonical(
                {
                    "spec": self._spec.model_dump(mode="json"),
                    "fitted_state": state,
                }
            )
        ).hexdigest()
        for record in lineage:
            record["fitted_state_identity"] = identity
        lineage_json = _canonical(lineage).decode()
        if (
            len(state_json.encode()) + len(lineage_json.encode())
            > self._spec.max_state_bytes
        ):
            raise ValueError(
                f"fitted state and lineage exceed configured "
                f"{self._spec.max_state_bytes}-byte cap"
            )
        self._state_json = state_json
        self._lineage_json = lineage_json
        self._output_names = tuple(names)
        self._sparse = sparse_output
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame | sparse.csr_matrix:
        """Apply immutable fitted state; held-out values never alter that state."""
        self._require_fitted()
        self._validate_frame(X, fitting=False)
        width = len(self._output_names)
        self._guard(len(X), width, sparse_output=self._sparse)
        assert self._state_json is not None
        state = json.loads(self._state_json)["operations"]
        started = time.perf_counter()
        components: list[np.ndarray[Any, Any] | sparse.spmatrix] = []
        names: list[str] = []
        for op in self._spec.operations:
            self._check_time(started)
            source = op.sources[0]
            series = X[source]
            fitted = state[op.operation_id]
            p = op.params
            if op.type in {
                "log1p",
                "signed_log1p",
                "standard_scale",
                "robust_scale",
                "minmax_scale",
                "clip",
                "quantile_clip",
                "fixed_bins",
                "quantile_bins",
            }:
                v = _float_values(series, op.operation_id)
                if op.type == "log1p":
                    if np.any(v[np.isfinite(v)] < 0):
                        raise ValueError(
                            f"operation {op.operation_id}: log1p requires "
                            "non-negative values"
                        )
                    out = np.log1p(v)
                elif op.type == "signed_log1p":
                    out = np.sign(v) * np.log1p(np.abs(v))
                elif op.type in {"standard_scale", "robust_scale"}:
                    out = (v - fitted["center"]) / fitted["scale"]
                elif op.type == "minmax_scale":
                    out = (v - fitted["minimum"]) / fitted["scale"]
                elif op.type in {"clip", "quantile_clip"}:
                    lo = p.get("lower", fitted.get("lower"))
                    hi = p.get("upper", fitted.get("upper"))
                    out = np.clip(v, lo, hi)
                else:
                    edges = fitted["edges"]
                    if edges and p.get("out_of_range", "clip") == "error":
                        outside = np.isfinite(v) & ((v < edges[0]) | (v > edges[-1]))
                        if outside.any():
                            raise ValueError(
                                f"operation {op.operation_id}: value outside "
                                "fitted bin range"
                            )
                    out = (
                        np.digitize(v, edges[1:-1], right=False).astype(np.float64)
                        if edges
                        else np.full(len(v), np.nan)
                    )
                    if edges and p.get("out_of_range", "clip") == "extend":
                        out[v < edges[0]] = -1
                        out[v > edges[-1]] = len(edges) - 1
                components.append(np.asarray(out, dtype=np.float32))
                names.append(_output_name(op))
            elif op.type == "one_hot":
                values = (
                    series.astype("string")
                    .fillna(fitted["missing_token"])
                    .to_numpy(dtype=object)
                )
                cats = fitted["categories"]
                if p.get("handle_unknown", "ignore") == "error" and any(
                    str(value) not in cats for value in values
                ):
                    raise ValueError(
                        f"operation {op.operation_id}: unknown category encountered"
                    )
                mapping = {category: index for index, category in enumerate(cats)}
                one_hot_rows = np.arange(len(values), dtype=np.int32)
                idx = np.fromiter(
                    (mapping.get(str(value), -1) for value in values),
                    dtype=np.int32,
                    count=len(values),
                )
                valid = idx >= 0
                mat = sparse.csr_matrix(
                    (
                        np.ones(int(valid.sum()), dtype=np.float32),
                        (one_hot_rows[valid], idx[valid]),
                    ),
                    shape=(len(X), len(cats)),
                )
                if p.get("sparse", True):
                    components.append(mat)
                else:
                    components.append(mat.toarray())
                names.extend(f"{_output_name(op)}__{_safe_token(cat)}" for cat in cats)
            elif op.type == "frequency":
                mapping = fitted["frequencies"]
                vals = (
                    series.astype("string")
                    .fillna(fitted["missing_token"])
                    .map(mapping)
                    .fillna(float(p.get("unknown_value", 0.0)))
                    .to_numpy(dtype=np.float32)
                )
                components.append(vals)
                names.append(_output_name(op))
            elif op.type == "rare_group":
                category_values = series.astype("string")
                known = set(fitted["known"])
                rare = set(fitted["rare"])
                token = str(fitted["token"])
                mapped = [
                    _map_rare(value, rare, known, token, fitted["missing_token"])
                    for value in category_values.tolist()
                ]
                mapping = {
                    value: index
                    for index, value in enumerate(fitted["grouped_categories"])
                }
                components.append(
                    pd.Series(mapped, index=X.index)
                    .map(mapping)
                    .to_numpy(dtype=np.float32)
                )
                names.append(_output_name(op))
            elif op.type == "ordinal":
                mapping = {value: i for i, value in enumerate(fitted["categories"])}
                vals = (
                    series.astype("string")
                    .map(mapping)
                    .fillna(float(p.get("unknown_value", -1)))
                    .to_numpy(dtype=np.float32)
                )
                components.append(vals)
                names.append(_output_name(op))
            elif op.type == "hashing":
                n = fitted["n_features"]
                hash_rows: list[int] = []
                indices: list[int] = []
                data: list[float] = []
                for row, value in enumerate(
                    series.astype("string").fillna(fitted["missing_token"]).tolist()
                ):
                    digest = hashlib.blake2b(
                        f"{fitted['seed']}:{value}".encode(), digest_size=8
                    ).digest()
                    hashed = int.from_bytes(digest, "little")
                    indices.append(hashed % n)
                    hash_rows.append(row)
                    sign = (
                        -1.0 if fitted["alternate_sign"] and (hashed >> 1) & 1 else 1.0
                    )
                    data.append(sign)
                components.append(
                    sparse.csr_matrix(
                        (np.asarray(data, dtype=np.float32), (hash_rows, indices)),
                        shape=(len(X), n),
                    )
                )
                names.extend(f"{_output_name(op)}__hash_{i:04d}" for i in range(n))
            elif op.type == "datetime_parts":
                if not fitted["datetime_input"] and fitted["format"] is None:
                    raise ValueError(
                        f"operation {op.operation_id}: string datetime sources "
                        "require an explicit format"
                    )
                parsed = pd.to_datetime(
                    series,
                    format=fitted["format"],
                    errors="coerce",
                    utc=fitted["timezone"] == "utc",
                )
                if (
                    fitted["invalid_policy"] == "raise"
                    and (series.notna() & parsed.isna()).any()
                ):
                    raise ValueError(
                        f"operation {op.operation_id}: invalid datetime input"
                    )
                if (
                    fitted["timezone"] == "naive"
                    and getattr(parsed.dt, "tz", None) is not None
                ):
                    parsed = parsed.dt.tz_localize(None)
                for part in p["parts"]:
                    if part == "year":
                        part_values: Any = parsed.dt.year
                    elif part == "month":
                        part_values = parsed.dt.month
                    elif part == "day":
                        part_values = parsed.dt.day
                    elif part == "day_of_week":
                        part_values = parsed.dt.dayofweek
                    elif part == "hour":
                        part_values = parsed.dt.hour
                    elif part == "weekend":
                        part_values = parsed.dt.dayofweek >= 5
                    elif part == "month_sin":
                        part_values = np.sin(2 * np.pi * (parsed.dt.month - 1) / 12)
                    elif part == "month_cos":
                        part_values = np.cos(2 * np.pi * (parsed.dt.month - 1) / 12)
                    elif part == "hour_sin":
                        part_values = np.sin(2 * np.pi * parsed.dt.hour / 24)
                    else:
                        part_values = np.cos(2 * np.pi * parsed.dt.hour / 24)
                    components.append(
                        np.asarray(
                            pd.Series(part_values, index=X.index), dtype=np.float32
                        )
                    )
                    names.append(f"{_output_name(op)}__{part}")
            elif op.type == "missing_indicator":
                components.append(series.isna().to_numpy(dtype=np.float32))
                names.append(str(p.get("output_name", _output_name(op))))
            self._check_time(started)
        if tuple(names) != self._output_names:
            raise RuntimeError("transformed output schema differs from fitted schema")
        if self._sparse:
            parts = [
                part
                if sparse.issparse(part)
                else sparse.csr_matrix(
                    np.asarray(part, dtype=np.float32).reshape(-1, 1)
                )
                for part in components
            ]
            return (
                sparse.hstack(parts, format="csr", dtype=np.float32)
                if parts
                else sparse.csr_matrix((len(X), 0), dtype=np.float32)
            )
        dense = (
            np.column_stack(components).astype(np.float32, copy=False)
            if components
            else np.empty((len(X), 0), dtype=np.float32)
        )
        return pd.DataFrame(dense, index=X.index, columns=names)

    def _require_fitted(self) -> None:
        if not self.fitted:
            raise RuntimeError(
                "FeaturePipeline.fit(X_train) must be called before transform"
            )

    def _check_time(self, started: float) -> None:
        limit = self.budget.time_minutes * 60
        if time.perf_counter() - started > limit:
            raise TimeoutError(
                f"feature transformation exceeded configured time budget "
                f"of {self.budget.time_minutes} minutes"
            )

    def state_document(self) -> dict[str, Any]:
        """Return safe JSON state with integrity hash; no Python object loading."""
        self._require_fitted()
        assert self._state_json is not None
        payload = {
            "schema_version": 1,
            "spec": self._spec.model_dump(mode="json"),
            "fitted_state": json.loads(self._state_json),
            "output_names": list(self._output_names),
            "sparse_output": self._sparse,
            "lineage": self.lineage,
        }
        payload["integrity_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
        return payload

    @classmethod
    def from_state_document(
        cls,
        document: Mapping[str, Any],
        *,
        resource_budget: ResourceBudget,
        input_dtypes: Mapping[str, str] | None = None,
    ) -> FeaturePipeline:
        """Restore validated plain JSON fitted state and verify its content hash."""
        if len(_canonical(dict(document))) > 32 * 1024 * 1024:
            raise ValueError("fitted state document exceeds 32 MiB")
        value = dict(document)
        identity = value.pop("integrity_sha256", None)
        if (
            not isinstance(identity, str)
            or hashlib.sha256(_canonical(value)).hexdigest() != identity
        ):
            raise ValueError("fitted state integrity check failed")
        if value.get("schema_version") != 1:
            raise ValueError("unsupported fitted state schema version")
        spec = TransformSpec.model_validate(value.get("spec"))
        pipeline = cls(spec, resource_budget=resource_budget, input_dtypes=input_dtypes)
        state = value.get("fitted_state")
        if (
            not isinstance(state, dict)
            or set(state) != {"schema_version", "operations"}
            or state["schema_version"] != 1
        ):
            raise ValueError("invalid fitted state structure")
        expected = {op.operation_id for op in spec.operations}
        if set(state["operations"]) != expected:
            raise ValueError("fitted operation identities do not match specification")
        pipeline._state_json = _canonical(state).decode()
        pipeline._output_names = tuple(value.get("output_names", []))
        pipeline._sparse = bool(value.get("sparse_output", False))
        pipeline._lineage_json = _canonical(value.get("lineage", [])).decode()
        if len(pipeline._output_names) > spec.max_output_features:
            raise ValueError("fitted output width exceeds configured cap")
        if len(pipeline._output_names) != len(set(pipeline._output_names)):
            raise ValueError("fitted output names are not unique")
        if len(pipeline._lineage_json.encode()) > spec.max_state_bytes:
            raise ValueError("fitted lineage exceeds configured state cap")
        return pipeline
