"""Build a presentation-only report model from validated recorded evidence."""

from __future__ import annotations

import re
from typing import Any

from glassbox.reporting.evidence import ReportEvidence

_EMPTY = "Evidence unavailable"
_SENSITIVE_KEY = re.compile(
    r"(?:secret|password|passwd|credential|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|private[_-]?key|authorization)",
    re.IGNORECASE,
)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _redact_sensitive(value: Any) -> Any:
    """Redact credential-like metadata keys before exposing report evidence."""
    if isinstance(value, dict):
        return {
            key: "[redacted]"
            if _SENSITIVE_KEY.search(str(key))
            else _redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_sensitive(item) for item in value]
    return value


def _first(*values: Any, fallback: Any = _EMPTY) -> Any:
    return next((value for value in values if value is not None), fallback)


def build_view_model(evidence: ReportEvidence) -> dict[str, Any]:
    """Normalize EDA bundles and generated package evidence for rendering."""
    payload = _redact_sensitive(evidence.payload)
    if evidence.kind == "eda":
        return _eda_view(evidence)
    dataset = _dict(payload.get("dataset"))
    experiment = _dict(payload.get("experiment"))
    config = _dict(payload.get("config"))
    metrics = _dict(payload.get("metrics"))
    comparison = _dict(payload.get("comparison"))
    model = _dict(payload.get("model"))
    manifest = _dict(payload.get("manifest"))
    search = _dict(payload.get("search"))
    plan = _dict(payload.get("plan"))
    ledger = _list(payload.get("ledger"))
    runs = _list(payload.get("runs"))
    search_curve = _search_curve(search)
    selected_candidate = _first(
        comparison.get("selected_model"), experiment.get("winner"), model.get("name")
    )
    selected = _candidate_display_name(selected_candidate, model)
    validation = _dict(metrics.get("validation"))
    test = _dict(metrics.get("test"))
    bootstrap = {
        name: _dict(metric_set.get("bootstrap_ci"))
        for name, metric_set in (("validation", validation), ("test", test))
        if isinstance(metric_set.get("bootstrap_ci"), dict)
    }
    return {
        "kind": "experiment",
        "identity": evidence.source_identity,
        "manifest_status": evidence.manifest_status,
        "overview": {
            "dataset_name": _first(dataset.get("name"), dataset.get("dataset_hash")),
            "dataset_fingerprint": _first(dataset.get("dataset_hash")),
            "rows": dataset.get("rows", _EMPTY),
            "columns": dataset.get("columns", _EMPTY),
            "target": _first(
                config.get("problem", {}).get("target")
                if isinstance(config.get("problem"), dict)
                else None
            ),
            "problem_type": _first(
                experiment.get("task"),
                config.get("problem", {}).get("task")
                if isinstance(config.get("problem"), dict)
                else None,
            ),
            "status": _first(experiment.get("status")),
            "selected_model": selected,
            "primary_metric": _first(
                comparison.get("primary_metric"), config.get("primary_metric")
            ),
            "validation_metric": validation,
            "test_metric": test,
            "runtime_seconds": _first(
                experiment.get("elapsed_seconds"), experiment.get("runtime_seconds")
            ),
            "peak_rss_mb": _first(experiment.get("peak_rss_mb")),
            "resource_budget": _first(
                experiment.get("resource_budget"), config.get("budget")
            ),
            "reproducibility": _first(experiment.get("replay_status")),
        },
        "profile": {},
        "associations": [],
        "leakage_items": [],
        "histogram_charts": [],
        "datetime_charts": [],
        "missingness_chart": [],
        "target_chart": [],
        "findings": [],
        "analyzers": [],
        "decisions": _ordered_decisions(ledger),
        "models": _model_rows(comparison, runs, model),
        "search": search,
        "search_curve": search_curve,
        "bootstrap": bootstrap,
        "metrics": metrics,
        "config": config,
        "environment": _dict(payload.get("environment")),
        "script_identities": _script_identities(manifest),
        "dependencies": payload.get("requirements", "Evidence unavailable"),
        "features": _dict(payload.get("features")),
        "feature_engineering": _dict(payload.get("feature_engineering")),
        "feature_utility_comparison": _dict(payload.get("feature_utility_comparison")),
        "feature_export": _dict(payload.get("feature_export")),
        "dataset": dataset,
        "experiment": experiment,
        "plan": plan,
    }


def _eda_view(evidence: ReportEvidence) -> dict[str, Any]:
    results = _list(evidence.payload.get("results"))
    findings: list[dict[str, Any]] = []
    profiles: dict[str, dict[str, Any]] = {}
    target: Any = _EMPTY
    task: Any = _EMPTY
    analyzers: list[dict[str, Any]] = []
    associations: list[dict[str, Any]] = []
    leakage_items: list[dict[str, Any]] = []
    histogram_charts: list[dict[str, Any]] = []
    datetime_charts: list[dict[str, Any]] = []
    dataset = _dict(evidence.payload.get("dataset_profile"))
    roles = _dict(evidence.payload.get("classifications"))
    for result_value in results:
        result = _dict(result_value)
        name = str(result.get("analyzer", "unknown"))
        analyzers.append(result)
        if name == "correlation":
            association_data = _dict(_dict(result.get("columns")).get("associations"))
            associations = [
                row
                for row in _list(association_data.get("items"))
                if isinstance(row, dict)
            ]
        if name == "leakage":
            leakage_items = [
                {"feature": column, **_dict(value)}
                for column, value in _dict(result.get("columns")).items()
            ]
        for finding_value in _list(result.get("findings")):
            finding = _dict(finding_value)
            findings.append({**finding, "analyzer": name})
        columns = _dict(result.get("columns"))
        if name == "numerical":
            for column, stats_value in sorted(columns.items())[:8]:
                histogram = _dict(_dict(stats_value).get("histogram"))
                counts = histogram.get("counts")
                if (
                    isinstance(counts, list)
                    and counts
                    and all(
                        isinstance(value, (int, float)) and value >= 0
                        for value in counts
                    )
                ):
                    histogram_charts.append(
                        {
                            "label": str(column),
                            "counts": [int(value) for value in counts[:100]],
                        }
                    )
        if name == "datetime":
            for column, stats_value in sorted(columns.items())[:8]:
                buckets = _dict(_dict(stats_value).get("monthly_buckets"))
                bucket_rows = [
                    {"label": str(label), "value": int(value)}
                    for label, value in sorted(buckets.items())[:60]
                    if isinstance(value, (int, float)) and value >= 0
                ]
                if bucket_rows:
                    datetime_charts.append(
                        {"label": str(column), "buckets": bucket_rows}
                    )
        for column, stats_value in columns.items():
            stats = _dict(stats_value)
            current = profiles.setdefault(str(column), {})
            current.update(stats)
            current.setdefault("analyzers", []).append(name)
            if name == "target":
                target = column
                task = _first(stats.get("task"), task)
    for name, role_value in roles.items():
        profiles.setdefault(str(name), {}).update(_dict(role_value))
    missingness_chart: list[dict[str, Any]] = []
    for name, values in profiles.items():
        missing = values.get("null_pct")
        if isinstance(missing, (int, float)) and not isinstance(missing, bool):
            missingness_chart.append(
                {"label": name, "value": max(0.0, min(1.0, float(missing)))}
            )
    missingness_chart.sort(key=lambda item: (-item["value"], item["label"]))
    target_chart: list[dict[str, Any]] = []
    if isinstance(target, str):
        target_stats = profiles.get(target, {})
        for item in _list(target_stats.get("class_distribution"))[:30]:
            row = _dict(item)
            prevalence = row.get("prevalence")
            if isinstance(prevalence, (int, float)) and not isinstance(
                prevalence, bool
            ):
                target_chart.append(
                    {
                        "label": str(row.get("label")),
                        "value": max(0.0, min(1.0, float(prevalence))),
                    }
                )
    return {
        "kind": "eda",
        "identity": evidence.source_identity,
        "manifest_status": evidence.manifest_status,
        "overview": {
            "dataset_name": evidence.payload.get("dataset_hash", _EMPTY),
            "dataset_fingerprint": evidence.payload.get("dataset_hash", _EMPTY),
            "rows": dataset.get("rows", _EMPTY),
            "columns": dataset.get("columns", len(profiles) if profiles else _EMPTY),
            "target": target,
            "problem_type": task,
            "status": _first(
                *(str(item.get("status", "")) for item in analyzers),
                fallback="Recorded analyzer results",
            ),
            "selected_model": _EMPTY,
            "primary_metric": _EMPTY,
            "validation_metric": {},
            "test_metric": {},
            "runtime_seconds": sum(
                float(_dict(item.get("timings")).get("wall_seconds", 0.0) or 0.0)
                for item in analyzers
            ),
            "peak_rss_mb": _EMPTY,
            "resource_budget": _EMPTY,
            "reproducibility": "Deterministic analyzer bundle identity recorded",
        },
        "profile": profiles,
        "missingness_chart": missingness_chart[:20],
        "target_chart": target_chart,
        "histogram_charts": histogram_charts,
        "datetime_charts": datetime_charts,
        "associations": associations,
        "leakage_items": leakage_items,
        "findings": findings,
        "analyzers": analyzers,
        "decisions": [],
        "models": [],
        "search": {},
        "search_curve": [],
        "bootstrap": {},
        "metrics": {},
        "config": {"config_hash": evidence.payload.get("config_hash")},
        "environment": {},
        "script_identities": [],
        "dependencies": "Evidence unavailable",
        "features": {},
        "feature_engineering": {},
        "feature_utility_comparison": _dict(
            evidence.payload.get("feature_utility_comparison")
        ),
        "feature_export": _dict(evidence.payload.get("feature_export")),
        "dataset": {"dataset_hash": evidence.payload.get("dataset_hash"), **dataset},
        "experiment": {},
        "plan": {},
    }


def _ordered_decisions(entries: list[Any]) -> list[dict[str, Any]]:
    decisions: list[dict[str, Any]] = []
    for index, item in enumerate(entries, start=1):
        entry = _dict(item)
        decision_evidence = _dict(entry.get("evidence"))
        decisions.append(
            {
                **entry,
                "severity": decision_evidence.get("severity", "Not recorded"),
                "display_id": f"D-{int(entry.get('seq', index)):04d}",
            }
        )
    return sorted(
        decisions, key=lambda row: (int(row.get("seq", 0)), row["display_id"])
    )


def _candidate_display_name(candidate: Any, model: dict[str, Any]) -> Any:
    """Show the fitted estimator while retaining its approved candidate key."""
    candidate_identity = model.get("candidate_identity", model.get("name"))
    display_name = model.get("display_name")
    if (
        candidate == candidate_identity
        and isinstance(display_name, str)
        and display_name
        and display_name != candidate
    ):
        return f"{display_name} (candidate: {candidate})"
    return candidate


def _model_rows(
    comparison: dict[str, Any], runs: list[Any], model: dict[str, Any]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    candidates = comparison.get("runs")
    ranking = _list(comparison.get("ranking"))
    rank_map = {str(_dict(item).get("model")): _dict(item) for item in ranking}
    run_map = {
        str(_dict(item).get("model")): _dict(item)
        for item in runs
        if isinstance(item, dict)
    }
    if isinstance(candidates, list):
        for row in candidates:
            if isinstance(row, dict):
                rank_info = rank_map.get(str(row.get("model")), {})
                measured = run_map.get(str(row.get("model")), {})
                run_metrics = _dict(measured.get("validation_metrics"))
                training_info = _dict(run_metrics.get("run_info"))
                rows.append(
                    {
                        "rank": row.get("rank", rank_info.get("rank")),
                        "model": _candidate_display_name(
                            row.get("model", "Unknown"), model
                        ),
                        "status": row.get("status", "Recorded"),
                        "validation_metrics": _dict(row.get("validation_metrics")),
                        "rows_used": row.get(
                            "rows_used", training_info.get("rows_used")
                        ),
                        "train_seconds": row.get(
                            "train_seconds", measured.get("train_seconds")
                        ),
                        "peak_rss_mb": row.get(
                            "peak_rss_mb", measured.get("peak_rss_mb")
                        ),
                        "failure_reason": row.get(
                            "failure_reason", measured.get("failure_reason")
                        ),
                        "rationale": "; ".join(
                            _list(row.get("reasons", rank_info.get("reasons")))
                        ),
                    }
                )
    else:
        for item in runs:
            run = _dict(item)
            metrics = _dict(run.get("validation_metrics"))
            metrics = _dict(metrics.get("validation_metrics")) or metrics
            rank_info = rank_map.get(str(run.get("model")), {})
            rows.append(
                {
                    "rank": rank_info.get("rank"),
                    "model": _candidate_display_name(
                        run.get("model", "Unknown"), model
                    ),
                    "status": run.get("status", "Recorded"),
                    "validation_metrics": metrics
                    or _dict(rank_info.get("secondary_metrics")),
                    "rows_used": run.get("rows_used"),
                    "train_seconds": run.get("train_seconds"),
                    "peak_rss_mb": run.get("peak_rss_mb"),
                    "failure_reason": run.get("failure_reason"),
                    "rationale": "; ".join(_list(rank_info.get("reasons"))),
                }
            )
    return sorted(
        rows,
        key=lambda row: (
            int(row.get("rank") or 999999),
            str(row.get("model", "")),
        ),
    )


def _search_curve(search: dict[str, Any]) -> list[dict[str, Any]]:
    metric = str(search.get("metric", ""))
    points: list[dict[str, Any]] = []
    for round_value in _list(search.get("rounds")):
        round_data = _dict(round_value)
        candidates = _dict(round_data.get("candidates"))
        for name, candidate_value in candidates.items():
            candidate = _dict(candidate_value)
            metrics = _dict(candidate.get("validation_metrics"))
            value = metrics.get(metric)
            fraction = candidate.get(
                "training_fraction", round_data.get("training_fraction")
            )
            rows = _dict(candidate.get("run_info")).get("rows_used")
            if (
                str(candidate.get("status", "")).lower() == "succeeded"
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
                and isinstance(fraction, (int, float))
            ):
                points.append(
                    {
                        "candidate": str(name),
                        "round": round_data.get("round"),
                        "fraction": float(fraction),
                        "rows": rows,
                        "metric": metric,
                        "value": float(value),
                    }
                )
    return points


def _script_identities(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    files = _dict(manifest.get("files"))
    return [
        {"path": name, **_dict(detail)}
        for name, detail in sorted(files.items())
        if isinstance(name, str) and name.startswith("source/") and name.endswith(".py")
    ]
