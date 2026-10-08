"""Small scan scenarios implemented strictly through the DataEngine API."""

from __future__ import annotations

import json
from collections.abc import Callable
from itertools import combinations_with_replacement
from pathlib import Path

from glassbox.core.errors import InvalidColumnError
from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import AggSpec, DatasetRef

ScenarioResult = dict[str, object]
Scenario = Callable[[DataEngine, DatasetRef], ScenarioResult]
NUMERIC_PREFIXES = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
    "FLOAT",
    "DOUBLE",
    "DECIMAL",
)


def _numeric_columns(engine: DataEngine, dataset: DatasetRef) -> list[str]:
    return [
        name
        for name, logical_type in engine.schema(dataset)
        if logical_type.upper().startswith(NUMERIC_PREFIXES)
    ]


def _base(rows: int, **details: object) -> ScenarioResult:
    return {"rows_processed": rows, **details}


def row_count_schema(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    rows = engine.row_count(dataset)
    return _base(rows, schema=engine.schema(dataset))


def null_minmax_mean(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = _numeric_columns(engine, dataset)
    batches: list[dict[str, object]] = []
    for start in range(0, len(columns), 20):
        batch = columns[start : start + 20]
        specs: list[AggSpec] = []
        aliases: dict[str, dict[str, str]] = {}
        for column_index, column in enumerate(batch):
            fields = {
                metric: f"m{column_index}_{metric}"
                for metric in ("nulls", "min", "max", "mean", "stddev")
            }
            aliases[column] = fields
            specs.extend(
                [
                    AggSpec(func="count_nulls", column=column, alias=fields["nulls"]),
                    AggSpec(func="min", column=column, alias=fields["min"]),
                    AggSpec(func="max", column=column, alias=fields["max"]),
                    AggSpec(func="mean", column=column, alias=fields["mean"]),
                    AggSpec(func="stddev", column=column, alias=fields["stddev"]),
                ]
            )
        aggregate = engine.aggregate(dataset, specs).to_pylist()[0]
        batches.append(
            {
                column: {metric: aggregate[alias] for metric, alias in fields.items()}
                for column, fields in aliases.items()
            }
        )
    return _base(
        engine.row_count(dataset), numeric_columns=len(columns), batches=batches
    )


def approx_distinct(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = [name for name, _ in engine.schema(dataset)]
    batches: list[dict[str, int]] = []
    for start in range(0, len(columns), 20):
        batch = columns[start : start + 20]
        specs = [
            AggSpec(func="approx_count_distinct", column=name, alias=f"d{index}")
            for index, name in enumerate(batch)
        ]
        values = engine.aggregate(dataset, specs).to_pylist()[0]
        batches.append(
            {name: int(values[f"d{index}"]) for index, name in enumerate(batch)}
        )
    return _base(engine.row_count(dataset), column_count=len(columns), batches=batches)


def exact_distinct_all(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    """Compare exact and approximate distinct counts for every dataset column."""
    columns = [name for name, _ in engine.schema(dataset)]
    sidecar = Path(f"{dataset.path}.meta.json")
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    column_metadata = metadata.get("columns", {})
    batches: list[dict[str, dict[str, float | int]]] = []
    rows = engine.row_count(dataset)
    for start in range(0, len(columns), 20):
        batch = columns[start : start + 20]
        approximate = engine.aggregate(
            dataset,
            [
                AggSpec(func="approx_count_distinct", column=name, alias=f"a{i}")
                for i, name in enumerate(batch)
            ],
        ).to_pylist()[0]
        exact = engine.aggregate(
            dataset,
            [
                AggSpec(func="count_distinct", column=name, alias=f"e{i}")
                for i, name in enumerate(batch)
            ],
        ).to_pylist()[0]
        batches.append(
            {
                name: {
                    "approx": int(approximate[f"a{i}"]),
                    "exact": int(exact[f"e{i}"]),
                    "relative_error": abs(
                        int(approximate[f"a{i}"]) - int(exact[f"e{i}"])
                    )
                    / max(int(exact[f"e{i}"]), 1),
                    "approx_unique_ratio": int(approximate[f"a{i}"]) / rows,
                    "exact_unique_ratio": int(exact[f"e{i}"]) / rows,
                    **(
                        {
                            "metadata_exact": int(
                                column_metadata[name]["distinct_count"]
                            ),
                            "metadata_relative_error": abs(
                                int(approximate[f"a{i}"])
                                - int(column_metadata[name]["distinct_count"])
                            )
                            / max(int(column_metadata[name]["distinct_count"]), 1),
                        }
                        if "distinct_count" in column_metadata.get(name, {})
                        else {}
                    ),
                }
                for i, name in enumerate(batch)
            }
        )
    metadata_count_columns = [
        name for name in columns if "distinct_count" in column_metadata.get(name, {})
    ]
    return _base(
        rows,
        column_count=len(columns),
        batches=batches,
        metadata_distinct_count_columns=metadata_count_columns,
    )


def quantiles(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = _numeric_columns(engine, dataset)
    quantile_levels = (0.01, 0.25, 0.5, 0.75, 0.99)
    batches: list[dict[str, dict[str, object]]] = []
    for start in range(0, len(columns), 20):
        batch = columns[start : start + 20]
        specs: list[AggSpec] = []
        aliases: dict[str, list[str]] = {}
        for column_index, column in enumerate(batch):
            names = [
                f"q{column_index}_{index}" for index in range(len(quantile_levels))
            ]
            aliases[column] = names
            specs.extend(
                AggSpec(
                    func="approx_quantile",
                    column=column,
                    alias=alias,
                    params={"q": quantile},
                )
                for alias, quantile in zip(names, quantile_levels, strict=True)
            )
        aggregate = engine.aggregate(dataset, specs).to_pylist()[0]
        batches.append(
            {
                column: {
                    str(quantile): aggregate[alias]
                    for quantile, alias in zip(quantile_levels, names, strict=True)
                }
                for column, names in aliases.items()
            }
        )
    return _base(
        engine.row_count(dataset), numeric_columns=len(columns), batches=batches
    )


def corr_matrix(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = _numeric_columns(engine, dataset)[:30]
    pairs = list(combinations_with_replacement(columns, 2))
    correlations: list[dict[str, object]] = []
    for start in range(0, len(pairs), 20):
        batch = pairs[start : start + 20]
        specs = [
            AggSpec(
                func="corr",
                column=left,
                alias=f"corr_{index}",
                params={"other_column": right},
            )
            for index, (left, right) in enumerate(batch)
        ]
        values = engine.aggregate(dataset, specs).to_pylist()[0]
        correlations.extend(
            {
                "left": left,
                "right": right,
                "correlation": values[f"corr_{index}"],
            }
            for index, (left, right) in enumerate(batch)
        )
    return _base(
        engine.row_count(dataset),
        numeric_columns=len(columns),
        pairs=len(pairs),
        correlations=correlations,
    )


def exact_distinct_target(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = {name for name, _ in engine.schema(dataset)}
    target = next((name for name in ("churn", "price") if name in columns), None)
    high_cardinality = next(
        (name for name in ("email_domain_id", "merchant_id") if name in columns), None
    )
    if target is None or high_cardinality is None:
        raise InvalidColumnError(
            "Dataset is missing its target or high-cardinality column"
        )
    result = engine.aggregate(
        dataset,
        [
            AggSpec(func="count_distinct", column=target, alias="target_distinct"),
            AggSpec(
                func="count_distinct",
                column=high_cardinality,
                alias="high_cardinality_distinct",
            ),
        ],
    ).to_pylist()[0]
    return _base(
        engine.row_count(dataset),
        target=target,
        high_cardinality_column=high_cardinality,
        distinct_counts=result,
    )


def projection_read(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    columns = [name for name, _ in engine.schema(dataset)][:10]
    table = engine.to_arrow(dataset, columns=columns)
    return _base(
        engine.row_count(dataset),
        columns=columns,
        rows_returned=table.num_rows,
        bytes_returned=table.nbytes,
    )


def sample_5pct(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    table = engine.sample(dataset, fraction=0.05, seed=42)
    return _base(
        engine.row_count(dataset),
        sample_rows=table.num_rows,
        sample_fraction=0.05,
        seed=42,
    )


def exact_duplicates(engine: DataEngine, dataset: DatasetRef) -> ScenarioResult:
    """Count duplicate feature rows, excluding the generator's unique ID."""
    sidecar = Path(f"{dataset.path}.meta.json")
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    identifiers = {
        name
        for name, info in metadata["columns"].items()
        if info.get("role") == "identifier"
    }
    columns = [name for name, _ in engine.schema(dataset) if name not in identifiers]
    if not columns:
        raise InvalidColumnError("Dataset has no non-identifier columns")
    count = engine.duplicate_row_count(dataset, columns=columns)
    rows = engine.row_count(dataset)
    return _base(
        rows,
        columns_count=len(columns),
        total_rows=count.total_rows,
        distinct_rows=count.distinct_rows,
        duplicate_rows=count.duplicate_rows,
        duplicate_fraction=count.duplicate_rows / max(count.total_rows, 1),
    )


SCENARIOS: dict[str, Scenario] = {
    "row_count_schema": row_count_schema,
    "null_minmax_mean": null_minmax_mean,
    "approx_distinct": approx_distinct,
    "exact_distinct_all": exact_distinct_all,
    "quantiles": quantiles,
    "corr_matrix": corr_matrix,
    "exact_distinct_target": exact_distinct_target,
    "projection_read": projection_read,
    "sample_5pct": sample_5pct,
    "exact_duplicates": exact_duplicates,
}
