"""Training-only, bounded feature selection evidence and recommendations."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

import numpy as np
from scipy import sparse  # type: ignore[import-untyped]
from sklearn.feature_selection import (  # type: ignore[import-untyped]
    chi2,
    f_classif,
    f_regression,
    mutual_info_classif,
    mutual_info_regression,
)
from sklearn.metrics import (  # type: ignore[import-untyped]
    accuracy_score,
    average_precision_score,
    f1_score,
    mean_absolute_error,
    r2_score,
    roc_auc_score,
)

from glassbox.core.budget import ResourceBudget
from glassbox.features.selection_models import (
    FeatureSelectionArtifact,
    SelectionConfig,
    selection_config_identity,
    with_artifact_identity,
)
from glassbox.ledger.ledger import Ledger

ProblemType = Literal[
    "binary_classification", "multiclass_classification", "regression"
]


def _matrix(
    value: Any,
    *,
    policy: str,
    row_indices: np.ndarray[Any, Any] | None = None,
    column_indices: list[int] | None = None,
) -> np.ndarray[Any, Any] | sparse.csr_matrix:
    if sparse.issparse(value):
        matrix = value
        if row_indices is not None:
            matrix = matrix[row_indices]
        if column_indices is not None:
            matrix = matrix[:, column_indices]
        matrix = sparse.csr_matrix(matrix, dtype=np.float64)
        if matrix.data.size and not np.isfinite(matrix.data).all():
            if policy == "error":
                raise ValueError("feature matrix contains non-finite values")
            matrix.data[~np.isfinite(matrix.data)] = 0.0
            matrix.eliminate_zeros()
        return matrix
    matrix = np.asarray(value)
    if matrix.ndim != 2 or matrix.dtype.kind not in "iufb":
        raise ValueError("training features must be a two-dimensional numeric matrix")
    if row_indices is not None and column_indices is not None:
        matrix = matrix[np.ix_(row_indices, column_indices)]
    elif row_indices is not None:
        matrix = matrix[row_indices]
    elif column_indices is not None:
        matrix = matrix[:, column_indices]
    matrix = np.asarray(matrix, dtype=np.float64)
    if not np.isfinite(matrix).all():
        if policy == "error":
            raise ValueError("feature matrix contains non-finite values")
        matrix = np.nan_to_num(matrix, nan=0.0, posinf=0.0, neginf=0.0)
    return matrix


def _column(
    matrix: np.ndarray[Any, Any] | sparse.csr_matrix, index: int
) -> np.ndarray[Any, Any]:
    if sparse.issparse(matrix):
        return np.asarray(
            cast(Any, matrix).getcol(index).toarray(), dtype=np.float64
        ).reshape(-1)
    return np.asarray(matrix[:, index], dtype=np.float64).reshape(-1)


def _sampled_source_column(
    matrix: Any, rows: np.ndarray[Any, Any], column: int
) -> np.ndarray[Any, Any]:
    if sparse.issparse(matrix):
        sample = matrix[rows, :][:, [column]]
    else:
        sample = np.asarray(matrix)[rows, column].reshape(-1, 1)
    return (
        _column(sample, 0)
        if sparse.issparse(sample)
        else np.asarray(sample).reshape(-1)
    )


def _finite(value: float) -> float | None:
    return float(value) if math.isfinite(float(value)) else None


def _pearson(left: np.ndarray[Any, Any], right: np.ndarray[Any, Any]) -> float | None:
    if len(left) < 2 or np.var(left) == 0 or np.var(right) == 0:
        return None
    result = float(np.corrcoef(left, right)[0, 1])
    return max(-1.0, min(1.0, result)) if math.isfinite(result) else None


def _row_subset(rows: int, cap: int, seed: int) -> np.ndarray[Any, Any]:
    if rows <= cap:
        return np.arange(rows, dtype=np.int64)
    return np.sort(np.random.default_rng(seed).choice(rows, cap, replace=False))


def select_features(
    X_train: Any,
    y_train: Sequence[Any] | np.ndarray[Any, Any],
    *,
    feature_names: Sequence[str],
    lineage: Sequence[Mapping[str, Any]],
    dataset_fingerprint: str,
    transformation_state_identity: str,
    partition_identity: str,
    target_column: str,
    problem_type: ProblemType,
    config: SelectionConfig | None = None,
    resource_budget: ResourceBudget,
    ledger: Ledger | None = None,
    fitted_estimator: Any | None = None,
    X_validation: Any | None = None,
    y_validation: Sequence[Any] | np.ndarray[Any, Any] | None = None,
) -> FeatureSelectionArtifact:
    """Analyze only caller-supplied training rows; validation is diagnostic-only.

    There is intentionally no test-data parameter. Validation rows are consulted
    solely by the separately requested permutation diagnostic and never affect
    variance, redundancy, scores, or recommendations.
    """
    config = config or SelectionConfig()
    started = time.perf_counter()
    if len(dataset_fingerprint) != 64 or len(transformation_state_identity) != 64:
        raise ValueError("dataset and transformation identities must be SHA-256 hex")
    try:
        bytes.fromhex(dataset_fingerprint)
        bytes.fromhex(transformation_state_identity)
    except ValueError as exc:
        raise ValueError(
            "dataset and transformation identities must be SHA-256 hex"
        ) from exc
    raw_shape = getattr(X_train, "shape", None)
    if raw_shape is None or len(raw_shape) != 2:
        raise ValueError("training features must be a two-dimensional matrix")
    rows, columns = int(raw_shape[0]), int(raw_shape[1])
    labels = np.asarray(y_train)
    if labels.ndim != 1 or len(labels) != rows:
        raise ValueError(
            "training labels must be one-dimensional and match training rows"
        )
    if rows == 0 or pd_is_null(labels):
        raise ValueError("training labels must be non-empty and non-null")
    if problem_type == "regression" and labels.dtype.kind not in "iuf":
        raise ValueError("regression labels must be numeric")
    if problem_type == "regression" and not np.isfinite(labels).all():
        raise ValueError("regression labels must be finite")
    if problem_type != "regression" and np.unique(labels).size < 2:
        raise ValueError(
            "classification selection requires at least two training classes"
        )
    names = list(feature_names)
    if len(names) != columns or len(set(names)) != len(names):
        raise ValueError("feature names must uniquely match matrix columns")
    if target_column in names:
        raise ValueError("target column cannot be included as a selected feature")
    if any(not isinstance(name, str) or not name for name in names):
        raise ValueError("feature names must be non-empty strings")
    lineage_by_name = {str(item.get("output_name")): dict(item) for item in lineage}
    if len(lineage_by_name) != len(lineage) or set(lineage_by_name) != set(names):
        raise ValueError("feature lineage must uniquely match matrix feature names")
    if any(
        not isinstance(item.get("source_columns"), list)
        or not item.get("source_columns")
        or any(
            not isinstance(source, str) or not source
            for source in item.get("source_columns", [])
        )
        for item in lineage_by_name.values()
    ):
        raise ValueError("each feature lineage record requires source column names")
    if any(
        target_column in item.get("source_columns", [])
        for item in lineage_by_name.values()
    ):
        raise ValueError("target-derived columns cannot be selected as predictors")
    lineage_size = 0
    for record in lineage_by_name.values():
        try:
            lineage_size += len(
                json.dumps(
                    record,
                    sort_keys=True,
                    ensure_ascii=False,
                    allow_nan=False,
                ).encode()
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("feature lineage must contain finite JSON values") from exc
        if lineage_size > config.max_output_bytes:
            raise ValueError("feature lineage exceeds configured output size limit")
    if any(item.get("source_excluded") is True for item in lineage_by_name.values()):
        # Preserve the excluded feature in evidence, but it cannot obtain a
        # retention recommendation from target association scores.
        excluded_names = {
            name
            for name, item in lineage_by_name.items()
            if item.get("source_excluded") is True
        }
    else:
        excluded_names = set()
    if columns > config.max_features:
        evaluated = sorted(range(columns), key=lambda i: names[i])[
            : config.max_features
        ]
        # Keep matrix order stable after deterministic cap selection.
        evaluated.sort()
    else:
        evaluated = list(range(columns))
    if not evaluated:
        raise ValueError("no features are eligible under the configured feature cap")
    selected_names = [names[i] for i in evaluated]
    row_indices = _row_subset(rows, config.max_samples, config.random_seed)
    labels_sample = labels[row_indices]
    sample_class_error = (
        problem_type != "regression" and np.unique(labels_sample).size < 2
    )
    # Project columns without converting sparse inputs to dense.
    sampled_rows = min(rows, config.max_samples)
    sampled_dense_bytes = sampled_rows * len(evaluated) * 8
    # MI with continuous columns requires a dense matrix in sklearn. This
    # conversion is explicit, capped by rows/features, and included in admission.
    scoring_bytes = (
        sampled_dense_bytes
        if sparse.issparse(X_train) and config.univariate_method == "mutual_information"
        else 0
    )
    sparse_copy_bytes = 0
    if sparse.issparse(X_train):
        sparse_source = cast(Any, X_train)
        sparse_copy_bytes = int(
            sparse_source.data.nbytes
            + sparse_source.indices.nbytes
            + sparse_source.indptr.nbytes
        )
    diagnostic_matrix = (
        X_validation if config.importance_partition == "validation" else X_train
    )
    diagnostic_rows = int(getattr(diagnostic_matrix, "shape", (0,))[0] or 0)
    diagnostic_columns = int(getattr(diagnostic_matrix, "shape", (0, 0))[1] or 0)
    diagnostic_bytes = (
        min(diagnostic_rows, config.max_samples) * diagnostic_columns * 8
        if config.enable_permutation_importance
        else 0
    )
    estimated_preflight = (
        sampled_dense_bytes
        + sparse_copy_bytes
        + scoring_bytes
        + diagnostic_bytes
        + sampled_rows * 8 * 4
    )
    preflight_limit = int(resource_budget.memory_gb * 1024**3 * 0.70)
    if estimated_preflight > preflight_limit:
        raise MemoryError(
            f"selection preflight estimate {estimated_preflight} bytes exceeds "
            f"70% budget limit {preflight_limit} bytes"
        )
    matrix = _matrix(
        X_train,
        policy=config.non_finite_policy,
        row_indices=row_indices,
        column_indices=evaluated,
    )
    n_rows, n_features = matrix.shape
    if sparse.issparse(matrix):
        means = np.asarray(matrix.mean(axis=0)).reshape(-1)
        squares = np.asarray(
            cast(Any, matrix).multiply(cast(Any, matrix)).mean(axis=0)
        ).reshape(-1)
        variances = np.maximum(0.0, squares - means * means)
    else:
        variances = np.var(matrix, axis=0)
    if not np.isfinite(variances).all():
        raise ValueError("training feature variance overflowed or is undefined")
    binary_prevalence: list[float | None] = []
    feature_results: list[dict[str, Any]] = []
    skipped_methods: list[dict[str, str]] = []
    preferred_order = {name: index for index, name in enumerate(selected_names)}
    for index, name in enumerate(selected_names):
        column = _column(matrix, index)
        original_column = _sampled_source_column(X_train, row_indices, evaluated[index])
        missing_count = int(np.count_nonzero(~np.isfinite(original_column)))
        is_binary = bool(np.isin(column, [0.0, 1.0]).all())
        prevalence = float(np.mean(column != 0.0)) if is_binary else None
        binary_prevalence.append(prevalence)
        variance = float(variances[index])
        _, value_counts = np.unique(column, return_counts=True)
        dominant_prevalence = float(np.max(value_counts) / len(column))
        low_variance = (
            prevalence is not None
            and min(prevalence, 1.0 - prevalence) < config.binary_prevalence_threshold
        ) or (config.variance_threshold > 0 and variance <= config.variance_threshold)
        near_constant = (
            dominant_prevalence >= config.near_constant_prevalence_threshold
            and variance > 0
        )
        inherited = list(lineage_by_name[name].get("source_leakage_warnings", []))
        excluded = name in excluded_names
        recommendation = "retain"
        confidence = 0.5
        explanation = "No configured training-only rule indicates removal."
        if excluded:
            recommendation, confidence = "review", 1.0
            explanation = (
                "Lineage marks this output as derived from an excluded source."
            )
        elif inherited:
            recommendation, confidence = "review", 0.9
            explanation = (
                "Inherited leakage warnings require review; target "
                "association and statistical diagnostics cannot clear them."
            )
        elif variance == 0.0:
            recommendation, confidence = "remove", 1.0
            explanation = "The feature is constant in the evaluated training sample."
        elif near_constant:
            recommendation, confidence = "review", 0.7
            explanation = (
                "One value dominates the training sample at "
                f"{dominant_prevalence:.6g}; review this near-constant feature."
            )
        elif low_variance:
            recommendation, confidence = "review", 0.7
            explanation = (
                "Binary prevalence or explicitly configured raw variance "
                "is below its threshold."
            )
        feature_results.append(
            {
                "feature_id": _feature_id(name, lineage_by_name[name]),
                "feature_name": name,
                "source_columns": lineage_by_name[name].get("source_columns", []),
                "transformation_lineage": lineage_by_name[name],
                "variance": float(variance),
                "dominant_value_prevalence": dominant_prevalence,
                "non_finite_count": missing_count,
                "binary_prevalence": prevalence,
                "variance_threshold": config.variance_threshold,
                "recommendation": recommendation,
                "confidence": confidence,
                "explanation": explanation,
                "leakage_warnings": inherited,
                "estimated_feature_memory_bytes": n_rows * 8,
                "estimated_compute_operations": n_rows,
                "variance_scale": "raw; compare across columns only when units match",
                "univariate_score": None,
                "importance_diagnostic": None,
                "redundant_with": [],
                "alternatives": ["retain for domain review", "defer selection"],
                "review_required": recommendation == "review",
            }
        )

    pair_limit = min(config.max_pairs, n_features * (n_features - 1) // 2)
    pairs_seen = 0
    groups: list[dict[str, Any]] = []
    for left_index in range(n_features):
        for right_index in range(left_index + 1, n_features):
            if pairs_seen >= pair_limit:
                break
            if time.perf_counter() - started >= resource_budget.time_minutes * 60:
                skipped_methods.append(
                    {"method": "redundancy", "reason": "time budget exhausted"}
                )
                break
            left = _column(matrix, left_index)
            right = _column(matrix, right_index)
            correlation = _pearson(left, right)
            pairs_seen += 1
            if correlation is None or abs(correlation) < config.redundancy_threshold:
                continue
            left_name, right_name = (
                selected_names[left_index],
                selected_names[right_index],
            )
            left_result = feature_results[left_index]
            right_result = feature_results[right_index]
            winner, loser = _redundancy_tiebreak(
                left_result, right_result, preferred_order
            )
            group = {
                "features": sorted([left_name, right_name]),
                "pearson": correlation,
                "observations": int(n_rows),
                "method": "training_sample_pearson",
                "relationship": (
                    "exact_duplicate"
                    if np.array_equal(left, right)
                    else "exact_negation"
                    if np.array_equal(left, -right)
                    else "binary_complement"
                    if np.isin(left, [0.0, 1.0]).all()
                    and np.array_equal(left, 1.0 - right)
                    else "high_correlation"
                ),
                "tie_breaker": f"retained {winner}; advisory removal candidate {loser}",
                "evidence_quality": "sampled" if len(row_indices) < rows else "exact",
            }
            groups.append(group)
            feature_results[selected_names.index(loser)]["redundant_with"].append(
                winner
            )
            losing_result = feature_results[selected_names.index(loser)]
            if losing_result["recommendation"] == "retain":
                losing_result["recommendation"] = "review"
                losing_result["confidence"] = 0.65
                losing_result["explanation"] = (
                    f"Redundant with {winner} at |Pearson r|={abs(correlation):.6g}; "
                    "review before removing because correlated features "
                    "may not be interchangeable."
                )
                losing_result["review_required"] = True
        if (
            pairs_seen >= pair_limit
            or skipped_methods
            and skipped_methods[-1]["method"] == "redundancy"
        ):
            break
    if pairs_seen < n_features * (n_features - 1) // 2 and pairs_seen >= pair_limit:
        skipped_methods.append(
            {
                "method": "redundancy",
                "reason": f"pair cap applied: evaluated {pairs_seen} pairs",
            }
        )

    score_method = config.univariate_method
    score_result: np.ndarray[Any, Any] | None = None
    try:
        if time.perf_counter() - started >= resource_budget.time_minutes * 60:
            raise TimeoutError(
                "resource time budget exhausted before univariate scoring"
            )
        if sample_class_error:
            raise ValueError("sampled training labels contain fewer than two classes")
        score_matrix: Any = matrix
        if sparse.issparse(matrix) and score_method == "mutual_information":
            score_matrix = cast(Any, matrix).toarray()
        discrete = [
            str(lineage_by_name[name].get("transformation", ""))
            in {
                "one_hot",
                "ordinal",
                "rare_group",
                "frequency",
                "hashing",
                "fixed_bins",
                "quantile_bins",
            }
            or name.endswith(
                ("__month", "__day", "__hour", "__day_of_week", "__weekend")
            )
            for name in selected_names
        ]
        if score_method == "chi2":
            if problem_type == "regression":
                raise ValueError("chi2 is classification-only")
            if sparse.issparse(matrix):
                sparse_data = cast(Any, matrix).data
                minimum = float(np.min(sparse_data)) if sparse_data.size else 0.0
            else:
                minimum = float(np.min(matrix))
            if minimum < 0:
                raise ValueError("chi2 requires non-negative training features")
            score_result = np.asarray(chi2(score_matrix, labels_sample)[0], dtype=float)
        elif score_method == "f_score":
            if problem_type == "regression":
                raise ValueError("f_score is classification-only")
            score_result = np.asarray(
                f_classif(score_matrix, labels_sample)[0], dtype=float
            )
        elif score_method == "f_regression":
            if problem_type != "regression":
                raise ValueError("f_regression requires a regression target")
            score_result = np.asarray(
                f_regression(score_matrix, labels_sample)[0], dtype=float
            )
        elif problem_type == "regression":
            score_result = np.asarray(
                mutual_info_regression(
                    score_matrix,
                    labels_sample.astype(float),
                    discrete_features=discrete,
                    random_state=config.random_seed,
                ),
                dtype=float,
            )
        else:
            score_result = np.asarray(
                mutual_info_classif(
                    score_matrix,
                    labels_sample,
                    discrete_features=discrete,
                    random_state=config.random_seed,
                ),
                dtype=float,
            )
        if len(score_result) != n_features:
            raise ValueError("scoring method returned an unexpected feature count")
        if time.perf_counter() - started >= resource_budget.time_minutes * 60:
            raise TimeoutError(
                "univariate scoring exceeded the configured time budget; "
                "scores discarded"
            )
        for index, value in enumerate(score_result):
            result = feature_results[index]
            # Exclusion/leakage must not be overruled by a target association.
            if result["feature_name"] not in excluded_names:
                result["univariate_score"] = _finite(float(value))
                result["score_method"] = score_method
                if (
                    result["recommendation"] == "retain"
                    and _finite(float(value)) is not None
                ):
                    result["explanation"] = (
                        "Retained; training-only association score is evidence, "
                        "not model gain."
                    )
    except (ValueError, TypeError, FloatingPointError, TimeoutError) as exc:
        skipped_methods.append(
            {"method": "univariate", "reason": f"{type(exc).__name__}: {exc}"}
        )

    diagnostics: list[dict[str, Any]] = []
    if config.enable_permutation_importance:
        diagnostics = _permutation_diagnostic(
            config=config,
            budget=resource_budget,
            estimator=fitted_estimator,
            partition_matrix=X_validation
            if config.importance_partition == "validation"
            else X_train,
            partition_labels=y_validation
            if config.importance_partition == "validation"
            else y_train,
            feature_indices=evaluated,
            feature_names=names,
            expected_n_features=columns,
            problem_type=problem_type,
            started=started,
        )
        for result in diagnostics:
            if result.get("status") == "failed":
                skipped_methods.append(
                    {"method": "permutation_importance", "reason": str(result["error"])}
                )
            elif result.get("status") == "completed":
                matching = next(
                    item
                    for item in feature_results
                    if item["feature_name"] == result["feature_name"]
                )
                matching["importance_diagnostic"] = result

    matrix_bytes = (
        n_rows * n_features * 8
        if not sparse.issparse(matrix)
        else cast(Any, matrix).data.nbytes
        + cast(Any, matrix).indices.nbytes
        + cast(Any, matrix).indptr.nbytes
    )
    estimated_peak_bytes = int(
        matrix_bytes
        + sparse_copy_bytes
        + scoring_bytes
        + diagnostic_bytes
        + n_rows * 8 * 4
    )
    allowed = int(resource_budget.memory_gb * 1024**3 * 0.70)
    if estimated_peak_bytes > allowed:
        raise MemoryError(
            f"selection estimated peak {estimated_peak_bytes} bytes exceeds "
            f"70% budget limit {allowed} bytes"
        )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "dataset_fingerprint": dataset_fingerprint,
        "transformation_state_identity": transformation_state_identity,
        "configuration_identity": selection_config_identity(config),
        "partition_identity": partition_identity,
        "problem_type": problem_type,
        "rows_available": rows,
        "rows_evaluated": int(n_rows),
        "sampled": len(row_indices) < rows or len(evaluated) < columns,
        "evaluated_features": selected_names,
        "feature_results": feature_results,
        "redundancy_groups": groups,
        "skipped_methods": skipped_methods,
        "diagnostics": diagnostics,
        "resource_estimates": {
            "estimated_peak_bytes": estimated_peak_bytes,
            "allowed_bytes_at_70_percent": allowed,
            "evaluated_pairs": pairs_seen,
            "pair_cap": config.max_pairs,
            "feature_cap": config.max_features,
            "sample_rows": int(n_rows),
            "available_input_columns": columns,
            "matrix_sparse": bool(sparse.issparse(matrix)),
            "univariate_dense_conversion_bytes": scoring_bytes,
            "univariate_matrix_representation": (
                "bounded_dense_for_mutual_information"
                if scoring_bytes
                else "input_sparse"
                if sparse.issparse(matrix)
                else "input_dense"
            ),
            "importance_diagnostic_matrix_bytes": diagnostic_bytes,
        },
        "ledger_run_id": ledger.run_id if ledger is not None else None,
    }
    rendered = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False)
    if len(rendered.encode()) > config.max_output_bytes:
        raise ValueError("selection artifact exceeds configured output size limit")
    normalized = FeatureSelectionArtifact.model_validate(
        {**payload, "artifact_identity": "0" * 64}
    ).model_dump(mode="json")
    normalized.pop("artifact_identity")
    artifact = FeatureSelectionArtifact.model_validate(
        with_artifact_identity(normalized)
    )
    if ledger is not None:
        ledger.record_many(
            [
                {
                    "stage": "feature_selection",
                    "subject": str(item["feature_name"]),
                    "decision": str(item["recommendation"]),
                    "reasons": [str(item["explanation"])],
                    "evidence": {
                        "feature_id": item["feature_id"],
                        "variance": item["variance"],
                        "dominant_value_prevalence": item["dominant_value_prevalence"],
                        "non_finite_count": item["non_finite_count"],
                        "binary_prevalence": item["binary_prevalence"],
                        "univariate_score": item["univariate_score"],
                        "redundant_with": item["redundant_with"],
                        "importance_diagnostic": item["importance_diagnostic"],
                        "estimated_feature_memory_bytes": item[
                            "estimated_feature_memory_bytes"
                        ],
                        "estimated_compute_operations": item[
                            "estimated_compute_operations"
                        ],
                        "recommendation": item["recommendation"],
                        "confidence": item["confidence"],
                        "rows_available": rows,
                        "rows_evaluated": int(n_rows),
                        "leakage_warnings": item["leakage_warnings"],
                        "dataset_fingerprint": dataset_fingerprint,
                        "transformation_state_identity": transformation_state_identity,
                        "partition_identity": partition_identity,
                        "advisory_only": True,
                    },
                    "confidence": float(item["confidence"]),
                    "alternatives": item["alternatives"],
                    "overridable": True,
                }
                for item in feature_results
            ]
        )
        for index, skip in enumerate(skipped_methods):
            ledger.record(
                stage="feature_selection_method",
                subject=f"{skip['method']}:{index}",
                decision="skipped",
                reasons=[skip["reason"]],
                evidence={
                    "advisory_only": True,
                    "partition_identity": partition_identity,
                },
                confidence=1.0,
                alternatives=["retry with a smaller feature/sample cap"],
                overridable=False,
            )
    return artifact


def pd_is_null(values: np.ndarray[Any, Any]) -> bool:
    """Null check that handles object/string and numeric label arrays."""
    try:
        import pandas as pd

        return bool(pd.isna(values).any())
    except (TypeError, ValueError):
        return False


def _feature_id(name: str, lineage: Mapping[str, Any]) -> str:
    import hashlib

    identity = json.dumps(
        {"name": name, "lineage": lineage},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    ).encode()
    return hashlib.sha256(identity).hexdigest()[:20]


def _redundancy_tiebreak(
    left: Mapping[str, Any], right: Mapping[str, Any], order: Mapping[str, int]
) -> tuple[str, str]:
    """Prefer safer, simpler lineage and finally stable input/name ordering."""

    def key(item: Mapping[str, Any]) -> tuple[int, int, int, int, str]:
        warnings = len(item.get("leakage_warnings", []))
        lineage = item.get("transformation_lineage", {})
        complexity = 0 if lineage.get("transformation") in {None, "identity"} else 1
        return (
            warnings,
            int(item.get("non_finite_count", 0)),
            complexity,
            order[str(item["feature_name"])],
            str(item["feature_name"]),
        )

    if key(left) <= key(right):
        return str(left["feature_name"]), str(right["feature_name"])
    return str(right["feature_name"]), str(left["feature_name"])


def _permutation_diagnostic(
    *,
    config: SelectionConfig,
    budget: ResourceBudget,
    estimator: Any,
    partition_matrix: Any,
    partition_labels: Sequence[Any] | np.ndarray[Any, Any] | None,
    feature_indices: list[int],
    feature_names: list[str],
    expected_n_features: int,
    problem_type: ProblemType,
    started: float,
) -> list[dict[str, Any]]:
    """Evaluate bounded permutation diagnostics without touching recommendations."""
    if estimator is None:
        return [
            {"status": "failed", "error": "ValueError: fitted estimator is required"}
        ]
    if partition_matrix is None or partition_labels is None:
        return [
            {
                "status": "failed",
                "error": (
                    "ValueError: selected diagnostic partition and labels are required"
                ),
            }
        ]
    shape = getattr(partition_matrix, "shape", None)
    labels = np.asarray(partition_labels)
    if (
        shape is None
        or len(shape) != 2
        or shape[1] != expected_n_features
        or len(labels) != shape[0]
    ):
        return [
            {
                "status": "failed",
                "error": (
                    "ValueError: diagnostic matrix schema/labels do not "
                    "match training feature schema"
                ),
            }
        ]
    indices = feature_indices[: config.importance_max_features]
    if shape[0] > config.max_samples:
        rows = _row_subset(shape[0], config.max_samples, config.random_seed)
        labels = labels[rows]
        matrix = _matrix(
            partition_matrix, policy=config.non_finite_policy, row_indices=rows
        )
    else:
        matrix = _matrix(partition_matrix, policy=config.non_finite_policy)
    try:
        baseline = _diagnostic_score(estimator, matrix, labels, config, problem_type)
        if not math.isfinite(baseline):
            raise ValueError("baseline diagnostic metric is undefined")
    except Exception as exc:
        return [{"status": "failed", "error": f"{type(exc).__name__}: {exc}"}]
    results: list[dict[str, Any]] = []
    rng = np.random.default_rng(config.random_seed)
    elapsed_limit = budget.time_minutes * 60
    for index in indices:
        if time.perf_counter() - started >= elapsed_limit:
            results.append(
                {
                    "status": "failed",
                    "error": "TimeoutError: resource time budget exhausted",
                }
            )
            break
        original = _column(matrix, index)
        drops: list[float] = []
        diagnostic_error: str | None = None
        for _ in range(config.importance_repeats):
            if time.perf_counter() - started >= elapsed_limit:
                diagnostic_error = "TimeoutError: resource time budget exhausted"
                break
            permuted = original[rng.permutation(len(original))]
            if sparse.issparse(matrix):
                changed = cast(Any, matrix).tolil(copy=True)
                changed[:, index] = permuted.reshape(-1, 1)
                changed = changed.tocsr()
            else:
                changed = np.array(matrix, copy=True)
                changed[:, index] = permuted
            try:
                score = _diagnostic_score(
                    estimator, changed, labels, config, problem_type
                )
                if not math.isfinite(score):
                    raise ValueError("permuted diagnostic metric is undefined")
            except Exception as exc:
                diagnostic_error = f"{type(exc).__name__}: {exc}"
                break
            drops.append(baseline - score)
        if diagnostic_error is not None:
            results.append(
                {
                    "feature_name": feature_names[index],
                    "status": "failed",
                    "error": diagnostic_error,
                }
            )
            continue
        results.append(
            {
                "feature_name": feature_names[index],
                "status": "completed",
                "partition": config.importance_partition,
                "metric": config.importance_metric,
                "baseline_score": baseline,
                "mean_score_drop": float(np.mean(drops)),
                "repeat_score_drops": drops,
                "repetitions": config.importance_repeats,
                "seed": config.random_seed,
                "automatic_selection_input": False,
                "label": "validation diagnostic"
                if config.importance_partition == "validation"
                else "training diagnostic",
            }
        )
    return results


def _diagnostic_score(
    estimator: Any,
    matrix: np.ndarray[Any, Any] | sparse.csr_matrix,
    labels: np.ndarray[Any, Any],
    config: SelectionConfig,
    problem_type: ProblemType,
) -> float:
    """Score using Glassbox's explicit class ordering and positive-class rule."""
    if problem_type == "regression":
        prediction = np.asarray(estimator.predict(matrix), dtype=float)
        if config.importance_metric == "r2":
            return float(r2_score(labels.astype(float), prediction))
        if config.importance_metric == "neg_mean_absolute_error":
            return -float(mean_absolute_error(labels.astype(float), prediction))
        raise ValueError("classification metric configured for regression")
    classes = np.asarray(getattr(estimator, "classes_", np.unique(labels)))
    positive = (
        config.positive_class if config.positive_class is not None else classes[-1]
    )
    if positive not in classes:
        raise ValueError(f"positive class {positive!r} is absent from fitted classes")
    prediction = np.asarray(estimator.predict(matrix))
    if config.importance_metric == "accuracy":
        return float(accuracy_score(labels, prediction))
    if config.importance_metric == "f1":
        if len(classes) == 2:
            return float(
                f1_score(labels, prediction, pos_label=positive, zero_division=0)
            )
        return float(f1_score(labels, prediction, average="macro", zero_division=0))
    probabilities = np.asarray(estimator.predict_proba(matrix), dtype=float)
    ordered = [int(np.flatnonzero(classes == label)[0]) for label in classes]
    probabilities = probabilities[:, ordered]
    if len(classes) == 2:
        positive_index = int(np.flatnonzero(classes == positive)[0])
        binary_labels = labels == positive
        scores = probabilities[:, positive_index]
        if config.importance_metric == "average_precision":
            return float(average_precision_score(binary_labels, scores))
        if config.importance_metric == "roc_auc":
            return float(roc_auc_score(binary_labels, scores))
    elif config.importance_metric == "average_precision":
        from sklearn.preprocessing import label_binarize  # type: ignore[import-untyped]

        binary_labels = label_binarize(labels, classes=classes)
        return float(
            average_precision_score(binary_labels, probabilities, average="macro")
        )
    elif config.importance_metric == "roc_auc":
        return float(
            roc_auc_score(
                labels,
                probabilities,
                labels=classes,
                multi_class="ovr",
                average="macro",
            )
        )
    raise ValueError("metric is incompatible with classification problem type")
