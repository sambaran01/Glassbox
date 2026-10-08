"""Plan portable preprocessing without fitting any learned values."""

from __future__ import annotations

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, ResourceEstimateError
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.modeling.preprocessing.spec import (
    ExcludedColumn,
    ModelFamily,
    PreprocessingConfig,
    PreprocessingSpec,
)
from glassbox.modeling.problem import ProblemSpec
from glassbox.profiling.models import ColumnClassification, ColumnRole, DatasetProfile

_EXCLUDED = {
    ColumnRole.IDENTIFIER: "Identifier; excluded to avoid memorizing row identity",
    ColumnRole.CONSTANT: "Constant column has no predictive information",
    ColumnRole.NEAR_CONSTANT: "Near-constant column has little variation",
    ColumnRole.TEXT: "Text preprocessing is not supported in this profile",
    ColumnRole.UNKNOWN: "Unsupported or unknown column type",
    ColumnRole.TARGET: "Target is kept separate from predictor features",
}


def plan_preprocessing(
    profile: DatasetProfile,
    classification: list[ColumnClassification],
    problem: ProblemSpec,
    family: ModelFamily,
    config: PreprocessingConfig | None = None,
    overrides: dict[str, str | bool] | None = None,
    ledger: Ledger | None = None,
) -> PreprocessingSpec:
    """Build a plan without learning category tables or statistics."""
    selected = config or PreprocessingConfig()
    override_map = overrides or {}
    profiles = {column.name: column for column in profile.column_profiles}
    classifications = {item.name: item for item in classification}
    if problem.target not in profiles:
        raise DataError(f"Target column {problem.target!r} is missing from the profile")
    unknown_overrides = set(override_map) - set(profiles)
    if unknown_overrides:
        raise DataError(
            f"Overrides refer to unknown columns: {sorted(unknown_overrides)}"
        )

    included: list[str] = []
    excluded: list[ExcludedColumn] = []
    numeric: list[str] = []
    boolean: list[str] = []
    low: list[str] = []
    high: list[str] = []
    datetime: list[str] = []
    gbdt_categories: list[str] = []
    missing_indicators: list[str] = []
    drafts: list[LedgerDraft] = []
    override_actions: list[tuple[str, bool]] = []

    for name, column in profiles.items():
        item = classifications.get(name)
        if item is None:
            raise DataError(f"Column {name!r} is missing a classification")
        reason = _EXCLUDED.get(item.role)
        default_include = reason is None
        explicit = override_map.get(name)
        if explicit is None:
            use_column = default_include
        elif isinstance(explicit, bool):
            use_column = explicit
        elif explicit in {"include", "exclude"}:
            use_column = explicit == "include"
        else:
            raise DataError(
                f"Invalid preprocessing override for {name!r}: {explicit!r}; "
                "expected include or exclude"
            )
        reasons = (
            [reason]
            if not default_include and reason is not None
            else [f"Included {item.role.value} column"]
        )
        decision = "included" if use_column else "excluded"
        evidence = {
            **item.evidence,
            "role": item.role.value,
            "default_included": default_include,
            "model_family": family,
        }
        drafts.append(
            {
                "stage": "preprocessing",
                "subject": name,
                "decision": decision,
                "reasons": reasons,
                "evidence": evidence,
                "confidence": item.confidence,
                "alternatives": item.alternatives,
                "overridable": True,
            }
        )
        if name in selected.suspect_names:
            drafts.append(
                {
                    "stage": "preprocessing",
                    "subject": name,
                    "decision": "warning=suspected_leakage",
                    "reasons": [
                        "Leakage detection has not run; this configured suspect "
                        "needs review"
                    ],
                    "evidence": {"suspect_name": name},
                    "confidence": 1.0,
                    "overridable": False,
                }
            )

        if explicit is not None and use_column != default_include:
            override_actions.append((name, use_column))
        if not use_column:
            excluded.append(
                ExcludedColumn(name=name, reason=reason or "Excluded by user")
            )
            continue
        included.append(name)

        if item.role == ColumnRole.NUMERICAL:
            numeric.append(name)
        elif item.role == ColumnRole.BOOLEAN:
            boolean.append(name)
        elif item.role == ColumnRole.DATETIME:
            datetime.append(name)
        elif item.role == ColumnRole.CATEGORICAL:
            level_count = column.distinct_count or 0
            if level_count > selected.low_cardinality_max:
                if family == "gbdt":
                    gbdt_categories.append(name)
                else:
                    high.append(name)
            elif family == "linear":
                low.append(name)
            else:
                gbdt_categories.append(name)
        elif item.role == ColumnRole.HIGH_CARDINALITY:
            level_count = column.distinct_count or 0
            if family == "gbdt" and level_count <= selected.gbdt_category_max_levels:
                gbdt_categories.append(name)
            else:
                high.append(name)
        elif item.role in {
            ColumnRole.IDENTIFIER,
            ColumnRole.CONSTANT,
            ColumnRole.NEAR_CONSTANT,
            ColumnRole.TEXT,
        }:
            dtype = column.dtype.upper()
            if dtype.startswith(
                (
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
                    "REAL",
                    "DECIMAL",
                )
            ):
                numeric.append(name)
            elif dtype in {"BOOLEAN", "BOOL"}:
                boolean.append(name)
            elif dtype == "DATE" or dtype.startswith(("TIMESTAMP", "TIME")):
                datetime.append(name)
            elif dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
                if (
                    item.role == ColumnRole.TEXT
                    or (column.distinct_count or 0) > selected.low_cardinality_max
                ):
                    level_count = column.distinct_count or 0
                    if (
                        family == "gbdt"
                        and level_count <= selected.gbdt_category_max_levels
                    ):
                        gbdt_categories.append(name)
                    else:
                        high.append(name)
                elif family == "linear":
                    low.append(name)
                else:
                    gbdt_categories.append(name)
            else:
                raise DataError(
                    f"Column {name!r} has unsupported dtype {column.dtype!r}"
                )
        else:
            # Explicitly included columns with non-feature roles remain out of groups.
            raise DataError(
                f"Column {name!r} with role {item.role.value} cannot be included"
            )
        if (
            column.null_pct is not None
            and column.null_pct > selected.missing_indicator_null_share
        ):
            missing_indicators.append(name)

    drafts.insert(
        0,
        {
            "stage": "preprocessing",
            "subject": "leakage_detection",
            "decision": "warning=not_run",
            "reasons": [
                "Leakage detection is deferred to M2; review configured suspects "
                "manually"
            ],
            "evidence": {"configured_suspect_names": list(selected.suspect_names)},
            "confidence": 1.0,
            "overridable": False,
        },
    )
    if ledger is not None:
        written = ledger.record_many(drafts)
        # The first draft is the dataset warning, shifting each column index by one.
        for name, use_column in override_actions:
            entry = next(
                item
                for item in written
                if item.subject == name and item.decision in {"included", "excluded"}
            )
            ledger.override(
                entry.seq,
                "included" if use_column else "excluded",
                "User overrode the default preprocessing inclusion choice",
                actor="user",
            )

    return PreprocessingSpec(
        model_family=family,
        included_columns=included,
        excluded_columns=excluded,
        numeric_columns=numeric,
        boolean_columns=boolean,
        categorical_low_columns=low,
        categorical_high_columns=high,
        datetime_columns=datetime,
        gbdt_categorical_columns=gbdt_categories,
        target=problem.target,
        numeric_impute_strategy=selected.numeric_impute_strategy,
        scale_numeric=selected.scale_numeric if family == "linear" else False,
        log_transform_numeric=selected.log_transform_numeric,
        min_frequency=selected.rare_level_min_frequency,
        frequency_smoothing=selected.frequency_smoothing,
        missing_indicator_columns=(missing_indicators if family == "linear" else []),
        nan_policy="impute_and_indicate" if family == "linear" else "preserve",
        low_cardinality_max=selected.low_cardinality_max,
        gbdt_category_max_levels=selected.gbdt_category_max_levels,
    )


def estimate_memory_bytes(
    spec: PreprocessingSpec, rows: int, profile: DatasetProfile
) -> int:
    """Estimate dense transformed feature bytes plus target.

    Numeric/frequency/date outputs use 4 bytes per value; low-cardinality
    one-hot width is the observed distinct count; boolean/missing flags use one
    byte; GBDT category codes use 4 bytes per row. This intentionally estimates
    the materialized in-memory training matrix, not Python process overhead.
    """
    by_name = {column.name: column for column in profile.column_profiles}
    width = 4 * (
        len(spec.numeric_columns)
        + len(spec.categorical_high_columns)
        + 6 * len(spec.datetime_columns)
        + len(spec.gbdt_categorical_columns)
    )
    width += len(spec.boolean_columns) + len(spec.missing_indicator_columns)
    for name in spec.categorical_low_columns:
        width += 4 * min(
            spec.low_cardinality_max,
            max(1, by_name[name].distinct_count or 1),
        )
    target_width = 8 if spec.nan_policy == "preserve" else 4
    return int(rows * (width + target_width))


def check_fits(budget: ResourceBudget, estimate: int) -> None:
    """Reject an in-memory plan above 60% of its explicit memory budget."""
    limit = int(budget.memory_gb * 1024**3 * 0.6)
    if estimate > limit:
        raise ResourceEstimateError(
            f"Estimated in-memory training set is {estimate:,} bytes; "
            f"60% of the {budget.memory_gb:g} GB budget is {limit:,} bytes. "
            "This plan does not fit in memory; out-of-core execution arrives in M4."
        )
