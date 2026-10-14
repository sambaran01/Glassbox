"""Deterministic train/validation/test partitioning."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sklearn.model_selection import train_test_split  # type: ignore[import-untyped]

from glassbox.core.errors import UnsupportedOperationError
from glassbox.ledger.ledger import Ledger


class UnsupportedSplitStrategyError(UnsupportedOperationError):
    """A requested split strategy is unsupported by the portable split core."""


class TestSetAlreadyAccessedError(RuntimeError):
    """The test lockbox has already been opened for this run."""

    __test__ = False


class SplitSpec(BaseModel):
    """Frozen, JSON-safe split parameters."""

    model_config = ConfigDict(frozen=True)

    strategy: str = "stratified"
    train_fraction: float = Field(default=0.6, gt=0, lt=1)
    valid_fraction: float = Field(default=0.2, gt=0, lt=1)
    test_fraction: float = Field(default=0.2, gt=0, lt=1)
    seed: int = 42
    min_stratum_size: int = Field(default=10, ge=1)
    timestamp_column: str | None = None
    temporal_gap_seconds: float = Field(default=0.0, ge=0)
    group_column: str | None = None

    @model_validator(mode="after")
    def fractions_sum_to_one(self) -> SplitSpec:
        total = self.train_fraction + self.valid_fraction + self.test_fraction
        if not np.isclose(total, 1.0, atol=1e-9):
            raise ValueError("train, validation, and test fractions must sum to 1")
        if self.strategy == "temporal" and not self.timestamp_column:
            raise ValueError("temporal splitting requires timestamp_column")
        if self.strategy == "group" and not self.group_column:
            raise ValueError("group splitting requires group_column")
        if self.strategy == "temporal_group":
            raise ValueError(
                "combined temporal and group splitting is unsupported; choose one "
                "constraint explicitly"
            )
        if self.strategy not in {"stratified", "random", "temporal", "group"}:
            raise ValueError(f"Unsupported split strategy: {self.strategy}")
        if self.strategy != "temporal" and (
            self.timestamp_column is not None or self.temporal_gap_seconds != 0
        ):
            raise ValueError(
                "timestamp_column and temporal gap require temporal strategy"
            )
        if self.strategy != "group" and self.group_column is not None:
            raise ValueError("group_column requires group strategy")
        return self


@dataclass(frozen=True)
class SplitResult:
    """Train and validation indices plus a one-time test lockbox."""

    train_indices: np.ndarray[tuple[int, ...], np.dtype[np.int64]]
    valid_indices: np.ndarray[tuple[int, ...], np.dtype[np.int64]]
    test_set: TestSet
    fallback_reason: str | None = None

    def __iter__(self) -> Iterator[object]:
        yield self.train_indices
        yield self.valid_indices
        yield self.test_set


@dataclass(frozen=True)
class SplitResolution:
    spec: SplitSpec
    reasons: tuple[str, ...]


def split_indices(
    labels: object,
    row_count: int,
    seed: int,
    strategy: str,
    sizes: tuple[float, float, float],
    min_stratum_size: int = 10,
    timestamps: object | None = None,
    groups: object | None = None,
    temporal_gap_seconds: float = 0.0,
) -> tuple[
    np.ndarray[Any, np.dtype[np.int64]],
    np.ndarray[Any, np.dtype[np.int64]],
    np.ndarray[Any, np.dtype[np.int64]],
    str | None,
]:
    """Portable split core depending only on NumPy and sklearn when rendered."""
    y = np.asarray(labels)
    if y.ndim != 1 or len(y) != row_count:
        raise ValueError("labels must be one-dimensional and match row_count")
    if strategy not in {"stratified", "random", "temporal", "group"}:
        raise ValueError(f"Unsupported split strategy: {strategy}")
    train_fraction, valid_fraction, test_fraction = sizes
    if not np.isclose(train_fraction + valid_fraction + test_fraction, 1.0):
        raise ValueError("split sizes must sum to 1")

    if strategy == "temporal":
        if timestamps is None:
            raise ValueError("temporal split requires timestamp values")
        return _temporal_split(
            np.asarray(timestamps), row_count, sizes, temporal_gap_seconds
        )
    if strategy == "group":
        if groups is None:
            raise ValueError("group split requires group values")
        return _group_split(np.asarray(groups), row_count, seed, sizes)

    stratify = strategy == "stratified"
    reason: str | None = None
    if stratify:
        _, counts = np.unique(y, return_counts=True)
        minimum = int(np.ceil(min_stratum_size / min(sizes)))
        if len(counts) == 0 or min(map(int, counts)) < minimum:
            stratify = False
            reason = "A class is too small for the configured minimum; used random"

    indices = np.arange(row_count, dtype=np.int64)
    train, temporary = train_test_split(
        indices,
        test_size=valid_fraction + test_fraction,
        random_state=seed,
        shuffle=True,
        stratify=y if stratify else None,
    )
    try:
        valid, test = train_test_split(
            temporary,
            test_size=test_fraction / (valid_fraction + test_fraction),
            random_state=seed,
            shuffle=True,
            stratify=y[temporary] if stratify else None,
        )
    except ValueError as exc:
        if not stratify:
            raise
        reason = f"Stratified split was infeasible ({exc}); used random"
        train, temporary = train_test_split(
            indices,
            test_size=valid_fraction + test_fraction,
            random_state=seed,
            shuffle=True,
        )
        valid, test = train_test_split(
            temporary,
            test_size=test_fraction / (valid_fraction + test_fraction),
            random_state=seed,
            shuffle=True,
        )
    return (
        np.asarray(train, dtype=np.int64),
        np.asarray(valid, dtype=np.int64),
        np.asarray(test, dtype=np.int64),
        reason,
    )


def _temporal_split(
    values: np.ndarray[Any, Any],
    row_count: int,
    sizes: tuple[float, float, float],
    gap_seconds: float,
) -> tuple[
    np.ndarray[Any, Any], np.ndarray[Any, Any], np.ndarray[Any, Any], str | None
]:
    if values.ndim != 1 or len(values) != row_count:
        raise ValueError("timestamps must be one-dimensional and match row_count")
    aware_flags = {_is_timezone_aware(value) for value in values.tolist()}
    if len(aware_flags) > 1:
        raise ValueError("temporal split rejects mixed timezone-aware and naive values")
    try:
        normalized = (
            pd.to_datetime(values, utc=True, errors="raise").to_numpy(
                dtype="datetime64[ns]"
            )
            if aware_flags == {True}
            else np.asarray(values, dtype="datetime64[ns]")
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid timestamp value: {exc}") from exc
    if np.isnat(normalized).any():
        raise ValueError("temporal split rejects null or invalid timestamps")
    order = np.argsort(normalized, kind="stable")
    ordered = normalized[order]
    unique, counts = np.unique(ordered, return_counts=True)
    if len(unique) < 3:
        raise ValueError("temporal split requires at least three distinct timestamps")
    cumulative = np.cumsum(counts)
    first_target = sizes[0] * row_count
    second_target = (sizes[0] + sizes[1]) * row_count
    first_group = int(np.argmin(np.abs(cumulative[:-1] - first_target))) + 1
    second_group = int(np.argmin(np.abs(cumulative[:-1] - second_target))) + 1
    first_group = min(first_group, len(unique) - 2)
    second_group = max(first_group + 1, min(second_group, len(unique) - 1))
    if first_group >= second_group or second_group >= len(unique):
        raise ValueError("temporal split requires at least three distinct timestamps")
    first_cut = int(cumulative[first_group - 1])
    second_cut = int(cumulative[second_group - 1])
    train = order[:first_cut]
    valid = order[first_cut:second_cut]
    test = order[second_cut:]
    omitted = 0
    if gap_seconds > 0:
        gap = np.timedelta64(int(gap_seconds * 1_000_000_000), "ns")
        first_boundary = ordered[first_cut]
        second_boundary = ordered[second_cut]
        train_keep = normalized[train] < first_boundary - gap
        valid_keep = normalized[valid] < second_boundary - gap
        omitted = int((~train_keep).sum() + (~valid_keep).sum())
        train = train[train_keep]
        valid = valid[valid_keep]
    if min(len(train), len(valid), len(test)) == 0:
        raise ValueError("temporal split fractions or gap produced an empty partition")
    reason = f"temporal gap embargo omitted {omitted} rows" if gap_seconds else None
    return tuple(np.asarray(part, dtype=np.int64) for part in (train, valid, test)) + (
        reason,
    )  # type: ignore[return-value]


def _is_timezone_aware(value: Any) -> bool:
    if value is None or type(value).__name__ in {"NaTType", "NAType"}:
        return False
    if hasattr(value, "utcoffset"):
        try:
            return value.utcoffset() is not None
        except (TypeError, ValueError):
            return False
    text = str(value).strip()
    if "T" not in text and " " not in text:
        return False
    clock = text.split("T", 1)[-1].split(" ", 1)[-1]
    if clock.endswith(("Z", "z")):
        return True
    return len(clock) >= 6 and clock[-6] in {"+", "-"} and clock[-3] == ":"


def _group_split(
    values: np.ndarray[Any, Any],
    row_count: int,
    seed: int,
    sizes: tuple[float, float, float],
) -> tuple[
    np.ndarray[Any, Any], np.ndarray[Any, Any], np.ndarray[Any, Any], str | None
]:
    if values.ndim != 1 or len(values) != row_count:
        raise ValueError("groups must be one-dimensional and match row_count")
    keys: list[str] = []
    for value in values.tolist():
        if (
            value is None
            or type(value).__name__ in {"NAType", "NaTType"}
            or (isinstance(value, float) and np.isnan(value))
            or str(value).strip() == ""
        ):
            raise ValueError("group split rejects missing group identifiers")
        keys.append(f"{type(value).__name__}:{value!r}")
    members: dict[str, list[int]] = {}
    for index, key in enumerate(keys):
        members.setdefault(key, []).append(index)
    if len(members) < 3:
        raise ValueError(
            f"group split requires at least 3 groups; found {len(members)}"
        )
    rng = np.random.default_rng(seed)
    tie_order = {key: rank for rank, key in enumerate(rng.permutation(sorted(members)))}
    ordered_groups = sorted(
        members, key=lambda key: (-len(members[key]), tie_order[key])
    )
    targets = np.asarray(sizes, dtype=float) * row_count
    assigned: list[list[int]] = [[], [], []]
    for key in ordered_groups:
        index = min(
            range(3), key=lambda part: (len(assigned[part]) / targets[part], part)
        )
        assigned[index].extend(members[key])
    if any(not part for part in assigned):
        raise ValueError("group sizes make three non-empty partitions infeasible")
    return tuple(np.asarray(sorted(part), dtype=np.int64) for part in assigned) + (
        None,
    )  # type: ignore[return-value]


def nested_training_sample(
    indices: np.ndarray[Any, np.dtype[np.int64]],
    labels: object,
    rows: int,
    seed: int,
    *,
    stratified: bool,
) -> np.ndarray[Any, np.dtype[np.int64]]:
    """Return a deterministic nested sample, approximately class-stratified.

    Seeded per-class permutations are merged by within-class rank fraction, so
    every smaller sample is a prefix of every larger sample.
    """
    if rows < 0 or rows > len(indices):
        raise ValueError("sample size must be between zero and the available rows")
    values = np.asarray(labels)
    if not stratified:
        order = np.random.default_rng(seed).permutation(len(indices))
        return indices[order[:rows]].astype(np.int64, copy=False)
    groups: list[np.ndarray[Any, np.dtype[np.int64]]] = []
    for group_index, value in enumerate(np.unique(values[indices])):
        members = indices[values[indices] == value]
        order = np.random.default_rng(seed + group_index).permutation(len(members))
        groups.append(members[order].astype(np.int64, copy=False))
    ordered_members = np.concatenate(groups)
    fractions = np.concatenate(
        [
            np.arange(1, len(members) + 1, dtype=np.float64) / len(members)
            for members in groups
        ]
    )
    group_ids = np.concatenate(
        [
            np.full(len(members), index, dtype=np.int64)
            for index, members in enumerate(groups)
        ]
    )
    order = np.lexsort((group_ids, fractions))
    return ordered_members[order[:rows]]


def make_split(
    y: object,
    spec: SplitSpec,
    *,
    run_id: str = "default",
    timestamps: object | None = None,
    groups: object | None = None,
) -> SplitResult:
    """Create deterministic row indices; stratify where every split can support it."""
    labels = np.asarray(y)
    if len(labels) == 0:
        raise ValueError("cannot split an empty target")
    try:
        train, valid, test, reason = split_indices(
            labels,
            len(labels),
            spec.seed,
            spec.strategy,
            (spec.train_fraction, spec.valid_fraction, spec.test_fraction),
            spec.min_stratum_size,
            timestamps=timestamps,
            groups=groups,
            temporal_gap_seconds=spec.temporal_gap_seconds,
        )
    except ValueError as exc:
        if spec.strategy not in {"stratified", "random", "temporal", "group"}:
            raise UnsupportedSplitStrategyError(
                f"Split strategy {spec.strategy!r} is unsupported until M2"
            ) from exc
        raise
    return SplitResult(
        train,
        valid,
        TestSet(run_id, test),
        fallback_reason=reason,
    )


def resolve_split_strategy(
    y: object,
    spec: SplitSpec,
    *,
    task: str,
    ledger: Ledger | None = None,
) -> SplitResolution:
    """Resolve classification stratification or regression randomness and ledger it."""
    reasons: list[str] = []
    selected = spec
    if spec.strategy not in {"stratified", "random", "temporal", "group"}:
        raise UnsupportedSplitStrategyError(
            f"Split strategy {spec.strategy!r} is unsupported until M2"
        )
    if task == "regression" and spec.strategy == "stratified":
        selected = spec.model_copy(update={"strategy": "random"})
        reasons.append(
            "Regression uses random splitting; quantile stratification is deferred"
        )
    elif selected.strategy == "stratified":
        result = make_split(y, selected)
        if result.fallback_reason is not None:
            selected = selected.model_copy(update={"strategy": "random"})
            reasons.append(result.fallback_reason)
        else:
            reasons.append("Used requested stratified strategy")
    else:
        reasons.append(f"Used requested {selected.strategy} strategy")

    if ledger is not None:
        ledger.record_many(
            [
                {
                    "stage": "split",
                    "subject": "strategy",
                    "decision": f"strategy={selected.strategy}",
                    "reasons": reasons,
                    "evidence": {
                        "rows": len(np.asarray(y)),
                        "task": task,
                        "seed": selected.seed,
                        "fractions": [
                            selected.train_fraction,
                            selected.valid_fraction,
                            selected.test_fraction,
                        ],
                        "timestamp_column": selected.timestamp_column,
                        "temporal_gap_seconds": selected.temporal_gap_seconds,
                        "group_column": selected.group_column,
                    },
                }
            ]
        )
    return SplitResolution(spec=selected, reasons=tuple(reasons))


class TestSet:
    """Run-scoped lockbox that exposes its indices once."""

    __test__ = False

    def __init__(
        self,
        run_id: str,
        indices: np.ndarray[tuple[int, ...], np.dtype[np.int64]],
    ) -> None:
        self.run_id = run_id
        self._indices = indices.copy()
        self._identity_digest = hashlib.sha256(self._indices.tobytes()).hexdigest()
        self._accessed = False

    @property
    def count(self) -> int:
        """Return the lockbox size without revealing its row indices."""
        return len(self._indices)

    @property
    def identity_digest(self) -> str:
        """Return a non-reversible identity for this lockbox membership."""
        return self._identity_digest

    def __len__(self) -> int:
        return self.count

    def access(self, run_id: str) -> np.ndarray[tuple[int, ...], np.dtype[np.int64]]:
        if run_id != self.run_id:
            raise PermissionError("test set belongs to a different run")
        if self._accessed:
            raise TestSetAlreadyAccessedError(
                f"Test set for run {run_id!r} has already been accessed"
            )
        self._accessed = True
        return self._indices.copy()
