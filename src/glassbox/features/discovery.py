"""Bounded feature recommendations from saved Glassbox EDA evidence."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from glassbox.core.budget import ResourceBudget
from glassbox.eda.models import AnalysisBundle
from glassbox.features.models import (
    DiscoveryConfig,
    FeatureRecommendationArtifact,
    LeakageRisk,
    Recommendation,
    RecommendationStatus,
)
from glassbox.ledger.ledger import Ledger
from glassbox.profiling.models import ColumnClassification


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_artifact_identity(artifact: FeatureRecommendationArtifact) -> bool:
    """Check the deterministic content hash stored in an artifact."""
    payload = artifact.model_dump(mode="json")
    identity = str(payload.pop("artifact_identity"))
    return _canonical_hash(payload) == identity


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _slug(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_")[:64]
    return result or "column"


def _recommendation(
    *,
    sources: list[str],
    transformation: str,
    outputs: list[str],
    explanation: str,
    references: list[str],
    quality: str,
    sample_size: int | None,
    confidence: float,
    benefit: str,
    rows: int,
    leakage_risk: LeakageRisk = LeakageRisk.NONE_IDENTIFIED,
    leakage_evidence: list[str] | None = None,
    compatibility: list[str] | None = None,
    alternatives: list[str] | None = None,
    approval: bool = True,
    status: RecommendationStatus = RecommendationStatus.OPTIONAL,
    rejection_reason: str | None = None,
) -> Recommendation:
    width = len(outputs)
    memory = rows * width * 4
    compute = rows * width / 5_000_000
    identity = {
        "sources": sources,
        "transformation": transformation,
        "outputs": outputs,
    }
    digest = _canonical_hash(identity)[:16]
    factors = {
        "evidence_strength": round(confidence, 6),
        "benefit_hypothesis_strength": 0.5
        if status == RecommendationStatus.RECOMMENDED
        else 0.25,
        "leakage_penalty": 1.0 if leakage_risk != LeakageRisk.NONE_IDENTIFIED else 0.0,
        "memory_penalty": round(min(memory / (256 * 1024**2), 1.0), 6),
        "width_penalty": round(min(width / 1000, 1.0), 6),
    }
    return Recommendation(
        recommendation_id=f"FR-{digest}",
        source_columns=sources,
        transformation=transformation,
        output_features=outputs,
        explanation=explanation,
        evidence_references=references,
        evidence_quality=quality,
        evidence_sample_size=sample_size,
        confidence=max(0.0, min(confidence, 1.0)),
        expected_benefit_hypothesis=benefit,
        dimensionality=width,
        estimated_memory_bytes=memory,
        estimated_compute_seconds=compute,
        leakage_risk=leakage_risk,
        leakage_evidence=leakage_evidence or [],
        compatibility=compatibility or [],
        alternatives=alternatives or [],
        approval_required=approval,
        status=status,
        ranking_factors=factors,
        rejection_reason=rejection_reason,
    )


def discover_features(
    evidence: Mapping[str, Any],
    *,
    dataset_fingerprint: str,
    schema_fingerprint: str,
    budget: ResourceBudget,
    config: DiscoveryConfig | None = None,
    ledger: Ledger | None = None,
) -> FeatureRecommendationArtifact:
    """Generate recommendations without opening a dataset or fitting anything.

    Only saved EDA evidence is read. Dataset-wide evidence is always marked
    exploratory; it is never treated as training-fitted transformation state.
    """
    settings = config or DiscoveryConfig()
    if len(json.dumps(evidence, ensure_ascii=False, default=str)) > 20 * 1024**2:
        raise ValueError("EDA evidence exceeds 20 MiB")
    try:
        bundle = AnalysisBundle.model_validate(evidence)
    except ValidationError as exc:
        raise ValueError(f"invalid AnalysisBundle: {exc}") from exc
    if bundle.dataset_hash != dataset_fingerprint:
        raise ValueError("EDA evidence dataset fingerprint does not match dataset")
    evidence_schema_hash = evidence.get("schema_fingerprint")
    if evidence_schema_hash != schema_fingerprint:
        raise ValueError("EDA evidence schema fingerprint does not match dataset")
    dimensions = evidence.get("dataset_profile")
    if not isinstance(dimensions, Mapping) or not isinstance(
        dimensions.get("rows"), int
    ):
        raise ValueError("EDA evidence is missing dataset_profile.rows")
    rows = int(dimensions["rows"])
    raw_classifications = evidence.get("classifications")
    if not isinstance(raw_classifications, Mapping):
        raise ValueError("EDA evidence is missing column classifications")
    classifications: dict[str, ColumnClassification] = {}
    for name, raw in raw_classifications.items():
        if not isinstance(name, str) or not isinstance(raw, Mapping):
            raise ValueError("EDA classifications must map column names to objects")
        try:
            item = ColumnClassification.model_validate(raw)
        except ValidationError as exc:
            raise ValueError(f"invalid classification for {name!r}: {exc}") from exc
        if item.name != name:
            raise ValueError(f"classification key does not match column {name!r}")
        classifications[name] = item

    analyses = {result.analyzer: result for result in bundle.results}
    target_names = {
        name for name, item in classifications.items() if item.role.value == "TARGET"
    }
    explicit_target = evidence.get("target")
    if isinstance(explicit_target, str):
        if explicit_target not in classifications:
            raise ValueError("EDA evidence target is absent from its classifications")
        target_names.add(explicit_target)
    excluded: dict[str, list[str]] = {}
    for name, item in classifications.items():
        reasons: list[str] = []
        if item.role.value in {
            "IDENTIFIER",
            "CONSTANT",
            "NEAR_CONSTANT",
            "TEXT",
            "UNKNOWN",
        }:
            reasons.append(f"role {item.role.value} is not eligible for candidates")
        if item.recommend_exclude:
            reasons.append("existing column classification recommends exclusion")
        if name in target_names:
            reasons.append("target columns cannot be proposed as predictors")
        if reasons:
            excluded[name] = reasons

    leakage_names: dict[str, list[str]] = {}
    leakage_result = analyses.get("leakage")
    if leakage_result is not None:
        for index, finding in enumerate(leakage_result.findings):
            ref = f"eda:leakage:finding:{index}"
            for name in finding.columns:
                leakage_names.setdefault(name, []).append(ref)
    for name, item in classifications.items():
        if item.warnings:
            leakage_names.setdefault(name, []).append(f"classification:{name}:warnings")

    candidates: list[Recommendation] = []
    rejected: list[Recommendation] = []

    def add(candidate: Recommendation) -> None:
        ineligible = [name for name in candidate.source_columns if name in excluded]
        if ineligible:
            reason = "; ".join(
                f"{name}: {', '.join(excluded[name])}" for name in ineligible
            )
            candidate = candidate.model_copy(
                update={
                    "status": RecommendationStatus.REJECTED,
                    "rejection_reason": reason,
                    "leakage_risk": LeakageRisk.INHERITED
                    if any(name in leakage_names for name in ineligible)
                    else candidate.leakage_risk,
                    "leakage_evidence": sorted(
                        {
                            ref
                            for name in ineligible
                            for ref in leakage_names.get(name, [])
                        }
                    ),
                }
            )
            rejected.append(candidate)
            return
        inherited = sorted(
            {
                ref
                for name in candidate.source_columns
                for ref in leakage_names.get(name, [])
            }
        )
        if inherited:
            candidate = candidate.model_copy(
                update={
                    "leakage_risk": LeakageRisk.INHERITED,
                    "leakage_evidence": inherited,
                    "status": RecommendationStatus.REQUIRES_REVIEW,
                    "approval_required": True,
                }
            )
        memory_limit = min(
            settings.max_additional_memory_mb * 1024**2,
            int(budget.memory_gb * 1024**3 * 0.1),
        )
        if (
            candidate.dimensionality > settings.max_generated_width
            or candidate.estimated_memory_bytes > memory_limit
            or candidate.estimated_compute_seconds > budget.time_minutes * 60
        ):
            candidate = candidate.model_copy(
                update={
                    "status": RecommendationStatus.REJECTED,
                    "rejection_reason": (
                        "candidate exceeds configured width, memory, or time cap"
                    ),
                }
            )
            rejected.append(candidate)
            return
        factors = {
            **candidate.ranking_factors,
            "memory_penalty": round(
                min(candidate.estimated_memory_bytes / max(memory_limit, 1), 1.0), 6
            ),
        }
        factors["ranking_score"] = round(
            factors["evidence_strength"]
            + factors["benefit_hypothesis_strength"]
            - factors["leakage_penalty"]
            - factors["memory_penalty"]
            - factors["width_penalty"],
            6,
        )
        candidates.append(candidate.model_copy(update={"ranking_factors": factors}))

    # Keep evidence input and work bounded even when a bundle contains many columns.
    all_names = sorted(classifications)
    considered = set(all_names[:500])
    for analyzer_name in ("numerical", "categorical", "datetime", "quality"):
        result = analyses.get(analyzer_name)
        if result is None:
            continue
        for name in sorted(set(result.columns) & considered):
            stats = result.columns[name]
            classification = classifications.get(name)
            if classification is None:
                continue
            reference = f"eda:{analyzer_name}:{name}"
            null_pct = _number(stats.get("null_pct")) or 0.0
            if null_pct >= settings.missingness_threshold and null_pct < 1:
                add(
                    _recommendation(
                        sources=[name],
                        transformation="missingness_indicator",
                        outputs=[f"{_slug(name)}__is_missing"],
                        explanation=(
                            f"Saved EDA evidence reports {null_pct:.3%} nulls."
                        ),
                        references=[reference],
                        quality="dataset-wide exploratory profile",
                        sample_size=rows,
                        confidence=0.75,
                        benefit="An indicator may retain signal in missingness.",
                        rows=rows,
                        status=RecommendationStatus.RECOMMENDED,
                        compatibility=["linear", "tree"],
                    )
                )
            sentinel_counts = stats.get("sentinel_counts_sample", [])
            if isinstance(sentinel_counts, list):
                for sentinel in sentinel_counts[:10]:
                    if not isinstance(sentinel, Mapping):
                        continue
                    count = sentinel.get("count")
                    if not isinstance(count, int) or count <= 0:
                        continue
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="configured_sentinel_review",
                            outputs=[f"{_slug(name)}__sentinel_review"],
                            explanation=(
                                f"Configured sentinel occurs {count} times in the "
                                "saved quality sample; domain meaning is unverified."
                            ),
                            references=[reference],
                            quality="configured sentinel count from quality analyzer",
                            sample_size=_sample_size(stats, rows),
                            confidence=0.55,
                            benefit=(
                                "Review may justify train-only missing handling; "
                                "sentinels are not globally assumed missing."
                            ),
                            rows=rows,
                            status=RecommendationStatus.REQUIRES_REVIEW,
                            compatibility=["requires explicit domain confirmation"],
                            alternatives=[
                                "retain sentinel as a value",
                                "configure missing-value treatment",
                            ],
                        )
                    )
            if (
                analyzer_name == "numerical"
                and classification.role.value == "NUMERICAL"
            ):
                skew = _number(stats.get("skewness"))
                quantiles = (
                    stats.get("quantiles")
                    if isinstance(stats.get("quantiles"), Mapping)
                    else {}
                )
                minimum = _number(quantiles.get("min")) if quantiles else None
                if minimum is None:
                    minimum = _number(stats.get("min"))
                outlier = stats.get("outliers_1_5_iqr")
                outlier_share = (
                    _number(outlier.get("share"))
                    if isinstance(outlier, Mapping)
                    else None
                )
                if skew is not None and abs(skew) >= 2:
                    transform = (
                        "log1p"
                        if minimum is not None and minimum >= 0
                        else "signed_log1p"
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation=transform,
                            outputs=[f"{_slug(name)}__{transform}"],
                            explanation=(
                                f"EDA measured skewness {skew:.4g}; "
                                "transform is a hypothesis."
                            ),
                            references=[reference],
                            quality="profile statistic; dataset-wide exploratory",
                            sample_size=rows,
                            confidence=0.7,
                            benefit=(
                                "May reduce skew sensitivity in linear models; "
                                "unmeasured."
                            ),
                            rows=rows,
                            status=RecommendationStatus.RECOMMENDED,
                            compatibility=["linear"],
                            alternatives=[
                                "robust scaling",
                                "bounded quantile transform",
                            ],
                        )
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="quantile_transform",
                            outputs=[f"{_slug(name)}__quantile_transformed"],
                            explanation=(
                                f"Absolute skewness {abs(skew):.4g} motivates a "
                                "train-fitted quantile candidate."
                            ),
                            references=[reference],
                            quality="profile statistic; dataset-wide exploratory",
                            sample_size=rows,
                            confidence=0.55,
                            benefit=(
                                "May reduce skew for linear models; fit on train only. "
                                "Gain is unmeasured."
                            ),
                            rows=rows,
                            status=RecommendationStatus.OPTIONAL,
                            compatibility=["linear", "training-only fitted quantiles"],
                            alternatives=["logarithmic transform", "robust scaling"],
                        )
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="bounded_polynomial_square",
                            outputs=[f"{_slug(name)}__squared"],
                            explanation=(
                                "Skew is not proof of nonlinearity; this bounded "
                                "quadratic is exploratory."
                            ),
                            references=[reference],
                            quality="exploratory marginal evidence only",
                            sample_size=rows,
                            confidence=0.3,
                            benefit=(
                                "Could represent curvature; target association and "
                                "gain are unmeasured."
                            ),
                            rows=rows,
                            status=RecommendationStatus.INSUFFICIENT_EVIDENCE,
                            compatibility=[
                                "numeric input",
                                "validation evidence would be needed later",
                            ],
                            alternatives=["bounded binning", "no polynomial expansion"],
                        )
                    )
                if outlier_share is not None and outlier_share >= 0.01:
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="robust_scaling",
                            outputs=[f"{_slug(name)}__robust_scaled"],
                            explanation=(
                                f"EDA reports {outlier_share:.3%} outside "
                                "1.5-IQR fences."
                            ),
                            references=[reference],
                            quality="profile statistic; dataset-wide exploratory",
                            sample_size=rows,
                            confidence=0.65,
                            benefit=(
                                "Median/IQR scaling may help scale-sensitive models."
                            ),
                            rows=rows,
                            status=RecommendationStatus.OPTIONAL,
                            compatibility=["linear"],
                            alternatives=[
                                "standard scaling",
                                "no scaling for tree models",
                            ],
                        )
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="winsorization_candidate",
                            outputs=[f"{_slug(name)}__winsorized"],
                            explanation=(
                                f"{outlier_share:.3%} lies outside 1.5-IQR fences; "
                                "no thresholds were fit."
                            ),
                            references=[reference],
                            quality="dataset-wide exploratory outlier summary",
                            sample_size=rows,
                            confidence=0.6,
                            benefit=(
                                "Train-only clipping may reduce tail sensitivity; "
                                "review required."
                            ),
                            rows=rows,
                            status=RecommendationStatus.REQUIRES_REVIEW,
                            compatibility=[
                                "thresholds must be fit on training rows only"
                            ],
                            alternatives=["robust scaling", "retain source values"],
                        )
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="bounded_quantile_binning",
                            outputs=[f"{_slug(name)}__bin"],
                            explanation=(
                                "Outlier evidence motivates bounded bins; fit cut "
                                "points on train only."
                            ),
                            references=[reference],
                            quality="dataset-wide exploratory outlier summary",
                            sample_size=rows,
                            confidence=0.45,
                            benefit=(
                                "Few bins may capture coarse effects; gain is "
                                "unmeasured."
                            ),
                            rows=rows,
                            status=RecommendationStatus.OPTIONAL,
                            compatibility=[
                                "maximum 20 bins",
                                "training-only cut points",
                            ],
                            alternatives=["winsorization", "retain continuous values"],
                        )
                    )
                add(
                    _recommendation(
                        sources=[name],
                        transformation="standard_scaling",
                        outputs=[f"{_slug(name)}__standard_scaled"],
                        explanation=(
                            "Scaling is model-dependent; EDA does not establish "
                            "benefit."
                        ),
                        references=[reference],
                        quality="column role and profile",
                        sample_size=rows,
                        confidence=0.5,
                        benefit=(
                            "May help linear models; tree models generally need "
                            "no scaling."
                        ),
                        rows=rows,
                        status=RecommendationStatus.OPTIONAL,
                        compatibility=["linear"],
                        alternatives=["robust scaling", "no scaling for tree models"],
                    )
                )
            elif analyzer_name == "categorical" and classification.role.value in {
                "CATEGORICAL",
                "BOOLEAN",
                "HIGH_CARDINALITY",
            }:
                levels = stats.get("distinct_count")
                levels = (
                    int(levels)
                    if isinstance(levels, int) and not isinstance(levels, bool)
                    else None
                )
                rare_share = _number(stats.get("rare_row_share")) or 0.0
                if levels is not None and 1 < levels <= settings.one_hot_max_categories:
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="one_hot_encoding",
                            outputs=[
                                f"{_slug(name)}__one_hot[{i}]" for i in range(levels)
                            ],
                            explanation=(
                                f"Profile reports {levels} levels, within one-hot cap "
                                f"{settings.one_hot_max_categories}."
                            ),
                            references=[reference],
                            quality="profiled categorical cardinality",
                            sample_size=_sample_size(stats, rows),
                            confidence=0.75,
                            benefit=(
                                "One-hot preserves nominal levels; define unseen-"
                                "level handling."
                            ),
                            rows=rows,
                            status=RecommendationStatus.OPTIONAL,
                            compatibility=[
                                "linear",
                                "unknown categories must be handled",
                            ],
                            alternatives=["frequency encoding", "hashing"],
                        )
                    )
                elif levels is not None and levels > settings.one_hot_max_categories:
                    status = (
                        RecommendationStatus.REQUIRES_REVIEW
                        if levels >= settings.high_cardinality_threshold
                        else RecommendationStatus.OPTIONAL
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="frequency_encoding",
                            outputs=[f"{_slug(name)}__frequency"],
                            explanation=(
                                f"Cardinality {levels} exceeds one-hot cap; "
                                "frequency is bounded."
                            ),
                            references=[reference],
                            quality="categorical cardinality evidence",
                            sample_size=_sample_size(stats, rows),
                            confidence=0.65,
                            benefit=(
                                "Retains category prevalence; fit mapping on "
                                "train only."
                            ),
                            rows=rows,
                            status=status,
                            compatibility=[
                                "training-only fitted statistics",
                                "unseen values require a fallback",
                            ],
                            alternatives=["hashing", "review or exclude"],
                        )
                    )
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="bounded_hashing_encoding",
                            outputs=[
                                f"{_slug(name)}__hash_{index:03d}"
                                for index in range(settings.hashing_output_features)
                            ],
                            explanation=(
                                f"{levels} levels exceed one-hot cap; hashing is "
                                "bounded but collides."
                            ),
                            references=[reference],
                            quality="categorical cardinality evidence",
                            sample_size=_sample_size(stats, rows),
                            confidence=0.5,
                            benefit=(
                                "Fixed width limits size; review collision behavior."
                            ),
                            rows=rows,
                            status=RecommendationStatus.REQUIRES_REVIEW,
                            compatibility=[
                                "fixed bucket count must be configured",
                                "collision risk",
                            ],
                            alternatives=["frequency encoding", "review or exclude"],
                        )
                    )
                    if levels >= settings.high_cardinality_threshold:
                        add(
                            _recommendation(
                                sources=[name],
                                transformation="high_cardinality_review",
                                outputs=[f"{_slug(name)}__review_only"],
                                explanation=(
                                    f"{levels} levels may indicate an identifier; "
                                    "no encoding selected."
                                ),
                                references=[reference],
                                quality="categorical cardinality evidence",
                                sample_size=_sample_size(stats, rows),
                                confidence=0.7,
                                benefit=(
                                    "Review whether this field is a predictor or "
                                    "identifier."
                                ),
                                rows=rows,
                                status=RecommendationStatus.REQUIRES_REVIEW,
                                compatibility=["no feature generated until approved"],
                                alternatives=[
                                    "exclude",
                                    "frequency encoding",
                                    "hashing",
                                ],
                            )
                        )
                if rare_share > 0:
                    add(
                        _recommendation(
                            sources=[name],
                            transformation="rare_category_grouping",
                            outputs=[f"{_slug(name)}__rare_grouped"],
                            explanation=(
                                f"EDA reports {rare_share:.3%} rows in rare categories."
                            ),
                            references=[reference],
                            quality="dataset-wide exploratory category summary",
                            sample_size=_sample_size(stats, rows),
                            confidence=0.6,
                            benefit=(
                                "Grouping may reduce width; fit thresholds on "
                                "train only."
                            ),
                            rows=rows,
                            status=RecommendationStatus.OPTIONAL,
                            compatibility=["training-only category threshold"],
                            alternatives=["frequency encoding"],
                        )
                    )
            elif (
                analyzer_name == "datetime" and classification.role.value == "DATETIME"
            ):
                ambiguous = bool(stats.get("ambiguous_format"))
                parse_formats = stats.get("parse_formats", [])
                recorded_formats = (
                    [str(value) for value in parse_formats if isinstance(value, str)]
                    if isinstance(parse_formats, list)
                    else []
                )
                datetime_compatibility = [
                    str(
                        stats.get(
                            "timezone_policy", "timezone behavior requires review"
                        )
                    ),
                    "timestamp availability and prediction-time semantics "
                    "must be reviewed",
                    "recorded parse formats: " + ", ".join(recorded_formats),
                    "ambiguous formats require user resolution"
                    if ambiguous
                    else "discovery does not guess parser formats",
                ]
                outputs = [
                    f"{_slug(name)}__{part}" for part in ("year", "month", "weekday")
                ]
                add(
                    _recommendation(
                        sources=[name],
                        transformation="datetime_components",
                        outputs=outputs,
                        explanation=(
                            "EDA supports calendar parts; naive timestamps gain "
                            "no timezone."
                        ),
                        references=[reference],
                        quality="datetime analyzer evidence",
                        sample_size=_sample_size(stats, rows),
                        confidence=0.7,
                        benefit=(
                            "Calendar parts may expose seasonality; gain is unmeasured."
                        ),
                        rows=rows,
                        status=RecommendationStatus.REQUIRES_REVIEW,
                        compatibility=datetime_compatibility,
                        alternatives=[
                            "cyclical month encoding",
                            "retain source timestamp",
                        ],
                    )
                )
                add(
                    _recommendation(
                        sources=[name],
                        transformation="cyclical_month_encoding",
                        outputs=[
                            f"{_slug(name)}__month_sin",
                            f"{_slug(name)}__month_cos",
                        ],
                        explanation=(
                            "Cyclical month features preserve December-to-January "
                            "adjacency."
                        ),
                        references=[reference],
                        quality="datetime analyzer evidence",
                        sample_size=_sample_size(stats, rows),
                        confidence=0.55,
                        benefit=(
                            "May preserve annual adjacency; predictive gain is "
                            "unmeasured."
                        ),
                        rows=rows,
                        status=RecommendationStatus.REQUIRES_REVIEW
                        if ambiguous
                        else RecommendationStatus.OPTIONAL,
                        compatibility=datetime_compatibility,
                        alternatives=[
                            "calendar month category",
                            "no cyclical encoding",
                        ],
                    )
                )

    for name, classification in sorted(classifications.items()):
        if classification.role.value != "IDENTIFIER" or name not in considered:
            continue
        candidates.append(
            _recommendation(
                sources=[name],
                transformation="identifier_role_review",
                outputs=[f"{_slug(name)}__review_only"],
                explanation=(
                    "The classifier marks this field identifier-like; review its "
                    "prediction-time meaning before inclusion."
                ),
                references=[f"classification:{name}"],
                quality="existing column classification",
                sample_size=rows,
                confidence=classification.confidence,
                benefit="Review may establish a legitimate entity-level use.",
                rows=rows,
                status=RecommendationStatus.REQUIRES_REVIEW,
                compatibility=["no feature generated until separately approved"],
                alternatives=["exclude source", "review domain semantics"],
            )
        )

    correlation = analyses.get("correlation")
    interactions_added = 0
    if correlation is not None:
        association = correlation.columns.get("associations", {})
        items = association.get("items", []) if isinstance(association, Mapping) else []
        for item in items:
            if interactions_added >= settings.max_interactions or not isinstance(
                item, Mapping
            ):
                break
            left, right = item.get("left"), item.get("right")
            value = _number(item.get("value"))
            if not isinstance(left, str) or not isinstance(right, str) or value is None:
                continue
            if left not in classifications or right not in classifications:
                continue
            if (
                classifications[left].role.value != "NUMERICAL"
                or classifications[right].role.value != "NUMERICAL"
            ):
                continue
            if abs(value) < 0.2 or abs(value) >= 0.95:
                continue
            interactions_added += 1
            add(
                _recommendation(
                    sources=[left, right],
                    transformation="numeric_product_interaction",
                    outputs=[f"{_slug(left)}__x__{_slug(right)}"],
                    explanation=(
                        f"Association {item.get('measure')}={value:.4g} on "
                        f"{item.get('pairwise_rows')} pairs motivates exploration only."
                    ),
                    references=["eda:correlation:associations"],
                    quality=str(item.get("mode", "sampled association")),
                    sample_size=int(item["pairwise_rows"])
                    if isinstance(item.get("pairwise_rows"), int)
                    else None,
                    confidence=0.45,
                    benefit=(
                        "A product may represent interaction; model gain is unmeasured."
                    ),
                    rows=rows,
                    status=RecommendationStatus.OPTIONAL,
                    compatibility=[
                        "numeric sources",
                        "feature availability must be reviewed",
                    ],
                    alternatives=["bounded binning", "no interaction"],
                )
            )
            if interactions_added < settings.max_interactions:
                interactions_added += 1
                add(
                    _recommendation(
                        sources=[left, right],
                        transformation="numeric_difference_interaction",
                        outputs=[f"{_slug(left)}__minus__{_slug(right)}"],
                        explanation=(
                            "Bounded association screen selected pair "
                            f"({item.get('measure')}="
                            f"{value:.4g}); units and semantics are unknown."
                        ),
                        references=["eda:correlation:associations"],
                        quality=str(item.get("mode", "sampled association")),
                        sample_size=int(item["pairwise_rows"])
                        if isinstance(item.get("pairwise_rows"), int)
                        else None,
                        confidence=0.35,
                        benefit=(
                            "Difference may capture relative magnitude if units "
                            "match; unmeasured."
                        ),
                        rows=rows,
                        status=RecommendationStatus.REQUIRES_REVIEW,
                        compatibility=["human review of units and semantics"],
                        alternatives=["product interaction", "no interaction"],
                    )
                )

    memory_limit = min(
        settings.max_additional_memory_mb * 1024**2,
        int(budget.memory_gb * 1024**3 * 0.1),
    )
    candidates = [
        _rank_with_budget(candidate, memory_limit) for candidate in candidates
    ]
    ranked = sorted(candidates, key=_rank_key)
    bounded: list[Recommendation] = []
    used_width = 0
    used_memory = 0
    used_seconds = 0.0
    for candidate in ranked:
        if (
            used_width + candidate.dimensionality > settings.max_generated_width
            or used_memory + candidate.estimated_memory_bytes > memory_limit
            or used_seconds + candidate.estimated_compute_seconds
            > budget.time_minutes * 60
        ):
            rejected.append(
                candidate.model_copy(
                    update={
                        "status": RecommendationStatus.REJECTED,
                        "rejection_reason": (
                            "combined recommendations exceed configured width, "
                            "memory, or time cap"
                        ),
                    }
                )
            )
            continue
        bounded.append(candidate)
        used_width += candidate.dimensionality
        used_memory += candidate.estimated_memory_bytes
        used_seconds += candidate.estimated_compute_seconds
    candidates = bounded

    if len(candidates) > settings.max_recommendations:
        ranked = sorted(candidates, key=_rank_key)
        rejected.extend(
            item.model_copy(
                update={
                    "status": RecommendationStatus.REJECTED,
                    "rejection_reason": "recommendation output cap exceeded",
                }
            )
            for item in ranked[settings.max_recommendations :]
        )
        candidates = ranked[: settings.max_recommendations]
    else:
        candidates.sort(key=_rank_key)
    candidates.sort(key=_rank_key)
    rejected = [_rank_with_budget(candidate, memory_limit) for candidate in rejected]
    rejected.sort(key=lambda item: item.recommendation_id)
    for recommendation in [*candidates, *rejected]:
        if ledger is not None:
            ledger.record(
                stage="feature_discovery",
                subject=recommendation.recommendation_id,
                decision=recommendation.status.value,
                reasons=[recommendation.explanation]
                if recommendation.rejection_reason is None
                else [recommendation.explanation, recommendation.rejection_reason],
                evidence={
                    "source_columns": recommendation.source_columns,
                    "transformation": recommendation.transformation,
                    "evidence_references": recommendation.evidence_references,
                    "evidence_quality": recommendation.evidence_quality,
                    "sample_size": recommendation.evidence_sample_size,
                    "estimated_memory_bytes": recommendation.estimated_memory_bytes,
                    "estimated_compute_seconds": (
                        recommendation.estimated_compute_seconds
                    ),
                    "leakage_risk": recommendation.leakage_risk.value,
                    "leakage_evidence": recommendation.leakage_evidence,
                    "ranking_factors": recommendation.ranking_factors,
                    "approval_required": recommendation.approval_required,
                },
                confidence=recommendation.confidence,
                alternatives=recommendation.alternatives,
                overridable=True,
            )
    payload = {
        "schema_version": 1,
        "dataset_fingerprint": dataset_fingerprint,
        "schema_fingerprint": schema_fingerprint,
        "source_analysis_identity": _canonical_hash(bundle.model_dump(mode="json")),
        "configuration_identity": _canonical_hash(
            {
                "discovery": settings.model_dump(mode="json"),
                "resource_budget": budget.model_dump(mode="json"),
            }
        ),
        "rows": rows,
        "source_partition": "dataset_wide_exploratory",
        "recommendations": [item.model_dump(mode="json") for item in candidates],
        "rejected_candidates": [item.model_dump(mode="json") for item in rejected],
        "resource_estimates": {
            "max_additional_memory_bytes": min(
                settings.max_additional_memory_mb * 1024**2,
                int(budget.memory_gb * 1024**3 * 0.1),
            ),
            "configured_memory_gb": budget.memory_gb,
            "considered_source_columns": len(considered),
            "omitted_source_columns": max(0, len(all_names) - len(considered)),
            "max_generated_width": settings.max_generated_width,
            "estimated_selected_width": sum(item.dimensionality for item in candidates),
            "estimated_selected_memory_bytes": sum(
                item.estimated_memory_bytes for item in candidates
            ),
            "estimated_selected_compute_seconds": sum(
                item.estimated_compute_seconds for item in candidates
            ),
        },
        "provenance": {
            "eda_config_hash": bundle.config_hash,
            "analyzer_versions": {
                item.analyzer: item.version for item in bundle.results
            },
            "analyzer_states": {
                item.analyzer: {
                    "status": item.status.value,
                    "mode": item.mode.value,
                    "failure_reason": item.failure_reason,
                }
                for item in bundle.results
            },
            "classification_identity": _canonical_hash(raw_classifications),
            "ledger_source_identity": _canonical_hash(
                evidence.get("ledger", [])
                if isinstance(evidence.get("ledger", []), list)
                else []
            ),
            "ledger_source_entries": len(evidence.get("ledger", []))
            if isinstance(evidence.get("ledger"), list)
            else 0,
            "training_partition_evidence_available": False,
            "validation_or_test_accessed": False,
            "transforms_fitted": False,
            "models_trained": False,
        },
    }
    identity = _canonical_hash(payload)
    serialized = json.dumps(
        {**payload, "artifact_identity": identity},
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return FeatureRecommendationArtifact.model_validate_json(serialized)


def _rank_key(item: Recommendation) -> tuple[float, str]:
    """Transparent factor arithmetic: evidence + hypothesis minus risk/cost."""
    factors = item.ranking_factors
    score = (
        factors.get("evidence_strength", 0.0)
        + factors.get("benefit_hypothesis_strength", 0.0)
        - factors.get("leakage_penalty", 0.0)
        - factors.get("memory_penalty", 0.0)
        - factors.get("width_penalty", 0.0)
    )
    return (-score, item.recommendation_id)


def _rank_with_budget(item: Recommendation, memory_limit: int) -> Recommendation:
    factors = {
        **item.ranking_factors,
        "memory_penalty": round(
            min(item.estimated_memory_bytes / max(memory_limit, 1), 1.0), 6
        ),
    }
    factors["ranking_score"] = round(
        factors["evidence_strength"]
        + factors["benefit_hypothesis_strength"]
        - factors["leakage_penalty"]
        - factors["memory_penalty"]
        - factors["width_penalty"],
        6,
    )
    return item.model_copy(update={"ranking_factors": factors})


def _sample_size(stats: Mapping[str, Any], default: int) -> int | None:
    value = stats.get("sample_rows")
    return (
        int(value)
        if isinstance(value, int) and not isinstance(value, bool)
        else default
    )
