"""Target problem detection and its explicit thresholds."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glassbox.core.errors import DataError, InvalidConfigError
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.profiling.models import (
    ColumnClassification,
    ColumnProfile,
    DatasetProfile,
)

ProblemTask = Literal[
    "binary_classification", "multiclass_classification", "regression"
]
MetricDirection = Literal["maximize", "minimize"]


class ProblemConfig(BaseModel):
    """Frozen thresholds for target validation and metric selection."""

    model_config = ConfigDict(frozen=True)

    max_classes: int = Field(default=50, ge=3)
    integer_multiclass_max_classes: int = Field(default=20, ge=3)
    max_target_null_share: float = Field(default=0.5, ge=0, le=1)
    imbalance_share: float = Field(default=0.2, ge=0, le=1)
    minimum_class_count: int = Field(default=10, ge=1)


class ProblemSpec(BaseModel):
    """JSON-serializable description of the supervised learning problem."""

    model_config = ConfigDict(frozen=True)

    target: str
    task: ProblemTask
    classes: list[str] = Field(default_factory=list)
    positive_class: str | None = None
    primary_metric: str
    metric_direction: MetricDirection
    n_target_rows_dropped: int = Field(ge=0)


def _target_profile(profile: DatasetProfile, target: str) -> ColumnProfile:
    for column in profile.column_profiles:
        if column.name == target:
            return column
    raise DataError(f"Target column {target!r} is not in the dataset")


def _target_classification(
    classifications: list[ColumnClassification], target: str
) -> ColumnClassification:
    for item in classifications:
        if item.name == target:
            if item.role.value != "TARGET":
                raise DataError(
                    f"Target column {target!r} must have TARGET role; "
                    f"got {item.role.value}"
                )
            return item
    raise DataError(f"Target column {target!r} is not classified")


def _dtype_kind(dtype: str) -> str:
    upper = dtype.upper()
    if upper.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
        return "string"
    if upper in {"BOOLEAN", "BOOL"}:
        return "boolean"
    if upper.startswith(("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT")):
        return "integer"
    if upper.startswith(("FLOAT", "DOUBLE", "REAL", "DECIMAL")):
        return "float"
    return "other"


def _target_counts(
    column: ColumnProfile, supplied: dict[str | None, int] | None
) -> dict[str, int]:
    raw = (
        supplied
        if supplied is not None
        else {str(item.value): item.count for item in column.top_values}
    )
    counts: dict[str, int] = {}
    for value, count in raw.items():
        # SQL GROUP BY returns a NULL bucket. Empty and whitespace-only labels
        # are also missing labels for supervised learning.
        if value is None or str(value).strip() == "":
            continue
        label = str(value).strip()
        counts[label] = counts.get(label, 0) + int(count)
    return counts


def detect_problem(
    profile: DatasetProfile,
    classification: list[ColumnClassification],
    target: str,
    overrides: dict[str, str] | None = None,
    ledger: Ledger | None = None,
    config: ProblemConfig | None = None,
    *,
    target_counts: dict[str | None, int] | None = None,
) -> ProblemSpec:
    """Choose task, classes and metric; optionally append decisions to a ledger.

    ``target_counts`` is useful when a class has more values than the profile's
    bounded top-values preview. Callers can supply an exact grouped count map.
    """
    selected_config = config or ProblemConfig()
    options = overrides or {}
    column = _target_profile(profile, target)
    _target_classification(classification, target)
    counts = _target_counts(column, target_counts)
    dropped = (
        max(0, profile.rows - sum(counts.values()))
        if target_counts is not None
        else (column.null_count or 0)
    )
    null_share = (
        dropped / profile.rows
        if target_counts is not None and profile.rows
        else (column.null_pct or 0.0)
    )
    if null_share > selected_config.max_target_null_share:
        raise DataError(
            f"Target {target!r} has {null_share:.1%} nulls; maximum is "
            f"{selected_config.max_target_null_share:.1%}"
        )
    kind = _dtype_kind(column.dtype)
    # Exact grouped counts are the source of truth for class cardinality. The
    # profiler's distinct estimate may include whitespace-only labels.
    distinct = (
        len(counts) if target_counts is not None else (column.distinct_count or 0)
    )
    if distinct <= 1:
        raise DataError("Target has one or fewer non-null classes")
    classes = sorted(counts)
    if not classes and distinct <= len(column.top_values):
        classes = sorted({str(item.value) for item in column.top_values})
    if distinct > selected_config.max_classes and kind == "string":
        raise DataError(
            f"String target has {distinct} classes; maximum supported is "
            f"{selected_config.max_classes}"
        )

    needs_review = False
    alternatives: list[str] = []
    if distinct == 2:
        task: ProblemTask = "binary_classification"
        reason = "Target has exactly two distinct non-null values"
    elif kind in {"string", "boolean"} and 3 <= distinct <= selected_config.max_classes:
        task = "multiclass_classification"
        reason = "String or boolean target has a supported number of classes"
    elif (
        kind == "integer"
        and 3 <= distinct <= selected_config.integer_multiclass_max_classes
    ):
        task = "multiclass_classification"
        reason = "Low-cardinality integer target treated as multiclass"
        needs_review = True
        alternatives = ["regression"]
    elif kind in {"integer", "float"}:
        task = "regression"
        reason = "Numeric target has more than two distinct values"
    else:
        raise DataError(f"Target dtype {column.dtype!r} is not supported")

    if "task" in options:
        requested_task = options["task"]
        if requested_task not in {
            "binary_classification",
            "multiclass_classification",
            "regression",
        }:
            raise InvalidConfigError(f"Unsupported task override {requested_task!r}")
        task = requested_task  # type: ignore[assignment]
        reason = f"User override selected {task}"

    positive_class: str | None = None
    minority_share: float | None = None
    if task != "regression":
        if not counts:
            raise DataError(
                "Exact target class counts are unavailable; provide target_counts"
            )
        rare_classes = {
            label: count
            for label, count in counts.items()
            if count < selected_config.minimum_class_count
        }
        if rare_classes:
            filters = ",".join(
                "'" + label.replace("'", "''") + "'" for label in rare_classes
            )
            raise DataError(
                "Target classes below the minimum count of "
                f"{selected_config.minimum_class_count}: "
                + ", ".join(
                    f"{label!r} ({count})" for label, count in rare_classes.items()
                )
                + ". Filter them with: glassbox derive <dataset-prefix> "
                f'--where "{target} not in {filters}"'
            )
        if task == "binary_classification":
            sorted_counts = sorted(counts.items(), key=lambda item: (item[1], item[0]))
            positive_class = options.get("positive_class", sorted_counts[0][0])
            if positive_class not in counts:
                raise InvalidConfigError(
                    f"positive_class {positive_class!r} is not a target class"
                )
            minority_share = min(counts.values()) / max(1, sum(counts.values()))
            metric = (
                "average_precision"
                if minority_share < selected_config.imbalance_share
                else "roc_auc"
            )
        else:
            metric = "f1_macro"
        direction: MetricDirection = "maximize"
    else:
        metric = "rmse"
        direction = "minimize"

    draft_evidence: dict[str, Any] = {
        "task": task,
        "dtype": column.dtype,
        "distinct_count": distinct,
        "classes": classes,
        "null_share": null_share,
        "target_rows_dropped": dropped,
        "needs_review": needs_review,
    }
    if minority_share is not None:
        draft_evidence["minority_share"] = minority_share
    drafts: list[LedgerDraft] = [
        {
            "stage": "problem_detection",
            "subject": target,
            "decision": f"task={task}",
            "reasons": [reason],
            "evidence": draft_evidence,
            "confidence": 0.7 if needs_review else 1.0,
            "alternatives": alternatives,
            "overridable": True,
        },
        {
            "stage": "problem_detection",
            "subject": "primary_metric",
            "decision": f"metric={metric}",
            "reasons": [
                f"Metric selected for {task}"
                + (
                    f" with minority share {minority_share:.6f}"
                    if minority_share is not None
                    else ""
                )
            ],
            "evidence": {"metric": metric, "minority_share": minority_share},
        },
        {
            "stage": "problem_detection",
            "subject": "dropped_target_rows",
            "decision": f"drop={dropped}",
            "reasons": ["Rows with null target values are omitted before fitting"],
            "evidence": {"rows": dropped, "null_share": null_share},
        },
    ]
    if minority_share is not None and minority_share < selected_config.imbalance_share:
        drafts.append(
            {
                "stage": "problem_detection",
                "subject": "class_imbalance",
                "decision": "warning=minority_below_threshold",
                "reasons": ["Minority class share is below the configured threshold"],
                "evidence": {
                    "minority_share": minority_share,
                    "threshold": selected_config.imbalance_share,
                },
            }
        )
    if null_share > 0:
        drafts.append(
            {
                "stage": "problem_detection",
                "subject": "target_nulls",
                "decision": "warning=target_rows_dropped",
                "reasons": ["Null target rows will be dropped"],
                "evidence": {"rows": dropped, "null_share": null_share},
            }
        )
    if task == "binary_classification":
        drafts.append(
            {
                "stage": "problem_detection",
                "subject": "positive_class",
                "decision": f"positive_class={positive_class}",
                "reasons": [
                    "Selected the minority class as positive"
                    if "positive_class" not in options
                    else "Recorded the user-selected positive class"
                ],
                "evidence": {"classes": classes, "counts": counts},
                "overridable": True,
            }
        )
    if ledger is not None:
        written = ledger.record_many(drafts)
        if "task" in options:
            ledger.override(
                written[0].seq,
                f"task={task}",
                "User supplied task override",
                actor="user",
            )
        if "positive_class" in options:
            positive_entry = next(
                (entry for entry in written if entry.subject == "positive_class"),
                None,
            )
            if positive_entry is not None:
                ledger.override(
                    positive_entry.seq,
                    f"positive_class={positive_class}",
                    "User supplied positive-class override",
                    actor="user",
                )
            else:
                ledger.record(
                    stage="problem_detection",
                    subject="positive_class",
                    decision=f"positive_class={positive_class}",
                    reasons=["User selected the positive class"],
                    evidence={"classes": classes},
                    actor="user",
                    overridable=False,
                )

    return ProblemSpec(
        target=target,
        task=task,
        classes=classes if task != "regression" else [],
        positive_class=positive_class,
        primary_metric=metric,
        metric_direction=direction,
        n_target_rows_dropped=dropped,
    )
