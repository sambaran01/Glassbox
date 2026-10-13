"""Reviewable, bounded dataset and column quality checks."""

import itertools
import time
from typing import Any

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan


class QualityAnalyzer:
    name = "quality"
    version = "2"
    requires = ("profile", "classification")
    roles: tuple[str, ...] = ()

    def estimate(self, context: AnalysisContext) -> Estimate:
        rows = max(
            1,
            min(
                context.profile.rows,
                max(
                    1,
                    min(
                        200_000, int(context.config.get("quality_sample_rows", 20_000))
                    ),
                ),
            ),
        )
        columns = max(
            1,
            min(
                context.profile.columns,
                int(context.config.get("quality_max_columns", 40)),
            ),
        )
        cells = columns * rows
        mode = "EXACT" if context.profile.rows <= rows else "SAMPLED"
        return Estimate(
            mode,
            0.5 + cells / 1_000_000,
            384 * 1024**2 + cells * 32,
            columns,
            f"profile exact counts plus a bounded {columns}-column output sample",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        cap = max(1, min(200, int(context.config.get("quality_max_columns", 40))))
        sample_rows = max(
            1, min(200_000, int(context.config.get("quality_sample_rows", 20_000)))
        )
        profiles = {item.name: item for item in context.profile.column_profiles}
        classifications = {item.name: item for item in context.classification}
        names = [item.name for item in context.profile.column_profiles[:cap]]
        skipped = {
            name: "quality column cap exceeded"
            for name in profiles
            if name not in names
        }
        if not names:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=AnalysisMode.SKIP,
                failure_reason="Quality analysis has no profiled columns.",
            )
        sample = context.engine.sample_columns(
            context.dataset_ref,
            min(1.0, sample_rows / max(context.profile.rows, 1)),
            int(context.config.get("analysis_seed", 42)),
            names,
            context.target,
        )
        sample_dict = {name: sample.column(name).to_pylist() for name in names}
        sentinel_config = context.config.get("sentinel_values", {})
        findings: list[Finding] = []
        columns: dict[str, dict[str, Any]] = {}
        missing_signatures: dict[str, tuple[bool, ...]] = {}
        for name in names:
            profile = profiles[name]
            values = sample_dict[name]
            sentinel_values = (
                sentinel_config.get(name, [])
                if isinstance(sentinel_config, dict)
                else []
            )
            sentinels = [
                {
                    "value": value,
                    "count": sum(
                        1
                        for item in values
                        if item is not None
                        and type(item) is type(value)
                        and item == value
                    ),
                }
                for value in sorted(
                    set(sentinel_values),
                    key=lambda item: (type(item).__name__, str(item)),
                )
            ]
            empty = sum(item == "" for item in values if isinstance(item, str))
            whitespace = sum(
                item != "" and item.strip() == ""
                for item in values
                if isinstance(item, str)
            )
            signature = tuple(item is None for item in values)
            missing_signatures[name] = signature
            role = classifications.get(name)
            item: dict[str, Any] = {
                "dtype": profile.dtype,
                "null_count": profile.null_count,
                "null_pct": profile.null_pct,
                "sentinel_counts_sample": sentinels,
                "empty_string_count_sample": empty,
                "whitespace_only_count_sample": whitespace,
                "missingness_sample_rows": len(values),
                "sample_based_values_are_approximate": context.profile.rows
                > len(values),
                "distinct_count": profile.distinct_count,
                "distinct_is_exact": profile.distinct_is_exact,
                "unique_ratio": profile.unique_ratio,
                "role": role.role.value if role else "UNKNOWN",
                "identifier_like": bool(role and role.role.value == "IDENTIFIER"),
                "text_or_category_ambiguous": bool(
                    role
                    and role.role.value in {"TEXT", "CATEGORICAL"}
                    and (profile.avg_length or 0) > 20
                ),
                "numeric_looking_string": _numeric_looking(values, profile.dtype),
                "mixed_type_evidence": bool(role and role.warnings),
                "constant": profile.distinct_count == 1,
                "near_constant": bool(
                    profile.distinct_count != 1
                    and profile.top_values
                    and profile.top_values[0].count
                    / max(context.profile.rows - (profile.null_count or 0), 1)
                    >= 0.995
                ),
                "top_value_share": (
                    profile.top_values[0].count
                    / max(context.profile.rows - (profile.null_count or 0), 1)
                    if profile.top_values
                    else None
                ),
            }
            columns[name] = item
            if profile.null_pct is not None and profile.null_pct >= float(
                context.config.get("quality_high_missingness_pct", 0.5)
            ):
                findings.append(
                    _finding(
                        "high_missingness",
                        Severity.WARNING,
                        name,
                        {
                            "null_pct": profile.null_pct,
                            "null_count": profile.null_count,
                        },
                        "Review whether missingness has domain meaning before "
                        "choosing a treatment.",
                    )
                )
            if profile.null_pct == 1:
                findings.append(
                    _finding(
                        "all_null_column",
                        Severity.WARNING,
                        name,
                        {"null_count": profile.null_count},
                        "Verify the source field; do not drop it automatically.",
                    )
                )
            elif profile.null_pct is not None and profile.null_pct >= 0.99:
                findings.append(
                    _finding(
                        "near_empty_column",
                        Severity.WARNING,
                        name,
                        {"null_pct": profile.null_pct},
                        "Review the few populated values and source semantics.",
                    )
                )
            if sentinels:
                findings.append(
                    _finding(
                        "configured_sentinel_values",
                        Severity.INFO,
                        name,
                        {
                            "sample_counts": sentinels,
                            "configured_values": sentinel_values,
                        },
                        "Review configured sentinel frequencies; values remain "
                        "ordinary data.",
                        confidence=(
                            0.75 if context.profile.rows > len(values) else 1.0
                        ),
                    )
                )
            if item["constant"]:
                findings.append(
                    _finding(
                        "constant_column",
                        Severity.WARNING,
                        name,
                        {"distinct_count": profile.distinct_count},
                        "Review whether the field is useful; no automatic removal "
                        "was performed.",
                    )
                )
            if item["identifier_like"]:
                findings.append(
                    _finding(
                        "identifier_like_column",
                        Severity.INFO,
                        name,
                        {"unique_ratio": profile.unique_ratio},
                        "Exclude only when the modeling plan is reviewed.",
                    )
                )
            if item["near_constant"]:
                findings.append(
                    _finding(
                        "near_constant_column",
                        Severity.WARNING,
                        name,
                        {"top_value_share": item["top_value_share"]},
                        "Review distribution and domain context before deciding "
                        "whether the field is useful.",
                    )
                )
            if role and role.role.value == "HIGH_CARDINALITY":
                findings.append(
                    _finding(
                        "high_cardinality_category",
                        Severity.INFO,
                        name,
                        {"distinct_count": profile.distinct_count},
                        "Review whether the field is a category, code, or "
                        "identifier before encoding.",
                    )
                )
            if item["text_or_category_ambiguous"]:
                findings.append(
                    _finding(
                        "text_category_ambiguity",
                        Severity.INFO,
                        name,
                        {
                            "average_length": profile.avg_length,
                            "role": role.role.value if role else None,
                        },
                        "Review examples and source semantics to distinguish "
                        "free text from categories.",
                        confidence=role.confidence if role else 0.5,
                    )
                )
            if item["numeric_looking_string"]:
                findings.append(
                    _finding(
                        "numeric_looking_string",
                        Severity.INFO,
                        name,
                        {"sample_rows": len(values)},
                        "Review parsing and locale conventions before any "
                        "explicit conversion.",
                        confidence=(
                            0.75 if context.profile.rows > len(values) else 1.0
                        ),
                    )
                )
            if item["mixed_type_evidence"]:
                findings.append(
                    _finding(
                        "mixed_type_evidence",
                        Severity.WARNING,
                        name,
                        {"warnings": role.warnings if role else []},
                        "Inspect ingestion evidence and confirm the intended "
                        "logical type.",
                        confidence=role.confidence if role else 0.5,
                    )
                )
        candidates = list(missing_signatures)
        max_pairs = max(
            1, min(100, int(context.config.get("quality_max_missingness_pairs", 100)))
        )
        pairs = list(itertools.islice(itertools.combinations(candidates, 2), max_pairs))
        structural: list[dict[str, Any]] = []
        n = sample.num_rows
        for left, right in pairs:
            a, b = missing_signatures[left], missing_signatures[right]
            if not n or not any(a) or not any(b):
                continue
            shared = sum(x and y for x, y in zip(a, b, strict=True)) / n
            union = sum(x or y for x, y in zip(a, b, strict=True)) / n
            association = shared / union if union else 1.0
            if association >= float(
                context.config.get("quality_missingness_overlap_min", 0.8)
            ):
                structural.append(
                    {
                        "columns": [left, right],
                        "shared_missingness_rate": shared,
                        "jaccard_association": association,
                        "sample_rows": n,
                        "mode": "EXACT" if context.profile.rows == n else "SAMPLED",
                    }
                )
        if structural:
            findings.append(
                Finding(
                    severity=Severity.INFO,
                    code="overlapping_structural_missingness",
                    message="Some columns share a high rate of missing rows.",
                    columns=sorted(
                        {name for item in structural for name in item["columns"]}
                    ),
                    evidence={
                        "pairs": structural,
                        "pair_cap": max_pairs,
                        "confidence": max(
                            (item["jaccard_association"] for item in structural),
                            default=0.0,
                        ),
                        "requires_user_approval": True,
                    },
                    recommendation=(
                        "Review whether fields are conditionally collected "
                        "together; association does not imply cause."
                    ),
                )
            )
        duplicates = context.profile.duplicates
        dataset_key = "__dataset__"
        while dataset_key in columns:
            dataset_key = f"_{dataset_key}"
        columns[dataset_key] = {
            "rows": context.profile.rows,
            "columns": context.profile.columns,
            "duplicate_rows": duplicates.full_row_duplicates,
            "duplicate_fraction": duplicates.full_row_duplicate_fraction,
            "duplicate_count_source": "profile",
        }
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING
            if findings or skipped
            else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=columns,
            findings=findings,
            timings={"wall_seconds": time.perf_counter() - started},
            columns_analyzed=len(names),
            columns_skipped=skipped,
        )


def _numeric_looking(values: list[Any], dtype: str) -> bool:
    if not dtype.upper().startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
        return False
    seen = [
        value.strip() for value in values if isinstance(value, str) and value.strip()
    ]
    if not seen:
        return False
    parsed = 0
    for value in seen:
        try:
            float(value.replace(",", ""))
            parsed += 1
        except ValueError:
            pass
    return parsed / len(seen) >= 0.95


def _finding(
    code: str,
    severity: Severity,
    column: str,
    evidence: dict[str, Any],
    action: str,
    *,
    confidence: float = 1.0,
) -> Finding:
    return Finding(
        severity=severity,
        code=code,
        message=f"Quality review identified {code.replace('_', ' ')} in {column}.",
        columns=[column],
        evidence={
            **evidence,
            "confidence": confidence,
            "requires_user_approval": True,
        },
        recommendation=action,
    )
