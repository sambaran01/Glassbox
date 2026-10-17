"""Bounded numerical relationship discovery and streaming verification."""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
import pyarrow.parquet as pq

from glassbox.leakage.models import LeakageFinding, ScanLimits


@dataclass(frozen=True)
class Candidate:
    columns: tuple[str, ...]
    operation: str
    slope: float = 1.0
    intercept: float = 0.0

    def expression(self, target: str) -> str:
        if self.operation == "copy":
            return f"{target} = {self.columns[0]}"
        if self.operation == "affine":
            return (
                f"{target} = {self.slope:.12g} * {self.columns[0]}"
                f" + {self.intercept:.12g}"
            )
        symbol = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}[
            self.operation
        ]
        return f"{target} = {self.columns[0]} {symbol} {self.columns[1]}"


class PrecisionLimit(ValueError):
    """A value cannot be represented exactly by float64 arithmetic screening."""


def _numeric(values: list[Any]) -> np.ndarray[Any, Any]:
    result = np.full(len(values), np.nan, dtype=np.float64)
    for index, value in enumerate(values):
        if value is None or isinstance(value, (str, bytes, bool)):
            continue
        if isinstance(value, int) and abs(value) > 2**53:
            raise PrecisionLimit("integer exceeds exact float64 range")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(number):
            result[index] = number
    return result


def _compute(
    candidate: Candidate, data: dict[str, np.ndarray[Any, Any]]
) -> np.ndarray[Any, Any]:
    left = data[candidate.columns[0]]
    if candidate.operation == "copy":
        return left
    if candidate.operation == "affine":
        return cast(np.ndarray[Any, Any], candidate.slope * left + candidate.intercept)
    right = data[candidate.columns[1]]
    with np.errstate(all="ignore"):
        if candidate.operation == "add":
            return cast(np.ndarray[Any, Any], left + right)
        if candidate.operation == "subtract":
            return cast(np.ndarray[Any, Any], left - right)
        if candidate.operation == "multiply":
            return cast(np.ndarray[Any, Any], left * right)
        return cast(
            np.ndarray[Any, Any],
            np.divide(left, right, out=np.full_like(left, np.nan), where=right != 0),
        )


def _measure(
    candidate: Candidate, data: dict[str, np.ndarray[Any, Any]], target: str
) -> tuple[int, int, float]:
    actual = data[target]
    computed = _compute(candidate, data)
    valid = np.isfinite(actual) & np.isfinite(computed)
    eligible = int(np.count_nonzero(valid))
    if not eligible:
        return 0, 0, 0.0
    difference = np.abs(actual[valid] - computed[valid])
    tolerance = 1e-9 + 1e-7 * np.maximum(np.abs(actual[valid]), np.abs(computed[valid]))
    return (
        eligible,
        int(np.count_nonzero(difference <= tolerance)),
        float(np.max(difference)),
    )


def discover_candidates(
    sample: dict[str, list[Any]], target: str, *, limits: ScanLimits
) -> tuple[list[Candidate], int]:
    """Screen a capped set of pairs; output order is deterministic."""
    numeric = {name: _numeric(values) for name, values in sample.items()}
    names = [
        name
        for name in sample
        if name != target and np.isfinite(numeric[name]).sum() >= 3
    ]
    candidates: list[Candidate] = []
    for name in names:
        feature = numeric[name]
        target_values = numeric[target]
        valid = np.isfinite(feature) & np.isfinite(target_values)
        if int(np.count_nonzero(valid)) < 3 or float(np.ptp(feature[valid])) == 0:
            continue
        copy = Candidate((name,), "copy")
        eligible, matching, _ = _measure(copy, numeric, target)
        if eligible >= 3 and eligible == matching:
            candidates.append(copy)
            continue
        indices = np.flatnonzero(valid)
        first = int(indices[0])
        different = indices[feature[indices] != feature[first]]
        if len(different):
            second = int(different[0])
            slope = float(
                (target_values[second] - target_values[first])
                / (feature[second] - feature[first])
            )
            intercept = float(target_values[first] - slope * feature[first])
            if math.isfinite(slope) and math.isfinite(intercept) and slope != 0:
                affine = Candidate((name,), "affine", slope, intercept)
                eligible, matching, _ = _measure(affine, numeric, target)
                if eligible >= 3 and eligible == matching:
                    candidates.append(affine)
    pairs_examined = 0
    for left, right in itertools.islice(
        itertools.combinations(names, 2), limits.max_pairs
    ):
        pairs_examined += 1
        for operation, operands in (
            ("add", (left, right)),
            ("subtract", (left, right)),
            ("subtract", (right, left)),
            ("multiply", (left, right)),
            ("divide", (left, right)),
            ("divide", (right, left)),
        ):
            candidate = Candidate(operands, operation)
            eligible, matching, _ = _measure(candidate, numeric, target)
            if eligible >= 3 and eligible == matching:
                candidates.append(candidate)
    return candidates, pairs_examined


def verify_candidates(
    path: str,
    candidates: list[Candidate],
    target: str,
    *,
    limits: ScanLimits,
    deadline: float,
) -> tuple[list[dict[str, int | float | bool]], int, bool]:
    """Project only candidate columns and stream one complete verification pass."""
    columns = [
        target,
        *dict.fromkeys(name for item in candidates for name in item.columns),
    ]
    results: list[dict[str, int | float | bool]] = [
        {
            "rows_scanned": 0,
            "rows_eligible": 0,
            "rows_matching": 0,
            "max_deviation": 0.0,
        }
        for _ in candidates
    ]
    if not candidates:
        return results, 0, True
    if limits.max_verification_passes == 0:
        return results, 0, False
    rows_scanned = 0
    complete = True
    for batch in pq.ParquetFile(path, pre_buffer=False).iter_batches(
        batch_size=4096, columns=columns, use_threads=False
    ):
        if time.monotonic() >= deadline:
            complete = False
            break
        data = {
            name: _numeric(batch.column(index).to_pylist())
            for index, name in enumerate(columns)
        }
        rows_scanned += batch.num_rows
        for candidate, result in zip(candidates, results, strict=True):
            eligible, matching, deviation = _measure(candidate, data, target)
            result["rows_scanned"] = rows_scanned
            result["rows_eligible"] = int(result["rows_eligible"]) + eligible
            result["rows_matching"] = int(result["rows_matching"]) + matching
            result["max_deviation"] = max(float(result["max_deviation"]), deviation)
    return results, rows_scanned, complete


def identity_findings(
    candidates: list[Candidate],
    verified: list[dict[str, int | float | bool]],
    *,
    target: str,
    task: str,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    sample_size: int,
    complete: bool,
    limits: ScanLimits,
) -> list[LeakageFinding]:
    findings: list[LeakageFinding] = []
    for candidate, result in zip(candidates, verified, strict=True):
        eligible = int(result["rows_eligible"])
        matching = int(result["rows_matching"])
        if eligible == 0:
            continue
        confirmed = complete and eligible == matching
        if not confirmed and complete:
            continue
        findings.append(
            LeakageFinding.create(
                dataset_fingerprint=dataset_fingerprint,
                schema_fingerprint=schema_fingerprint,
                target=target,
                task=task,
                detector="target_arithmetic_identity",
                detector_version="1",
                status="confirmed" if confirmed else "inconclusive",
                severity="critical" if confirmed else "medium",
                columns=candidate.columns,
                evidence={
                    "expression": candidate.expression(target),
                    "operation": candidate.operation,
                    "rows_scanned": int(result["rows_scanned"]),
                    "rows_eligible": eligible,
                    "rows_matching": matching,
                    "rows_mismatching": eligible - matching,
                    "max_deviation": float(result["max_deviation"]),
                    "tolerance": "abs(a-b) <= 1e-9 + 1e-7 * max(abs(a), abs(b))",
                    "null_policy": "rows with nonfinite target or operands excluded",
                    "mathematical_relation_only": True,
                },
                sampling_strategy="deterministic_spaced_rows_then_streaming_verification",
                sample_size=sample_size,
                verification_scope="full_dataset" if complete else "bounded_sample",
                rows_checked=eligible,
                resource_usage={
                    "verification_passes": 1,
                    "max_verification_passes": limits.max_verification_passes,
                },
                limitations=("Prediction-time availability requires domain review.",),
                explanation=(
                    "The selected predictors numerically reconstruct the target "
                    "under the stated tolerance; review prediction-time availability."
                ),
                suggested_actions=(
                    "review_prediction_time_availability",
                    "exclude_features_in_new_plan",
                ),
            )
        )
    return findings
