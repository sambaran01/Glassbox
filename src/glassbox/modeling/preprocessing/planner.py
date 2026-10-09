"""Plan portable preprocessing without fitting any learned values."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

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
    datetime_formats: dict[str, str] = {}
    gbdt_categories: list[str] = []
    missing_indicators: list[str] = []
    numeric_quantile: list[str] = []
    numeric_standard: list[str] = []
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

        if explicit is not None:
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
            selected_format = item.evidence.get("datetime_format")
            if isinstance(selected_format, str):
                datetime_formats[name] = selected_format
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

    if family == "linear":
        for name in numeric:
            column = profiles[name]
            skew = column.skewness
            kurtosis = column.kurtosis
            use_quantile = (
                skew is not None and abs(skew) > selected.quantile_abs_skew_threshold
            ) or (
                kurtosis is not None and kurtosis > selected.quantile_kurtosis_threshold
            )
            statistic = (
                "skewness"
                if skew is not None and abs(skew) > selected.quantile_abs_skew_threshold
                else "kurtosis"
            )
            observed = skew if statistic == "skewness" else kurtosis
            method = "quantile" if use_quantile else "standard"
            (numeric_quantile if use_quantile else numeric_standard).append(name)
            drafts.append(
                {
                    "stage": "preprocessing",
                    "subject": name,
                    "decision": f"numeric_scaling={method}",
                    "reasons": [
                        f"Used {method} scaling based on the profiled "
                        f"{statistic} statistic"
                    ],
                    "evidence": {
                        "statistic": statistic,
                        "value": observed,
                        "abs_skew_threshold": selected.quantile_abs_skew_threshold,
                        "kurtosis_threshold": selected.quantile_kurtosis_threshold,
                    },
                    "confidence": 1.0 if observed is not None else 0.5,
                    "overridable": False,
                }
            )
    else:
        numeric_standard.extend(numeric)

    onehot_width = sum(
        min(selected.low_cardinality_max, max(1, profiles[name].distinct_count or 1))
        for name in low
    )
    sparse_one_hot = (
        family == "linear" and onehot_width >= selected.sparse_onehot_min_features
    )
    if sparse_one_hot:
        for name in low:
            drafts.append(
                {
                    "stage": "preprocessing",
                    "subject": name,
                    "decision": "one_hot_output=sparse",
                    "reasons": [
                        "Combined one-hot width crossed the sparse output threshold"
                    ],
                    "evidence": {
                        "planned_total_width": onehot_width,
                        "sparse_min_features": selected.sparse_onehot_min_features,
                    },
                    "confidence": 1.0,
                    "overridable": False,
                }
            )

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
        numeric_quantile_columns=numeric_quantile,
        numeric_standard_columns=numeric_standard,
        quantile_abs_skew_threshold=selected.quantile_abs_skew_threshold,
        quantile_kurtosis_threshold=selected.quantile_kurtosis_threshold,
        quantile_fit_rows=selected.quantile_fit_rows,
        quantile_n_quantiles=selected.quantile_n_quantiles,
        transform_batch_rows=selected.transform_batch_rows,
        boolean_columns=boolean,
        categorical_low_columns=low,
        categorical_high_columns=high,
        datetime_columns=datetime,
        datetime_formats=datetime_formats,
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
        sparse_one_hot=sparse_one_hot,
    )


def estimate_memory_bytes(
    spec: PreprocessingSpec, rows: int, profile: DatasetProfile
) -> int:
    """Estimate peak RSS from baseline, raw data, matrices, and model copies.

    Calibration uses measured process-tree peaks at 100K, 500K, 1M, and 2M.
    The linear model accounts for the float32 output plus sklearn's measured
    float32 input and measured LBFGS workspace; transforms use a bounded chunk
    scratch allocation. GBDT uses its binned-data workspace.
    The frozen factors below are kept in the versioned MemoryModel.
    """
    by_name = {column.name: column for column in profile.column_profiles}
    width = (
        len(spec.numeric_columns)
        + len(spec.boolean_columns)
        + 6 * len(spec.datetime_columns)
        + len(spec.categorical_high_columns)
        + len(spec.gbdt_categorical_columns)
        + len(spec.missing_indicator_columns)
    )
    for name in spec.categorical_low_columns:
        width += min(
            spec.low_cardinality_max,
            max(1, by_name[name].distinct_count or 1),
        )
    transformed = rows * max(1, width) * model_float_bytes(spec)
    raw_width = 0
    for name in spec.included_columns:
        column = by_name[name]
        dtype = column.dtype.upper()
        if dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
            raw_width += int((column.avg_length or 0) + 16)
        elif dtype in {"BOOLEAN", "BOOL"}:
            raw_width += 1
        elif dtype == "DATE" or dtype.startswith(("TIMESTAMP", "TIME")):
            raw_width += 8
        else:
            raw_width += 8
    model = MemoryModel()
    raw = rows * raw_width
    baseline = model.baseline_mib * 1024 * 1024
    scale = rows / max(1, profile.rows)
    scan_working = profile.estimated_memory_bytes * scale * model.scan_factor
    transform_peak = min(rows, model.transform_batch_rows) * max(1, width) * 4
    fit_peak = transformed * model.linear_fit_copy_factor
    model_workspace = transformed * model.model_workspace_factor
    return int(
        (
            baseline
            + scan_working
            + raw * model.raw_frame_factor
            + transformed
            + transform_peak
            + fit_peak
            + model_workspace
        )
        * model.safety_factor
    )


def model_float_bytes(spec: PreprocessingSpec) -> int:
    """Output matrix element width used for the selected family."""
    return 8 if spec.model_family == "gbdt" else 4


def check_fits(
    budget: ResourceBudget,
    estimate: int,
    *,
    spec: PreprocessingSpec | None = None,
    profile: DatasetProfile | None = None,
    rows: int | None = None,
) -> None:
    """Reject an estimated peak above 70% of its explicit memory budget."""
    limit = int(budget.memory_gb * 1024**3 * 0.7)
    if estimate > limit:
        explanation = ""
        if spec is not None and profile is not None:
            import json

            detail = estimate_memory_breakdown(spec, rows or profile.rows, profile)
            detail["allowed_bytes_at_70_percent"] = limit
            explanation = " Breakdown: " + json.dumps(detail, ensure_ascii=True)
        raise ResourceEstimateError(
            f"Estimated in-memory training set is {estimate:,} bytes; "
            f"70% of the {budget.memory_gb:g} GB budget is {limit:,} bytes. "
            "Exclude columns or derive a smaller dataset, raise --memory-gb, or "
            "lower the one-hot threshold. Out-of-core execution arrives in M4."
            + explanation
        )


def estimate_memory_breakdown(
    spec: PreprocessingSpec, rows: int, profile: DatasetProfile
) -> dict[str, object]:
    """Return transparent approximate widths and the calibrated peak components."""
    by_name = {column.name: column for column in profile.column_profiles}
    group_widths: dict[str, int] = {
        "numeric": len(spec.numeric_columns),
        "boolean": len(spec.boolean_columns),
        "datetime": 6 * len(spec.datetime_columns),
        "frequency": len(spec.categorical_high_columns),
        "indicators": len(spec.missing_indicator_columns),
        "one_hot": sum(
            min(spec.low_cardinality_max, max(1, by_name[name].distinct_count or 1))
            for name in spec.categorical_low_columns
        ),
    }
    width = max(1, sum(group_widths.values()))
    raw_width = sum(
        int((by_name[name].avg_length or 0) + 16)
        if by_name[name].dtype.upper().startswith(("VARCHAR", "CHAR", "TEXT", "STRING"))
        else 8
        for name in spec.included_columns
    )
    model = MemoryModel()
    transformed = rows * width * model_float_bytes(spec)
    raw_frame = rows * raw_width
    baseline = int(model.baseline_mib * 1024 * 1024)
    scan = int(
        profile.estimated_memory_bytes * rows / max(1, profile.rows) * model.scan_factor
    )
    transform = min(rows, model.transform_batch_rows) * width * 4
    fit_copy = int(transformed * model.linear_fit_copy_factor)
    workspace = int(transformed * model.model_workspace_factor)
    factors = {
        "process_baseline_bytes": baseline,
        "scan_working_bytes": scan,
        "raw_loaded_frame_bytes": int(raw_frame * model.raw_frame_factor),
        "transformed_train_matrix_bytes": transformed,
        "transform_transient_bytes": transform,
        "fit_copy_bytes": fit_copy,
        "model_workspace_bytes": workspace,
    }
    scale_factor = model.safety_factor
    estimated_peak = estimate_memory_bytes(spec, rows, profile)
    bytes_per_value = model_float_bytes(spec)
    group_bytes = {
        name: rows * group_width * bytes_per_value
        for name, group_width in group_widths.items()
    }
    contribution_rows: list[tuple[str, int]] = []
    for name in spec.included_columns:
        item = by_name[name]
        column_width = (
            int((item.avg_length or 0) + 16)
            if item.dtype.upper().startswith(("VARCHAR", "CHAR", "TEXT", "STRING"))
            else 8
        )
        output_width = (
            min(spec.low_cardinality_max, max(1, item.distinct_count or 1))
            if name in spec.categorical_low_columns
            else 6
            if name in spec.datetime_columns
            else 1
        )
        contribution_rows.append(
            (name, rows * column_width + rows * output_width * bytes_per_value)
        )
    contribution = [
        {"column": name, "estimated_bytes": size}
        for name, size in sorted(
            contribution_rows, key=lambda item: item[1], reverse=True
        )[:10]
    ]
    return {
        "estimated_peak_bytes": estimated_peak,
        "group_output_widths": group_widths,
        "group_estimated_bytes": group_bytes,
        "total_output_width": width,
        "rows_estimated": rows,
        "components_bytes_before_safety_margin": factors,
        "raw_loaded_frame_estimate_bytes": int(raw_frame * model.raw_frame_factor),
        "safety_factor": scale_factor,
        "top_columns_by_raw_contribution": contribution,
        "allowed_bytes_at_70_percent": None,
    }


def memory_estimate_status(estimate_bytes: int, measured_peak_rss_mb: float) -> str:
    """Check the benchmark calibration envelope: 1.0x through 1.6x RSS."""
    measured_bytes = measured_peak_rss_mb * 1024 * 1024
    if measured_bytes <= 0 or estimate_bytes < measured_bytes:
        return "underestimate"
    if estimate_bytes > measured_bytes * 1.6:
        return "overestimate"
    return "within_calibration"


class MemoryModel(BaseModel):
    """Process-tree peak-RSS component model for generated M1 experiments.

    Factors are calibrated against child-plus-descendant psutil RSS at 100K,
    500K, 1M and 2M rows after group-wise fitting and chunked float32 output.
    The 330 MiB baseline covers interpreter/library startup and resident engine
    state; scan_factor reserves projected setup buffers; raw_frame_factor covers
    pandas objects; linear_fit_copy_factor and model_workspace_factor cover
    float32 transformed storage and measured sklearn/LightGBM fit temporaries;
    transform_batch_rows bounds scratch, and safety_factor covers 100 ms
    sampling gaps. sklearn 1.9.1 retained float32 LogisticRegression
    coefficients, so the model does not assume a persistent float64 duplicate.
    """

    model_config = ConfigDict(frozen=True)

    baseline_mib: float = Field(default=342.0, ge=0)
    scan_factor: float = Field(default=0.15, ge=0, le=1)
    raw_frame_factor: float = Field(default=1.25, ge=0)
    linear_fit_copy_factor: float = Field(default=1.0, ge=0)
    model_workspace_factor: float = Field(default=0.4, ge=0)
    transform_batch_rows: int = Field(default=100_000, ge=1)
    safety_factor: float = Field(default=1.05, ge=1)
