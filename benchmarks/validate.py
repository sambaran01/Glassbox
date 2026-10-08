"""Validate scan scenario results against generator ground-truth metadata."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmarks.scenarios import (
    approx_distinct,
    corr_matrix,
    exact_distinct_target,
    null_minmax_mean,
    quantiles,
)
from glassbox.core.budget import ResourceBudget
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger

QUANTILE_LEVELS = (0.01, 0.25, 0.5, 0.75, 0.99)
HIGH_CARDINALITY = 50_000
META_ROLE_TO_CLASSIFIER = {
    "identifier": "IDENTIFIER",
    "numerical": "NUMERICAL",
    "categorical": "CATEGORICAL",
    "high_cardinality": "HIGH_CARDINALITY",
    "boolean": "BOOLEAN",
    "datetime": "DATETIME",
    "constant": "CONSTANT",
    "near_constant": "NEAR_CONSTANT",
    "leaky": "BOOLEAN",
    "temporal_leaky": "DATETIME",
    "target": "TARGET",
}


@dataclass(frozen=True)
class ValidationCheck:
    """One result check and the observed values supporting its verdict."""

    name: str
    passed: bool
    observed: str


def _aggregate_null_fractions(
    engine: DuckDBEngine, dataset: DatasetRef, rows: int, columns: list[str]
) -> dict[str, float]:
    fractions: dict[str, float] = {}
    for start in range(0, len(columns), 20):
        batch = columns[start : start + 20]
        specs = [
            AggSpec(func="count_nulls", column=name, alias=f"n{index}")
            for index, name in enumerate(batch)
        ]
        counts = engine.aggregate(dataset, specs).to_pylist()[0]
        fractions.update(
            {name: int(counts[f"n{index}"]) / rows for index, name in enumerate(batch)}
        )
    return fractions


def _flatten_batches(batches: list[dict[str, Any]]) -> dict[str, Any]:
    return {name: value for batch in batches for name, value in batch.items()}


def _high_cardinality_expected(rows: int, null_rate: float) -> float:
    valid_rows = rows * (1 - null_rate)
    return HIGH_CARDINALITY * (1 - math.exp(-valid_rows / HIGH_CARDINALITY))


def _expected_undefined(pair: tuple[str, str], roles: dict[str, str]) -> bool:
    return any(roles.get(name) in {"constant", "near_constant"} for name in pair)


def _correlation_violations(
    values: dict[tuple[str, str], Any],
    reverse: dict[tuple[str, str], Any],
    roles: dict[str, str],
) -> tuple[list[str], list[str], list[str]]:
    """Return range, diagonal and symmetry failures with observed values."""
    range_errors: list[str] = []
    diagonal_errors: list[str] = []
    symmetry_errors: list[str] = []
    for pair, value in values.items():
        left, right = pair
        expected_nan = _expected_undefined(pair, roles)
        undefined = value is None or not math.isfinite(float(value))
        if undefined:
            if not expected_nan:
                range_errors.append(f"{left} / {right}: {value!r}")
                reverse_value = reverse.get((right, left))
                symmetry_errors.append(
                    f"{left} / {right}: forward={value!r}, reverse={reverse_value!r}"
                )
            continue
        number = float(value)
        if number < -1 - 1e-9 or number > 1 + 1e-9:
            range_errors.append(f"{left} / {right}: {number!r}")
        if left == right and not math.isclose(number, 1.0, abs_tol=1e-9):
            diagonal_errors.append(f"{left} / {right}: {number!r}")
        opposite = reverse.get((right, left))
        if opposite is None or not math.isfinite(float(opposite)):
            if not expected_nan:
                symmetry_errors.append(
                    f"{left} / {right}: forward={number!r}, reverse={opposite!r}"
                )
        elif not math.isclose(number, float(opposite), abs_tol=1e-9):
            symmetry_errors.append(
                f"{left} / {right}: forward={number!r}, reverse={opposite!r}"
            )
    return range_errors, diagonal_errors, symmetry_errors


def validate_dataset(
    dataset_path: str | Path,
    metadata_path: str | Path | None = None,
) -> list[ValidationCheck]:
    """Run the required result checks against a generated Parquet dataset."""
    dataset_file = Path(dataset_path)
    sidecar = (
        Path(metadata_path)
        if metadata_path is not None
        else Path(f"{dataset_file}.meta.json")
    )
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    intended: dict[str, dict[str, Any]] = metadata["columns"]
    ref = DatasetRef(path=dataset_file)
    checks: list[ValidationCheck] = []
    with DuckDBEngine(
        ResourceBudget(memory_gb=3, threads=4, time_minutes=60), dataset_file.parent
    ) as engine:
        rows = engine.row_count(ref)
        schema = engine.schema(ref)
        actual_columns = [name for name, _ in schema]

        fractions = _aggregate_null_fractions(engine, ref, rows, actual_columns)
        differences = {
            name: round(fractions[name] - float(info["null_rate"]), 6)
            for name, info in intended.items()
        }
        null_ok = all(abs(value) <= 0.01 for value in differences.values())
        checks.append(
            ValidationCheck(
                "null_minmax_mean null fractions",
                null_ok,
                f"max_abs_delta={max(abs(v) for v in differences.values()):.6f}; "
                f"columns={len(differences)}",
            )
        )
        profile = profile_dataset(
            engine,
            ref,
            Ledger(InMemoryLedgerStore(), "validate-profile"),
            ProfilerConfig(),
            ResourceBudget(memory_gb=3, threads=4, time_minutes=60),
            dataset_hash="0" * 64,
            schema_hash="0" * 64,
        )
        target_name = str(metadata.get("target", "churn"))
        classifications = classify_columns(
            profile,
            ClassifierConfig(),
            target=target_name if target_name in actual_columns else None,
            engine=engine,
            dataset_ref=ref,
        )
        classified_profile = write_classification_ledger(
            Ledger(InMemoryLedgerStore(), "validate-classification"),
            profile,
            classifications,
            engine,
            ref,
        )
        actual_roles = {item.name: item.role.value for item in classifications}
        disagreements = [
            f"{name}: expected {expected}, got {actual_roles.get(name, 'MISSING')}"
            for name, detail in intended.items()
            if (expected := META_ROLE_TO_CLASSIFIER.get(str(detail.get("role"))))
            is not None
            and actual_roles.get(name) != expected
        ]
        checks.append(
            ValidationCheck(
                "profile/classifier ground truth",
                not disagreements,
                "; ".join(disagreements)
                if disagreements
                else f"matched {len(actual_roles)} columns",
            )
        )
        expected_duplicates = rows * 0.005
        duplicate_count = classified_profile.duplicates.duplicates_excluding_identifiers
        checks.append(
            ValidationCheck(
                "profile duplicate summary excluding identifiers",
                duplicate_count is not None
                and abs(duplicate_count - expected_duplicates)
                <= max(20, expected_duplicates * 0.5),
                f"duplicates={duplicate_count}; expected_about={expected_duplicates:g}",
            )
        )

        numeric_results = null_minmax_mean(engine, ref)
        numeric_batches = numeric_results["batches"]
        numeric = _flatten_batches(numeric_batches)  # type: ignore[arg-type]
        constant = numeric["constant_value"]
        id_values = numeric["customer_id"]
        constant_ok = constant["min"] == constant["max"]
        id_ok = id_values["min"] in (0, 1) and id_values["max"] in (
            rows - 1,
            rows,
        )
        checks.append(
            ValidationCheck(
                "null_minmax_mean constant and customer_id bounds",
                constant_ok and id_ok,
                f"constant_min={constant['min']}; constant_max={constant['max']}; "
                f"customer_id_min={id_values['min']}; "
                f"customer_id_max={id_values['max']}; "
                f"rows={rows}",
            )
        )

        distinct_results = approx_distinct(engine, ref)
        distinct = _flatten_batches(distinct_results["batches"])  # type: ignore[arg-type]
        customer_distinct = int(distinct["customer_id"])
        customer_exact = engine.aggregate(
            ref,
            [AggSpec(func="count_distinct", column="customer_id", alias="exact")],
        ).to_pylist()[0]["exact"]
        customer_relative_error = abs(customer_distinct - int(customer_exact)) / max(
            int(customer_exact), 1
        )
        constant_distinct = int(distinct["constant_value"])
        high_values = {
            name: int(
                engine.aggregate(
                    ref,
                    [AggSpec(func="count_distinct", column=name, alias="exact")],
                ).to_pylist()[0]["exact"]
            )
            for name, info in intended.items()
            if info["role"] == "high_cardinality"
        }
        high_ranges = {
            name: (
                _high_cardinality_expected(rows, float(intended[name]["null_rate"]))
                * 0.9,
                _high_cardinality_expected(rows, float(intended[name]["null_rate"]))
                * 1.1,
            )
            for name in high_values
        }
        high_ok = all(
            low <= high_values[name] <= high
            for name, (low, high) in high_ranges.items()
        )
        exact_unique_ratio = int(customer_exact) / rows
        checks.extend(
            [
                ValidationCheck(
                    "approx_distinct customer_id measured error",
                    True,
                    f"approx={customer_distinct}; exact={customer_exact}; "
                    f"relative_error={customer_relative_error:.6f}",
                ),
                ValidationCheck(
                    "distinct policy identifies customer_id as unique",
                    exact_unique_ratio == 1.0 and customer_distinct / rows >= 0.5,
                    f"approx_unique_ratio={customer_distinct / rows:.6f}; "
                    f"exact_unique_ratio={exact_unique_ratio:.6f}; "
                    "policy=exact when approximate ratio >= 0.5",
                ),
                ValidationCheck(
                    "approx_distinct constant column",
                    constant_distinct == 1,
                    f"observed={constant_distinct}; expected=1",
                ),
                ValidationCheck(
                    "exact high-cardinality counts against uniform occupancy "
                    "expectation",
                    high_ok,
                    f"exact_observed={high_values}; approximate_observed="
                    "{"
                    f"{', '.join(f'{name}: {distinct[name]}' for name in high_values)}"
                    "}; "
                    f"expected_ranges={high_ranges}; tolerance=10%",
                ),
            ]
        )

        quantile_results = quantiles(engine, ref)
        quantile_columns = _flatten_batches(quantile_results["batches"])  # type: ignore[arg-type]
        bad_quantiles = {
            name: values
            for name, values in quantile_columns.items()
            if any(value is None for value in values.values())
            or list(values.values()) != sorted(values.values())
        }
        checks.append(
            ValidationCheck(
                "quantiles monotonic",
                not bad_quantiles,
                f"columns_checked={len(quantile_columns)}; violations={bad_quantiles}",
            )
        )

        correlation_results = corr_matrix(engine, ref)["correlations"]
        correlation_rows = list(correlation_results)  # type: ignore[arg-type]
        correlation_map = {
            (item["left"], item["right"]): item["correlation"]
            for item in correlation_rows
        }
        roles = {name: str(info["role"]) for name, info in intended.items()}
        undefined_pairs: list[str] = []
        unexpected_undefined: list[str] = []
        for pair, value in correlation_map.items():
            if value is None or not math.isfinite(float(value)):
                description = f"{pair[0]} / {pair[1]}: {value!r}"
                undefined_pairs.append(description)
                if not _expected_undefined(pair, roles):
                    unexpected_undefined.append(description)
        reverse_specs = [
            AggSpec(
                func="corr",
                column=str(item["right"]),
                alias=f"r{index}",
                params={"other_column": str(item["left"])},
            )
            for index, item in enumerate(correlation_rows)
        ]
        reverse_map: dict[tuple[str, str], Any] = {}
        for start in range(0, len(reverse_specs), 20):
            reverse_batch = reverse_specs[start : start + 20]
            reverse_values = engine.aggregate(ref, reverse_batch).to_pylist()[0]
            for spec in reverse_batch:
                other = str((spec.params or {})["other_column"])
                reverse_map[(spec.column, other)] = reverse_values[spec.alias]
        range_failures, diagonal_failures, symmetry_failures = _correlation_violations(
            correlation_map, reverse_map, roles
        )
        values_in_range = not range_failures
        diagonal_ok = not diagonal_failures
        symmetric_ok = not symmetry_failures
        checks.extend(
            [
                ValidationCheck(
                    "corr_matrix values within [-1, 1]",
                    values_in_range,
                    f"pairs={len(correlation_map)}; violations={range_failures}",
                ),
                ValidationCheck(
                    "corr_matrix undefined only for degenerate roles",
                    not unexpected_undefined,
                    f"expected_undefined={undefined_pairs}; "
                    f"unexpected_undefined={unexpected_undefined}",
                ),
                ValidationCheck(
                    "corr_matrix diagonal equals 1",
                    diagonal_ok,
                    f"diagonal_failures={diagonal_failures}",
                ),
                ValidationCheck(
                    "corr_matrix symmetric",
                    symmetric_ok,
                    f"symmetry_failures={symmetry_failures}",
                ),
            ]
        )

        exact = exact_distinct_target(engine, ref)
        target = str(exact["target"])
        target_distinct = int(exact["distinct_counts"]["target_distinct"])  # type: ignore[index]
        checks.append(
            ValidationCheck(
                "exact_distinct_target",
                target_distinct == 2,
                f"target={target}; distinct={target_distinct}",
            )
        )

        identifier_columns = {
            name for name, info in intended.items() if info["role"] == "identifier"
        }
        duplicate_columns = [
            name for name in actual_columns if name not in identifier_columns
        ]
        duplicate_count = engine.duplicate_row_count(ref, duplicate_columns)
        duplicate_rate = duplicate_count.duplicate_rows / rows
        checks.append(
            ValidationCheck(
                "exact_duplicates approximately 0.5%",
                0.0025 <= duplicate_rate <= 0.0075,
                f"duplicate_rows={duplicate_count.duplicate_rows}; rows={rows}; "
                f"fraction={duplicate_rate:.6f}",
            )
        )

        sample_one = engine.sample(ref, fraction=0.05, seed=42)
        sample_two = engine.sample(ref, fraction=0.05, seed=42)
        expected_sample_rows = rows * 0.05
        sample_count_ok = (
            abs(sample_one.num_rows - expected_sample_rows)
            <= expected_sample_rows * 0.1
        )
        checks.append(
            ValidationCheck(
                "sample_5pct size and determinism",
                sample_count_ok and sample_one.equals(sample_two),
                f"sample_rows={sample_one.num_rows}; "
                f"expected={expected_sample_rows:g}; "
                f"repeat_equal={sample_one.equals(sample_two)}",
            )
        )

        projection_columns = actual_columns[:10]
        projection = engine.to_arrow(ref, columns=projection_columns)
        projection_ok = (
            len(projection.column_names) == 10 and projection.num_rows == rows
        )
        checks.append(
            ValidationCheck(
                "projection_read",
                projection_ok,
                f"columns={len(projection.column_names)}; rows={projection.num_rows}; "
                f"expected_rows={rows}",
            )
        )
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--meta", type=Path)
    args = parser.parse_args()
    checks = validate_dataset(args.dataset, args.meta)
    for check in checks:
        print(f"{'PASS' if check.passed else 'FAIL'} {check.name}: {check.observed}")
    return 0 if all(check.passed for check in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
