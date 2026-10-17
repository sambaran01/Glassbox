import json
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.analyzers.correlation import CorrelationAnalyzer, _associate
from glassbox.eda.analyzers.datetime import DatetimeAnalyzer
from glassbox.eda.analyzers.leakage import LeakageAnalyzer, _encode_feature
from glassbox.eda.analyzers.quality import QualityAnalyzer
from glassbox.eda.analyzers.target import TargetAnalyzer
from glassbox.eda.models import AnalysisMode, AnalysisStatus
from glassbox.eda.planner import AnalyzerPlan, plan_analyses
from glassbox.eda.scheduler import run_analyses
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.profiling.models import (
    ColumnClassification,
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
)


def _context(
    tmp_path: Path,
    data: pa.Table,
    roles: dict[str, ColumnRole],
    evidence: dict[str, dict[str, object]] | None = None,
) -> tuple[AnalysisContext, DuckDBEngine]:
    path = tmp_path / "advanced.parquet"
    pq.write_table(data, path)
    engine = DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    )
    profiles = []
    classifications = []
    for name, values in zip(data.column_names, data.columns, strict=True):
        pyvalues = values.to_pylist()
        valid = [value for value in pyvalues if value is not None]
        dtype = str(values.type).upper()
        profiles.append(
            ColumnProfile(
                name=name,
                dtype=dtype,
                null_count=len(pyvalues) - len(valid),
                null_pct=(len(pyvalues) - len(valid)) / len(pyvalues),
                distinct_count=len({str(value) for value in valid}),
                unique_ratio=len({str(value) for value in valid}) / max(len(valid), 1),
                min=min(valid)
                if valid and isinstance(valid[0], (int, float))
                else None,
                max=max(valid)
                if valid and isinstance(valid[0], (int, float))
                else None,
                mean=sum(valid) / len(valid)
                if valid and isinstance(valid[0], (int, float))
                else None,
                std=0.0,
            )
        )
        role = roles[name]
        classifications.append(
            ColumnClassification(
                name=name,
                role=role,
                confidence=1,
                reasons=["fixture"],
                evidence=(evidence or {}).get(name, {}),
            )
        )
    profile = DatasetProfile(
        profiler_version="test",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        rows=data.num_rows,
        columns=data.num_columns,
        file_size_bytes=1,
        estimated_memory_bytes=1,
        missingness=MissingnessSummary(
            columns_with_nulls=0, worst_columns=[], total_null_cells=0
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=0, full_row_duplicate_fraction=0
        ),
        column_profiles=profiles,
        seconds=0,
        analysis_status={},
    )
    context = AnalysisContext(
        engine=engine,
        dataset_ref=DatasetRef(path=path),
        dataset_hash=profile.dataset_hash,
        profile=profile,
        classification=classifications,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        config={"target_problem": {"task": "binary_classification"}},
        deadline=time.monotonic() + 30,
        ledger=Ledger(InMemoryLedgerStore(), "test"),
        target=None,
    )
    return context, engine


def test_datetime_cost_estimate_tracks_recorded_100k_and_2m_measurements(
    tmp_path: Path,
) -> None:
    context, engine = _context(
        tmp_path, pa.table({"issued": ["Jan-2020"]}), {"issued": ColumnRole.DATETIME}
    )
    context.profile = context.profile.model_copy(update={"rows": 100_000})
    analyzer = DatetimeAnalyzer()
    small = analyzer.estimate(context)
    large_context = context
    large_context.profile = context.profile.model_copy(update={"rows": 2_000_000})
    large = analyzer.estimate(large_context)
    assert small.est_seconds >= 2.628
    assert large.est_seconds >= 5.301
    assert large.est_seconds == 5.4
    engine.close()


def test_leakage_screen_is_bounded_review_only_and_ledgered(tmp_path: Path) -> None:
    target = ["yes", "no"] * 100
    table = pa.table(
        {
            "post_outcome_status": target,
            "ordinary": [index % 3 for index in range(len(target))],
            "missing_signal": [
                None if label == "yes" else "observed" for label in target
            ],
            "target": target,
        }
    )
    context, engine = _context(
        tmp_path,
        table,
        {
            "post_outcome_status": ColumnRole.CATEGORICAL,
            "ordinary": ColumnRole.NUMERICAL,
            "missing_signal": ColumnRole.CATEGORICAL,
            "target": ColumnRole.TARGET,
        },
    )
    context.target = "target"
    context.config["target_problem"] = {"task": "binary_classification"}
    context.config["leakage_patterns"] = ["post_outcome_*"]
    context.config["approved_exclusions"] = ["ordinary"]
    plan = AnalyzerPlan(
        analyzer="leakage",
        mode=AnalysisMode.SAMPLED,
        estimate=Estimate("SAMPLED", 1, 1, 2),
        columns=("post_outcome_status", "ordinary", "missing_signal", "target"),
        skipped={},
        reason="bounded fixture",
    )
    result = LeakageAnalyzer().run(context, plan)
    assert result.columns_analyzed == 3
    assert result.columns["post_outcome_status"]["eligible"] is True
    assert result.columns["post_outcome_status"]["suspicious"] is True
    assert result.columns["post_outcome_status"]["probe"]["validation_rows"] > 0
    assert result.columns["post_outcome_status"]["probe"]["seed"] == 42
    assert len(result.columns["post_outcome_status"]["probe"]["split_identity"]) == 64
    assert result.columns["ordinary"]["eligible"] is False
    assert any(
        signal["method"] == "predictive_missingness_pattern"
        for signal in result.columns["missing_signal"]["evidence"]
    )
    decisions = context.ledger.query(stage="leakage")
    assert len(decisions) == 3
    assert all("final_feature_eligibility" in item.evidence for item in decisions)
    engine.close()


def test_leakage_screen_flags_pairwise_arithmetic_target_identity(
    tmp_path: Path,
) -> None:
    registered = list(range(100, 200))
    casual = [index % 23 for index in range(100)]
    total = [left + right for left, right in zip(registered, casual, strict=True)]
    table = pa.table(
        {
            "registered": registered,
            "total": total,
            "casual": casual,
        }
    )
    context, engine = _context(
        tmp_path,
        table,
        {
            "registered": ColumnRole.NUMERICAL,
            "total": ColumnRole.NUMERICAL,
            "casual": ColumnRole.TARGET,
        },
    )
    context.target = "casual"
    context.config["target_problem"] = {"task": "regression"}
    plan = AnalyzerPlan(
        analyzer="leakage",
        mode=AnalysisMode.SAMPLED,
        estimate=Estimate("SAMPLED", 1, 1, 2),
        columns=("registered", "total", "casual"),
        skipped={},
        reason="bounded arithmetic identity fixture",
    )

    result = LeakageAnalyzer().run(context, plan)

    relation = next(
        finding
        for finding in result.findings
        if finding.code == "target_arithmetic_identity"
    )
    assert relation.evidence["expression"] == "total - registered"
    assert relation.evidence["match_fraction"] == 1.0
    assert relation.evidence["requires_user_approval"] is True
    assert set(relation.columns) == {"casual", "registered", "total"}
    ledger = context.ledger.query(stage="leakage")
    assert any(
        item.decision == "target_arithmetic_identity_requires_review" for item in ledger
    )
    assert result.columns["registered"]["eligible"] is True
    assert result.columns["total"]["eligible"] is True
    engine.close()


def test_leakage_patterns_are_prioritized_within_feature_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = pa.table(
        {
            "ordinary": [index % 3 for index in range(100)],
            "post_outcome_state": ["paid", "open"] * 50,
            "target": ["yes", "no"] * 50,
        }
    )
    context, engine = _context(
        tmp_path,
        table,
        {
            "ordinary": ColumnRole.NUMERICAL,
            "post_outcome_state": ColumnRole.CATEGORICAL,
            "target": ColumnRole.TARGET,
        },
    )
    context.target = "target"
    context.config["target_problem"] = {"task": "binary_classification"}
    context.config["leakage_patterns"] = ["post_outcome_*"]
    monkeypatch.setattr("glassbox.eda.analyzers.leakage._FEATURE_CAP", 1)
    analyzer = LeakageAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.SAMPLED,
        Estimate("SAMPLED", 1, 1, 1),
        ("ordinary", "post_outcome_state", "target"),
        {},
        "bounded fixture",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert list(result.columns) == ["post_outcome_state"]
        assert result.columns["post_outcome_state"]["suspicious"] is True
    finally:
        engine.close()


def test_leakage_numeric_encoding_copies_read_only_arrow_backed_values() -> None:
    values = np.asarray([1.0, np.nan, 3.0, 4.0])
    values.setflags(write=False)
    encoded = _encode_feature(pd.Series(values), np.asarray([0, 1, 2]))
    assert encoded is not None
    assert np.isfinite(encoded[0]).all()


def test_datetime_uses_recorded_format_and_counts_invalid_and_null(
    tmp_path: Path,
) -> None:
    table = pa.table({"issued": ["Jan-2020", "Feb-2020", "bad", None]})
    context, engine = _context(
        tmp_path,
        table,
        {"issued": ColumnRole.DATETIME},
        {
            "issued": {
                "date_format_coverage": {"%b-%Y": 1.0},
                "date_format_ambiguous": False,
            }
        },
    )
    context.target = None
    analyzer = DatetimeAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.SAMPLED,
        analyzer.estimate(context),
        ("issued",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert result.columns["issued"]["valid_count_sample"] == 2
        assert result.columns["issued"]["invalid_count_sample"] == 1
        assert result.columns["issued"]["null_count"] == 1
        assert result.columns["issued"]["monthly_buckets"] == {
            "2020-01": 1,
            "2020-02": 1,
        }
    finally:
        engine.close()


def test_datetime_does_not_parse_ambiguous_format(tmp_path: Path) -> None:
    table = pa.table({"date_text": ["01/02/2020", "03/04/2020"]})
    context, engine = _context(
        tmp_path,
        table,
        {"date_text": ColumnRole.DATETIME},
        {
            "date_text": {
                "date_format_coverage": {"%m/%d/%Y": 1.0, "%d/%m/%Y": 1.0},
                "date_format_ambiguous": True,
            }
        },
    )
    analyzer = DatetimeAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.SAMPLED,
        analyzer.estimate(context),
        ("date_text",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert result.columns["date_text"]["valid_count_sample"] == 0
        assert result.columns["date_text"]["ambiguous_format"] is True
        assert result.status == AnalysisStatus.WARNING
    finally:
        engine.close()


def test_datetime_native_timezone_and_dst_are_normalized_to_utc(
    tmp_path: Path,
) -> None:
    values = pa.array(
        [
            datetime(2021, 3, 14, 1, 30, tzinfo=UTC),
            datetime(2021, 3, 14, 3, 30, tzinfo=UTC),
        ],
        type=pa.timestamp("us", tz="UTC"),
    )
    context, engine = _context(
        tmp_path, pa.table({"at": values}), {"at": ColumnRole.DATETIME}
    )
    analyzer = DatetimeAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.EXACT,
        analyzer.estimate(context),
        ("at",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert result.columns["at"]["valid_count"] == 2
        assert result.columns["at"]["min"].endswith("+00:00")
        assert result.columns["at"]["span_seconds"] == 7200
    finally:
        engine.close()


def test_datetime_all_null_values_are_safe(tmp_path: Path) -> None:
    table = pa.table({"empty": pa.array([None, None], type=pa.string())})
    context, engine = _context(
        tmp_path,
        table,
        {"empty": ColumnRole.DATETIME},
        {"empty": {"date_format_coverage": {"%Y-%m-%d": 1.0}}},
    )
    analyzer = DatetimeAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.EXACT,
        analyzer.estimate(context),
        ("empty",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert result.columns["empty"]["valid_count"] == 0
        assert result.columns["empty"]["null_pct"] == 1
        assert result.columns["empty"]["min"] is None
    finally:
        engine.close()


def test_target_exact_class_distribution_excludes_null_and_whitespace(
    tmp_path: Path,
) -> None:
    table = pa.table({"label": ["yes", "yes", "no", None, "  "]})
    context, engine = _context(tmp_path, table, {"label": ColumnRole.TARGET})
    context.target = "label"
    analyzer = TargetAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.STREAMING,
        analyzer.estimate(context),
        ("label",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        summary = result.columns["label"]
        assert summary["class_counts"] == {"no": 1, "yes": 2}
        assert summary["missing_target_count"] == 2
        assert summary["class_prevalence"] == {"no": 1 / 3, "yes": 2 / 3}
    finally:
        engine.close()


def test_numeric_class_labels_are_json_safe_in_decision_ledger(
    tmp_path: Path,
) -> None:
    context, engine = _context(
        tmp_path,
        pa.table({"label": [1] * 95 + [2] * 5}),
        {"label": ColumnRole.TARGET},
    )
    context.target = "label"
    analyzer = TargetAnalyzer()
    plan = plan_analyses([analyzer], context)
    try:
        bundle = run_analyses(plan, context)
        result = bundle.results[0]
        assert result.columns["label"]["class_counts"] == {"1": 95, "2": 5}
        findings = context.ledger.query(stage="eda_findings")
        imbalance = next(
            item for item in findings if item.decision == "imbalanced_target"
        )
        assert imbalance.evidence["counts"] == {"1": 95, "2": 5}
        assert json.loads(context.ledger.export_json())
    finally:
        engine.close()


def test_target_preserves_boolean_labels_and_calculates_regression_stats(
    tmp_path: Path,
) -> None:
    analyzer = TargetAnalyzer()
    bool_context, bool_engine = _context(
        tmp_path,
        pa.table({"label": [True, False, True, None]}),
        {"label": ColumnRole.TARGET},
    )
    bool_context.target = "label"
    bool_plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.STREAMING,
        analyzer.estimate(bool_context),
        ("label",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(bool_context, bool_plan)
        labels = [
            item["label"] for item in result.columns["label"]["class_distribution"]
        ]
        assert labels == [False, True]
    finally:
        bool_engine.close()

    regression_context, regression_engine = _context(
        tmp_path,
        pa.table({"target_value": [0.0, 1.0, 2.0, 100.0]}),
        {"target_value": ColumnRole.TARGET},
    )
    regression_context.target = "target_value"
    regression_context.config["target_problem"] = {"task": "regression"}
    regression_plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.STREAMING,
        analyzer.estimate(regression_context),
        ("target_value",),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(regression_context, regression_plan)
        summary = result.columns["target_value"]
        assert summary["min"] == 0
        assert summary["max"] == 100
        assert summary["zero_prevalence"] == 0.25
        assert summary["outlier_prevalence"] == 0.25
    finally:
        regression_engine.close()


def test_target_without_target_is_a_clear_skip(tmp_path: Path) -> None:
    table = pa.table({"x": [1, 2]})
    context, engine = _context(tmp_path, table, {"x": ColumnRole.NUMERICAL})
    try:
        analyzer = TargetAnalyzer()
        plan = AnalyzerPlan(
            analyzer.name,
            AnalysisMode.SKIP,
            Estimate("SKIP", 0, 0, 0),
            (),
            {},
            "no target",
            analyzer,
        )
        result = analyzer.run(context, plan)
        assert result.status == AnalysisStatus.SKIPPED
        assert "requires --target" in (result.failure_reason or "")
    finally:
        engine.close()


def test_quality_reports_nulls_sentinels_and_shared_missingness(tmp_path: Path) -> None:
    table = pa.table(
        {
            "a": [None, None, 1, 2, 3],
            "b": [None, None, "x", "y", "z"],
            "dti": [999, 1, 2, 3, 4],
        }
    )
    context, engine = _context(
        tmp_path,
        table,
        {
            "a": ColumnRole.NUMERICAL,
            "b": ColumnRole.CATEGORICAL,
            "dti": ColumnRole.NUMERICAL,
        },
    )
    context.config["sentinel_values"] = {"dti": [999]}
    analyzer = QualityAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.SAMPLED,
        analyzer.estimate(context),
        tuple(table.column_names),
        {},
        "test",
        analyzer,
    )
    try:
        result = analyzer.run(context, plan)
        assert result.columns["a"]["null_count"] == 2
        assert result.columns["dti"]["sentinel_counts_sample"] == [
            {"value": 999, "count": 1}
        ]
        assert any(
            item.code == "overlapping_structural_missingness"
            for item in result.findings
        )
    finally:
        engine.close()


def test_pairwise_association_reference_values_and_degenerate_cases() -> None:
    numerical = _associate(
        [1, 2, 3, 4], [4, 3, 2, 1], ColumnRole.NUMERICAL, ColumnRole.NUMERICAL, 20, 2
    )
    assert numerical[0][1] == -1
    assert numerical[1][1] == -1
    constant = _associate(
        [1, 1, 1], [2, 3, 4], ColumnRole.NUMERICAL, ColumnRole.NUMERICAL, 20, 2
    )
    assert all(item[1] is None for item in constant)
    mixed = _associate(
        [1, 1, 4, 4],
        ["a", "a", "b", "b"],
        ColumnRole.NUMERICAL,
        ColumnRole.CATEGORICAL,
        20,
        2,
    )
    assert mixed[0][0] == "correlation_ratio_eta"
    assert mixed[0][1] == 1
    categorical = _associate(
        ["a", "a", "b", "b"],
        ["x", "x", "y", "y"],
        ColumnRole.CATEGORICAL,
        ColumnRole.CATEGORICAL,
        20,
        2,
    )
    assert categorical[0][0] == "cramers_v"
    assert categorical[0][1] == 1
    tied = _associate(
        [1, 1, 2], [1, 2, 3], ColumnRole.NUMERICAL, ColumnRole.NUMERICAL, 20, 2
    )
    assert tied[1][1] == pytest.approx(0.8660254)
    independent = _associate(
        [1, -1, -1, 1],
        [-1, 1, -1, 1],
        ColumnRole.NUMERICAL,
        ColumnRole.NUMERICAL,
        20,
        2,
    )
    assert independent[0][1] == pytest.approx(0)
    assert independent[1][1] == pytest.approx(0)


def test_correlation_analyzer_is_bounded_and_reproducible(tmp_path: Path) -> None:
    table = pa.table(
        {
            "x": [1, 2, 3, 4, 5],
            "y": [2, 4, 6, 8, 10],
            "category": ["a", "a", "b", "b", "b"],
        }
    )
    context, engine = _context(
        tmp_path,
        table,
        {
            "x": ColumnRole.NUMERICAL,
            "y": ColumnRole.NUMERICAL,
            "category": ColumnRole.CATEGORICAL,
        },
    )
    analyzer = CorrelationAnalyzer()
    plan = AnalyzerPlan(
        analyzer.name,
        AnalysisMode.SAMPLED,
        analyzer.estimate(context),
        tuple(table.column_names),
        {},
        "test",
        analyzer,
    )
    try:
        first = analyzer.run(context, plan)
        second = analyzer.run(context, plan)
        assert first.columns["associations"] == second.columns["associations"]
        xy = next(
            item
            for item in first.columns["associations"]["items"]
            if item["left"] == "x" and item["right"] == "y"
        )
        assert xy["value"] == pytest.approx(1)
        assert first.columns["associations"]["evaluated_pairs"] == 3
        context.config["correlation_max_pairs"] = 1
        bounded_plan = AnalyzerPlan(
            analyzer.name,
            AnalysisMode.SAMPLED,
            analyzer.estimate(context),
            tuple(table.column_names),
            {},
            "bounded pair regression",
            analyzer,
        )
        bounded = analyzer.run(context, bounded_plan)
        assert bounded.columns["associations"]["evaluated_pairs"] == 1
        assert bounded.columns["associations"]["skipped_pairs"] == 2
    finally:
        engine.close()


def test_planner_skips_sampled_quality_when_full_width_memory_does_not_fit(
    tmp_path: Path,
) -> None:
    table = pa.table({"x": [1, 2, 3, 4, 5]})
    context, engine = _context(tmp_path, table, {"x": ColumnRole.NUMERICAL})
    context.profile = context.profile.model_copy(
        update={"rows": 200_000, "columns": 200}
    )
    analyzer = QualityAnalyzer()
    context.config.update({"quality_max_columns": 200, "quality_sample_rows": 200_000})
    context.config["analyzers_by_name"] = {analyzer.name: analyzer}
    try:
        plan = plan_analyses([analyzer], context)
        assert plan.items[0].mode == AnalysisMode.SKIP
        assert "memory" in plan.items[0].reason
        entry = context.ledger.query(stage="analysis_planning")[-1]
        assert entry.decision == "mode=SKIP"
        assert entry.evidence["est_peak_bytes"] > entry.evidence["memory_limit_bytes"]
    finally:
        engine.close()
