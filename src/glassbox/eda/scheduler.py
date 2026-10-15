"""Failure-isolated DAG scheduler and result cache."""

import hashlib
import json
import time
import traceback
from typing import Any

from glassbox.core.errors import FailureReason, GlassboxError
from glassbox.eda.analyzer import AnalysisContext, Analyzer
from glassbox.eda.models import (
    AnalysisBundle,
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
)


def _config_hash(context: AnalysisContext, analyzer: Analyzer, plan: Any) -> str:
    config = {
        key: value
        for key, value in context.config.items()
        if key not in {"analyzers_by_name", "force"}
    }
    data = json.dumps(
        {
            "config": config,
            "analyzer": analyzer.name,
            "version": analyzer.version,
            "plugin_identity": getattr(analyzer, "plugin_binding", None),
            "mode": plan.mode.value,
            "columns": plan.columns,
            "memory_gb": context.budget.memory_gb,
            "profile_version": context.profile.profiler_version,
            "profile_schema_version": context.profile.profile_schema_version,
        },
        sort_keys=True,
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def run_analyses(plan: Any, context: AnalysisContext) -> AnalysisBundle:
    """Run each analyzer independently, retaining partial and failed results."""
    from glassbox.eda.planner import AnalyzerPlan

    analyzer_by_name = {item.analyzer: item for item in plan.items}
    analyzers = context.config.get("analyzers_by_name", {})
    completed: set[str] = set()
    results: list[AnalysisResult] = []
    pending = list(plan.items)
    while pending:
        progressed = False
        for item in pending[:]:
            analyzer = item.implementation or analyzers.get(item.analyzer)
            if analyzer is None:
                pending.remove(item)
                continue
            unmet = [
                requirement
                for requirement in analyzer.requires
                if requirement not in {"profile", "classification"}
                and requirement not in completed
            ]
            if unmet and any(name in analyzer_by_name for name in unmet):
                continue
            pending.remove(item)
            progressed = True
            if unmet or item.mode == AnalysisMode.SKIP:
                result = AnalysisResult(
                    analyzer=analyzer.name,
                    version=analyzer.version,
                    status=AnalysisStatus.SKIPPED,
                    mode=AnalysisMode.SKIP,
                    failure_reason=(
                        f"Missing requirements: {', '.join(unmet)}"
                        if unmet
                        else item.reason
                    ),
                    columns_skipped=item.skipped,
                )
                results.append(result)
                completed.add(analyzer.name)
                continue
            key = _config_hash(context, analyzer, item)
            cache_started = time.perf_counter()
            cached: str | None = None
            cache_failure: str | None = None
            if context.storage is not None and not context.config.get("force"):
                try:
                    cached = context.storage.get_analysis_cache(
                        context.dataset_hash, analyzer.name, analyzer.version, key
                    )
                except OSError as exc:
                    cache_failure = f"{type(exc).__name__}: {exc}"
            if cached is not None:
                try:
                    result = AnalysisResult.model_validate_json(cached)
                    if (
                        result.analyzer != analyzer.name
                        or result.version != analyzer.version
                    ):
                        raise ValueError(
                            "cached result analyzer identity does not match its key"
                        )
                    cache_seconds = time.perf_counter() - cache_started
                    result = result.model_copy(
                        update={
                            "mode": item.mode,
                            "timings": {
                                **result.timings,
                                "wall_seconds": cache_seconds,
                                "cache_read_seconds": cache_seconds,
                            },
                        }
                    )
                    results.append(result)
                    completed.add(analyzer.name)
                    _record_findings(context, analyzer.name, result)
                    continue
                except Exception as exc:
                    cache_failure = f"{type(exc).__name__}: {exc}"
            if cache_failure is not None:
                context.ledger.record(
                    stage="analysis_cache",
                    subject=analyzer.name,
                    decision="corrupt_cache_invalidated",
                    reasons=["Cached analyzer result could not be read or validated"],
                    evidence={"error": cache_failure, "config_hash": key},
                )
            started = time.perf_counter()
            try:
                result = analyzer.run(context, item)
            except GlassboxError as exc:
                if (
                    exc.reason == FailureReason.MEMORY_LIMIT
                    and item.mode != AnalysisMode.SAMPLED
                ):
                    try:
                        sampled_plan = AnalyzerPlan(
                            analyzer=item.analyzer,
                            mode=AnalysisMode.SAMPLED,
                            estimate=item.estimate,
                            columns=item.columns,
                            skipped=item.skipped,
                            reason="retried after typed MEMORY_LIMIT",
                            implementation=analyzer,
                        )
                        result = analyzer.run(context, sampled_plan)
                        result = result.model_copy(
                            update={"mode": AnalysisMode.SAMPLED}
                        )
                    except Exception as retry_exc:
                        result = _failed(analyzer, retry_exc)
                else:
                    result = _failed(analyzer, exc)
            except Exception as exc:
                result = _failed(analyzer, exc)
            result = result.model_copy(
                update={
                    "timings": {
                        **result.timings,
                        "wall_seconds": time.perf_counter() - started,
                    }
                }
            )
            results.append(result)
            completed.add(analyzer.name)
            if context.storage is not None:
                context.storage.put_analysis_cache(
                    context.dataset_hash,
                    analyzer.name,
                    analyzer.version,
                    key,
                    result.model_dump_json(),
                )
            if result.findings:
                _record_findings(context, analyzer.name, result)
        if not progressed:
            for item in pending:
                analyzer = item.implementation or analyzers.get(item.analyzer)
                if analyzer is not None:
                    results.append(
                        AnalysisResult(
                            analyzer=analyzer.name,
                            version=analyzer.version,
                            status=AnalysisStatus.SKIPPED,
                            mode=AnalysisMode.SKIP,
                            failure_reason=(
                                "Analyzer dependency cycle or missing requirement"
                            ),
                        )
                    )
            break
    return AnalysisBundle(
        dataset_hash=context.dataset_hash,
        config_hash=plan.config_hash,
        results=results,
        metadata=context.config.get("analysis_metadata", {}),
    )


def _failed(analyzer: Analyzer, exc: Exception) -> AnalysisResult:
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[
        -8192:
    ]
    return AnalysisResult(
        analyzer=analyzer.name,
        version=analyzer.version,
        status=AnalysisStatus.FAILED,
        mode=AnalysisMode.EXACT,
        failure_reason=f"{type(exc).__name__}: {exc}",
        traceback=detail,
    )


def _record_findings(
    context: AnalysisContext, analyzer_name: str, result: AnalysisResult
) -> None:
    if not result.findings:
        return
    context.ledger.record_many(
        [
            {
                "stage": "eda_findings",
                "subject": ",".join(finding.columns) or analyzer_name,
                "decision": finding.code,
                "reasons": [finding.message],
                "evidence": {
                    **finding.evidence,
                    "severity": finding.severity.value,
                    "recommendation": finding.recommendation,
                },
            }
            for finding in result.findings
        ]
    )
