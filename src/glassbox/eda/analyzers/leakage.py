"""Bounded, review-only leakage screening on deterministic training samples."""

from __future__ import annotations

import fnmatch
import hashlib
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.feature_selection import (  # type: ignore[import-untyped]
    mutual_info_classif,
    mutual_info_regression,
)
from sklearn.metrics import (  # type: ignore[import-untyped]
    average_precision_score,
    r2_score,
)
from sklearn.tree import (  # type: ignore[import-untyped]
    DecisionTreeClassifier,
    DecisionTreeRegressor,
)

from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.models import (
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan
from glassbox.profiling.models import ColumnRole

_SAMPLE_ROWS = 20_000
_FEATURE_CAP = 30
_PROBE_CAP = 20
_CARDINALITY_CAP = 100
_ARITHMETIC_PAIR_CAP = 200


class LeakageAnalyzer:
    """Detect suspicious signals without changing feature eligibility."""

    name = "leakage"
    version = "3"
    requires = ("profile", "classification")
    roles = ()

    def estimate(self, context: AnalysisContext) -> Estimate:
        rows = min(
            context.profile.rows,
            max(
                1,
                min(
                    200_000,
                    int(context.config.get("leakage_sample_rows", _SAMPLE_ROWS)),
                ),
            ),
        )
        columns = min(
            max(context.profile.columns - 1, 0),
            max(
                1,
                min(30, int(context.config.get("leakage_max_features", _FEATURE_CAP))),
            ),
        )
        arithmetic_pairs = min(_ARITHMETIC_PAIR_CAP, columns * max(columns - 1, 0) // 2)
        seconds = 1.0 + rows * columns / 250_000 + rows * arithmetic_pairs / 2_000_000
        memory = 384 * 1024**2 + rows * max(columns, 1) * 24
        return Estimate(
            "SAMPLED",
            seconds,
            memory,
            columns,
            "bounded sample; training-only screening and validation probes",
        )

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        started = time.perf_counter()
        if context.target is None:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=plan.mode,
                failure_reason="Leakage screening requires --target",
            )
        if plan.mode.value == "SKIP":
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SKIPPED,
                mode=plan.mode,
                failure_reason=plan.reason,
            )
        target = context.target
        patterns = [str(value) for value in context.config.get("leakage_patterns", [])]
        roles = {item.name: item.role for item in context.classification}
        profiles = {item.name: item for item in context.profile.column_profiles}
        available = [name for name in plan.columns if name != target]
        original_order = {name: index for index, name in enumerate(available)}
        target_folded = target.casefold()

        def priority(name: str) -> tuple[int, int]:
            matched = target_folded in name.casefold() or any(
                fnmatch.fnmatchcase(name.casefold(), pattern.casefold())
                for pattern in patterns
            )
            profile = profiles.get(name)
            review_metadata = roles.get(name) in {
                ColumnRole.DATETIME,
                ColumnRole.IDENTIFIER,
            } or (profile is not None and (profile.unique_ratio or 0) >= 0.98)
            return (0 if matched else 1 if review_metadata else 2, original_order[name])

        feature_cap = max(
            1, min(30, int(context.config.get("leakage_max_features", _FEATURE_CAP)))
        )
        probe_cap = max(
            1, min(20, int(context.config.get("leakage_max_probes", _PROBE_CAP)))
        )
        sample_cap = max(
            1,
            min(200_000, int(context.config.get("leakage_sample_rows", _SAMPLE_ROWS))),
        )
        candidates = sorted(available, key=priority)[:feature_cap]
        if not candidates:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.WARNING,
                mode=plan.mode,
                failure_reason="No eligible feature columns were selected",
            )
        sample = context.engine.sample_columns(
            context.dataset_ref,
            min(1.0, sample_cap / max(context.profile.rows, 1)),
            int(context.config.get("leakage_seed", 42)),
            [*candidates, target],
        ).to_pandas()
        target_text = sample[target].astype("string").str.strip()
        sample = sample.loc[sample[target].notna() & target_text.ne("")].reset_index(
            drop=True
        )
        if len(sample) < 20:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.WARNING,
                mode=plan.mode,
                failure_reason=(
                    f"Only {len(sample)} non-null target rows in bounded sample"
                ),
            )
        problem = context.config.get("target_problem") or {}
        task = str(problem.get("task", "classification"))
        categorical = task != "regression"
        classes = [
            str(value)
            for value in (
                problem.get("classes")
                or sorted(sample[target].dropna().astype(str).unique().tolist())
            )
        ]
        if categorical and len(classes) < 2:
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.WARNING,
                mode=plan.mode,
                failure_reason="Bounded sample contains fewer than two target classes",
            )
        y = (
            sample[target]
            .astype("string")
            .str.strip()
            .map({label: index for index, label in enumerate(classes)})
            .to_numpy(dtype=np.int64)
            if categorical
            else pd.to_numeric(sample[target], errors="coerce").to_numpy(dtype=float)
        )
        if not categorical:
            valid = np.isfinite(y)
            sample = sample.loc[valid].reset_index(drop=True)
            y = y[valid]
        seed = int(context.config.get("leakage_seed", 42))
        order = np.random.default_rng(seed).permutation(len(y))
        train = order[: max(1, int(len(order) * 0.7))]
        valid = order[len(train) :]
        split_digest = hashlib.sha256()
        for identity_part in (
            context.dataset_hash.encode("utf-8"),
            target.encode("utf-8"),
            str(seed).encode("ascii"),
            len(sample).to_bytes(8, "big"),
            train.astype(np.int64, copy=False).tobytes(),
            valid.astype(np.int64, copy=False).tobytes(),
        ):
            split_digest.update(identity_part)
        split_identity = split_digest.hexdigest()
        approved = {
            str(value) for value in context.config.get("approved_exclusions", [])
        }
        findings: list[Finding] = []
        output: dict[str, dict[str, Any]] = {}
        probed = 0
        tier_seconds = {
            "tier_1_seconds": 0.0,
            "tier_2_seconds": 0.0,
            "tier_3_seconds": 0.0,
        }
        for index, name in enumerate(candidates):
            if time.monotonic() >= context.deadline:
                break
            series = sample[name]
            tier_started = time.perf_counter()
            role = roles.get(name)
            evidence: list[dict[str, Any]] = []
            lowered = name.casefold()
            target_folded = target.casefold()
            if target_folded in lowered or any(
                fnmatch.fnmatchcase(name.casefold(), pattern.casefold())
                for pattern in patterns
            ):
                evidence.append(
                    {
                        "method": "name_pattern",
                        "patterns": patterns,
                        "target_name_match": target_folded in lowered,
                    }
                )
            if (
                role == ColumnRole.IDENTIFIER
                or (profiles[name].unique_ratio or 0) >= 0.98
            ):
                evidence.append(
                    {
                        "method": "identifier_metadata",
                        "role": role.value if role else "UNKNOWN",
                        "unique_ratio": profiles[name].unique_ratio,
                    }
                )
            if role == ColumnRole.DATETIME:
                evidence.append(
                    {
                        "method": "datetime_metadata",
                        "reason": "Timestamp features require prediction-time review",
                    }
                )
            tier_seconds["tier_1_seconds"] += time.perf_counter() - tier_started
            tier_started = time.perf_counter()
            feature = _encode_feature(series, train)
            if feature is None:
                item_result = {
                    "eligible": name not in approved,
                    "approved_exclusion": name in approved,
                    "evidence": evidence,
                    "statistical": None,
                    "probe": None,
                    "screening_skipped": "categorical cardinality exceeds cap",
                    "suspicious": bool(evidence),
                }
                output[name] = item_result
                if evidence or name in approved:
                    findings.append(
                        Finding(
                            severity=Severity.WARNING,
                            code="suspicious_leakage_signal",
                            message=(
                                f"{name} requires review; bounded statistics were "
                                "skipped and no feature was automatically removed."
                            ),
                            columns=[name],
                            evidence={
                                "signals": evidence,
                                "screening_skipped": item_result["screening_skipped"],
                                "confidence": 0.65,
                                "requires_user_approval": name not in approved,
                                "approved_exclusion": name in approved,
                                "final_feature_eligibility": name not in approved,
                            },
                            recommendation=(
                                "Review feature timing and semantics; use --exclude "
                                "to apply an explicit exclusion."
                            ),
                        )
                    )
                context.ledger.record(
                    stage="leakage",
                    subject=name,
                    decision=(
                        "excluded_by_user"
                        if name in approved
                        else "eligible_with_review_warning"
                        if evidence
                        else "eligible_screen_skipped"
                    ),
                    reasons=["cardinality cap prevented bounded statistical screening"],
                    evidence={
                        "detection_tier": 1,
                        "signals": evidence,
                        "override": name in approved,
                        "final_feature_eligibility": name not in approved,
                        "sample_rows": len(sample),
                    },
                )
                tier_seconds["tier_2_seconds"] += time.perf_counter() - tier_started
                continue
            x, probe_x, discrete = feature
            train_valid = np.isfinite(x[train])
            train_rows = train[train_valid]
            x_train = x[train_rows]
            y_train = y[train_rows]
            statistical: dict[str, Any]
            if len(np.unique(x_train)) > 1 and len(y_train) > 5:
                try:
                    if categorical:
                        score = float(
                            mutual_info_classif(
                                x_train.reshape(-1, 1),
                                y_train,
                                discrete_features=discrete,
                                random_state=int(
                                    context.config.get("leakage_seed", 42)
                                ),
                            )[0]
                        )
                        entropy = float(
                            -sum(
                                (count / len(y_train)) * np.log(count / len(y_train))
                                for count in np.unique(y_train, return_counts=True)[1]
                            )
                        )
                        normalized = score / entropy if entropy > 0 else 0.0
                    else:
                        score = float(
                            mutual_info_regression(
                                x_train.reshape(-1, 1),
                                y_train,
                                discrete_features=discrete,
                                random_state=int(
                                    context.config.get("leakage_seed", 42)
                                ),
                            )[0]
                        )
                        normalized = score
                    if (
                        categorical
                        and discrete
                        and len(np.unique(x_train)) <= _CARDINALITY_CAP
                    ):
                        purity = _max_category_purity(x_train, y_train)
                        if purity >= 0.98:
                            evidence.append(
                                {
                                    "method": "category_target_mapping",
                                    "max_category_purity": purity,
                                    "training_rows": len(train_rows),
                                }
                            )
                    statistical = {
                        "mutual_information_nats": score,
                        "normalized_mutual_information": normalized
                        if categorical
                        else None,
                        "feature_discrete": discrete,
                        "training_rows": len(train_rows),
                    }
                    if (
                        categorical
                        and normalized
                        >= float(context.config.get("leakage_mi_threshold", 0.8))
                    ) or (not categorical and score >= 1.0):
                        evidence.append(
                            {"method": "training_partition_association", **statistical}
                        )
                except (ValueError, FloatingPointError):
                    statistical = {
                        "unsupported": (
                            "association estimator rejected degenerate feature"
                        )
                    }
            else:
                statistical = {
                    "undefined": (
                        "constant feature or insufficient training observations"
                    )
                }
            missing = series.isna().to_numpy(dtype=np.int8)
            if categorical and len(np.unique(missing[train])) > 1:
                missing_mi = float(
                    mutual_info_classif(
                        missing[train].reshape(-1, 1),
                        y[train],
                        discrete_features=True,
                        random_state=int(context.config.get("leakage_seed", 42)),
                    )[0]
                )
                target_entropy = float(
                    -sum(
                        (count / len(train)) * np.log(count / len(train))
                        for count in np.unique(y[train], return_counts=True)[1]
                    )
                )
                missing_nmi = missing_mi / target_entropy if target_entropy > 0 else 0.0
                statistical["missingness_normalized_mi"] = missing_nmi
                if missing_nmi >= float(
                    context.config.get("leakage_mi_threshold", 0.8)
                ):
                    evidence.append(
                        {
                            "method": "predictive_missingness_pattern",
                            "normalized_mutual_information": missing_nmi,
                            "training_rows": len(train),
                        }
                    )
            tier_seconds["tier_2_seconds"] += time.perf_counter() - tier_started
            probe_result: dict[str, Any] | None = None
            tier_started = time.perf_counter()
            valid_rows = valid[np.isfinite(x[valid])]
            train_has_classes = len(np.unique(y_train)) >= 2
            if (
                index < probe_cap
                and len(valid_rows) >= 10
                and len(train_rows) >= 20
                and (not categorical or train_has_classes)
            ):
                try:
                    if categorical:
                        estimator = DecisionTreeClassifier(
                            max_depth=1,
                            random_state=int(context.config.get("leakage_seed", 42)),
                        )
                        estimator.fit(probe_x[train_rows], y_train)
                        if len(classes) == 2:
                            probability = estimator.predict_proba(probe_x[valid_rows])
                            positive_label = str(
                                problem.get("positive_class") or classes[-1]
                            )
                            positive_code = (
                                classes.index(positive_label)
                                if positive_label in classes
                                else len(classes) - 1
                            )
                            positive = y[valid_rows] == positive_code
                            class_position = int(
                                np.flatnonzero(estimator.classes_ == positive_code)[0]
                            )
                            metric = float(
                                average_precision_score(
                                    positive, probability[:, class_position]
                                )
                            )
                            baseline = float(np.mean(positive))
                            metric_name = "average_precision"
                        else:
                            prediction = estimator.predict(probe_x[valid_rows])
                            metric = float(np.mean(prediction == y[valid_rows]))
                            baseline = float(
                                max(
                                    np.mean(y[valid_rows] == value)
                                    for value in np.unique(y[valid_rows])
                                )
                            )
                            metric_name = "accuracy"
                    else:
                        estimator = DecisionTreeRegressor(
                            max_depth=1,
                            random_state=int(context.config.get("leakage_seed", 42)),
                        )
                        estimator.fit(probe_x[train_rows], y_train)
                        prediction = estimator.predict(probe_x[valid_rows])
                        metric = float(r2_score(y[valid_rows], prediction))
                        baseline = 0.0
                        metric_name = "r2"
                    lift = metric - baseline
                    probe_result = {
                        "metric": metric_name,
                        "validation_score": metric,
                        "baseline_score": baseline,
                        "lift": lift,
                        "train_rows": len(train_rows),
                        "validation_rows": len(valid_rows),
                        "seed": seed,
                        "split_identity": split_identity,
                    }
                    probed += 1
                    if lift >= float(context.config.get("leakage_probe_lift", 0.15)):
                        evidence.append(
                            {
                                "method": "single_feature_validation_probe",
                                **probe_result,
                            }
                        )
                except (ValueError, FloatingPointError) as exc:
                    probe_result = {"error": f"{type(exc).__name__}: {exc}"}
            tier_seconds["tier_3_seconds"] += time.perf_counter() - tier_started
            suspicious = bool(evidence)
            output[name] = {
                "eligible": name not in approved,
                "approved_exclusion": name in approved,
                "evidence": evidence,
                "statistical": statistical,
                "probe": probe_result,
                "suspicious": suspicious,
            }
            if suspicious or name in approved:
                severity = (
                    Severity.CRITICAL
                    if any(
                        item["method"] == "single_feature_validation_probe"
                        for item in evidence
                    )
                    else Severity.WARNING
                )
                findings.append(
                    Finding(
                        severity=severity,
                        code="suspicious_leakage_signal",
                        message=(
                            f"{name} has review-worthy leakage signals; no feature "
                            "was automatically removed."
                        ),
                        columns=[name],
                        evidence={
                            "tier_methods": sorted(
                                {item["method"] for item in evidence}
                            ),
                            "signals": evidence,
                            "confidence": 0.65 if evidence else 1.0,
                            "requires_user_approval": name not in approved,
                            "approved_exclusion": name in approved,
                            "final_feature_eligibility": name not in approved,
                        },
                        recommendation=(
                            "Review feature timing and semantics; use --exclude "
                            "to apply an explicit exclusion."
                        ),
                    )
                )
            context.ledger.record(
                stage="leakage",
                subject=name,
                decision="excluded_by_user"
                if name in approved
                else "eligible_with_review_warning"
                if suspicious
                else "eligible_no_signal",
                reasons=[
                    "explicit user-approved exclusion"
                    if name in approved
                    else "bounded three-tier leakage screen; no auto-exclusion"
                ],
                evidence={
                    "detection_tier": 3
                    if probed and probe_result and probe_result.get("lift", 0) >= 0.15
                    else 2
                    if statistical
                    else 1,
                    "signals": evidence,
                    "override": name in approved,
                    "final_feature_eligibility": name not in approved,
                    "sample_rows": len(sample),
                    "screened_train_rows": len(train),
                    "probe_rows": len(valid),
                    "split_identity": split_identity,
                },
            )
        arithmetic_relations: list[dict[str, Any]] = []
        arithmetic_pairs_checked = 0
        if not categorical and time.monotonic() < context.deadline:
            arithmetic_relations, arithmetic_pairs_checked = (
                _find_numeric_arithmetic_relations(
                    sample,
                    target,
                    [name for name in candidates if name not in approved],
                    pair_cap=max(
                        1,
                        min(
                            _ARITHMETIC_PAIR_CAP,
                            int(
                                context.config.get(
                                    "leakage_arithmetic_pair_cap",
                                    _ARITHMETIC_PAIR_CAP,
                                )
                            ),
                        ),
                    ),
                )
            )
            for relation in arithmetic_relations:
                relation_columns = [
                    target,
                    str(relation["left"]),
                    str(relation["right"]),
                ]
                findings.append(
                    Finding(
                        severity=Severity.CRITICAL,
                        code="target_arithmetic_identity",
                        message=(
                            "A bounded numeric feature pair reproduces the selected "
                            "target through an arithmetic identity."
                        ),
                        columns=relation_columns,
                        evidence={
                            **relation,
                            "requires_user_approval": True,
                            "final_feature_eligibility": True,
                        },
                        recommendation=(
                            "Review feature timing and the recorded identity. "
                            "Explicitly exclude one or more source columns when "
                            "they would not be available at prediction time, then "
                            "acknowledge the leakage finding before approval."
                        ),
                    )
                )
                context.ledger.record(
                    stage="leakage",
                    subject=f"{relation['left']} and {relation['right']} → {target}",
                    decision="target_arithmetic_identity_requires_review",
                    reasons=[
                        "bounded numeric sample matched a pairwise arithmetic identity"
                    ],
                    evidence={
                        **relation,
                        "target": target,
                        "requires_user_approval": True,
                        "final_feature_eligibility": True,
                        "override": False,
                    },
                )
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.WARNING if findings else AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns=output,
            findings=findings,
            timings={
                "wall_seconds": time.perf_counter() - started,
                **tier_seconds,
                "features_screened": float(len(output)),
                "probes_executed": float(probed),
                "sample_rows": float(len(sample)),
                "arithmetic_pairs_checked": float(arithmetic_pairs_checked),
            },
            columns_analyzed=len(output),
            columns_skipped={
                name: "feature or time cap reached"
                for name in candidates[len(output) :]
            },
        )


def _find_numeric_arithmetic_relations(
    sample: pd.DataFrame,
    target: str,
    candidates: list[str],
    *,
    pair_cap: int,
) -> tuple[list[dict[str, Any]], int]:
    """Find near-exact pairwise sums/differences in a bounded numeric sample.

    This is a review signal only. It never changes feature eligibility. The
    candidate and pair caps keep work predictable for wide datasets.
    """
    target_values = pd.to_numeric(sample[target], errors="coerce").to_numpy(dtype=float)
    numeric_names = [
        name
        for name in candidates
        if name in sample
        and pd.api.types.is_numeric_dtype(sample[name].dtype)
        and not pd.api.types.is_bool_dtype(sample[name].dtype)
    ]
    numeric_values = {
        name: pd.to_numeric(sample[name], errors="coerce").to_numpy(dtype=float)
        for name in numeric_names
    }
    matches_found: list[dict[str, Any]] = []
    pairs_checked = 0
    minimum_rows = max(20, int(len(sample) * 0.25))
    for left_index, left in enumerate(numeric_names):
        for right in numeric_names[left_index + 1 :]:
            if pairs_checked >= pair_cap:
                return matches_found, pairs_checked
            pairs_checked += 1
            left_values = numeric_values[left]
            right_values = numeric_values[right]
            valid = (
                np.isfinite(target_values)
                & np.isfinite(left_values)
                & np.isfinite(right_values)
            )
            valid_rows = int(np.count_nonzero(valid))
            if valid_rows < minimum_rows:
                continue
            comparisons = (
                (f"{left} + {right}", left_values + right_values),
                (f"{left} - {right}", left_values - right_values),
                (f"{right} - {left}", right_values - left_values),
            )
            for expression, derived in comparisons:
                exact_matches = np.isclose(
                    target_values[valid],
                    derived[valid],
                    rtol=1e-10,
                    atol=1e-12,
                )
                matched_rows = int(np.count_nonzero(exact_matches))
                match_fraction = matched_rows / valid_rows
                if match_fraction >= 0.995:
                    matches_found.append(
                        {
                            "method": "pairwise_numeric_arithmetic_identity",
                            "expression": expression,
                            "left": left,
                            "right": right,
                            "matched_rows": matched_rows,
                            "compared_rows": valid_rows,
                            "sample_rows": len(sample),
                            "match_fraction": match_fraction,
                            "tolerance": {"relative": 1e-10, "absolute": 1e-12},
                        }
                    )
    matches_found.sort(
        key=lambda item: (
            -float(item["match_fraction"]),
            -int(item["matched_rows"]),
            str(item["expression"]),
        )
    )
    return matches_found, pairs_checked


def _encode_feature(
    series: pd.Series, train: np.ndarray[Any, Any]
) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any], bool] | None:
    """Encode one bounded feature; category maps are learned on training rows."""
    if pd.api.types.is_numeric_dtype(series.dtype) and not pd.api.types.is_bool_dtype(
        series.dtype
    ):
        values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float, copy=True)
        finite = values[train][np.isfinite(values[train])]
        fill = float(np.median(finite)) if len(finite) else 0.0
        values[~np.isfinite(values)] = fill
        return values, values.reshape(-1, 1), False
    text = series.astype("string").fillna("<MISSING>")
    levels = sorted(text.iloc[train].unique().tolist())
    if len(levels) > _CARDINALITY_CAP:
        return None
    mapping = {value: index for index, value in enumerate(levels)}
    values = text.map(mapping).fillna(-1).to_numpy(dtype=float)
    matrix = np.column_stack(
        [text.eq(level).to_numpy(dtype=np.float32) for level in levels]
    )
    return values, matrix, True


def _max_category_purity(x: np.ndarray[Any, Any], y: np.ndarray[Any, Any]) -> float:
    return max(
        float(np.max(np.bincount(y[x == value].astype(int))) / np.sum(x == value))
        for value in np.unique(x)
    )
