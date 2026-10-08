"""Deterministic train/validation/test partitioning."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sklearn.model_selection import train_test_split  # type: ignore[import-untyped]

from glassbox.core.errors import UnsupportedOperationError
from glassbox.ledger.ledger import Ledger


class UnsupportedSplitStrategyError(UnsupportedOperationError):
    """A requested split strategy is deferred until milestone M2."""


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

    @model_validator(mode="after")
    def fractions_sum_to_one(self) -> SplitSpec:
        total = self.train_fraction + self.valid_fraction + self.test_fraction
        if not np.isclose(total, 1.0, atol=1e-9):
            raise ValueError("train, validation, and test fractions must sum to 1")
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
    if strategy not in {"stratified", "random"}:
        raise ValueError(f"Unsupported split strategy: {strategy}")
    train_fraction, valid_fraction, test_fraction = sizes
    if not np.isclose(train_fraction + valid_fraction + test_fraction, 1.0):
        raise ValueError("split sizes must sum to 1")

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


def make_split(y: object, spec: SplitSpec, *, run_id: str = "default") -> SplitResult:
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
        )
    except ValueError as exc:
        if spec.strategy not in {"stratified", "random"}:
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
    if spec.strategy not in {"stratified", "random"}:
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
        self._accessed = False

    @property
    def count(self) -> int:
        """Return the lockbox size without revealing its row indices."""
        return len(self._indices)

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
