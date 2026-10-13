import time
from pathlib import Path

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import MemoryLimitError
from glassbox.eda.analyzer import AnalysisContext, Estimate
from glassbox.eda.cost_model import CostModel
from glassbox.eda.models import (
    AnalysisMode,
    AnalysisResult,
    AnalysisStatus,
    Finding,
    Severity,
)
from glassbox.eda.planner import AnalyzerPlan, plan_analyses
from glassbox.eda.scheduler import run_analyses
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
from glassbox.storage.local import LocalDatasetStorage


def _context(tmp_path: Path) -> AnalysisContext:
    profile = DatasetProfile(
        profiler_version="test",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        rows=100,
        columns=1,
        file_size_bytes=100,
        estimated_memory_bytes=1000,
        missingness=MissingnessSummary(
            columns_with_nulls=0, worst_columns=[], total_null_cells=0
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=0, full_row_duplicate_fraction=0.0
        ),
        column_profiles=[
            ColumnProfile(
                name="x",
                dtype="DOUBLE",
                null_count=0,
                null_pct=0.0,
                distinct_count=100,
            )
        ],
        seconds=0,
        analysis_status={},
    )
    ledger = Ledger(InMemoryLedgerStore(), "run")
    return AnalysisContext(
        engine=None,  # type: ignore[arg-type]
        dataset_ref=DatasetRef(path=tmp_path / "unused.parquet"),
        dataset_hash="a" * 64,
        profile=profile,
        classification=[
            ColumnClassification(
                name="x",
                role=ColumnRole.NUMERICAL,
                confidence=1,
                reasons=["test"],
                evidence={},
            )
        ],
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        config={},
        deadline=time.monotonic() + 60,
        ledger=ledger,
        storage=LocalDatasetStorage(tmp_path / "home"),
    )


class _Analyzer:
    version = "1"
    requires = ("profile", "classification")
    roles = ("NUMERICAL",)

    def __init__(self, name: str, failure: bool = False) -> None:
        self.name = name
        self.failure = failure
        self.calls = 0

    def estimate(self, context: AnalysisContext) -> Estimate:
        return Estimate("EXACT", 0.01, 100, 1)

    def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
        self.calls += 1
        if self.failure:
            raise RuntimeError("injected failure")
        return AnalysisResult(
            analyzer=self.name,
            version=self.version,
            status=AnalysisStatus.SUCCESS,
            mode=plan.mode,
            columns={"x": {"value": 1}},
            findings=[
                Finding(
                    severity=Severity.INFO,
                    code="test_finding",
                    message="cached finding",
                    columns=["x"],
                    evidence={"value": 1},
                    recommendation="Inspect the value.",
                )
            ],
            columns_analyzed=1,
        )


def test_scheduler_failure_isolation_and_result_cache(tmp_path: Path) -> None:
    context = _context(tmp_path)
    good = _Analyzer("good")
    failed = _Analyzer("failed", failure=True)
    objects = [good, failed]
    context.config["analyzers_by_name"] = {item.name: item for item in objects}
    plan = plan_analyses(objects, context)
    result = run_analyses(plan, context)
    assert [item.status for item in result.results] == [
        AnalysisStatus.SUCCESS,
        AnalysisStatus.FAILED,
    ]
    assert len(result.results[1].traceback or "") > 0
    assert len(result.results[1].traceback or "") <= 8192
    second = run_analyses(plan, context)
    assert good.calls == 1
    assert second.results[0].status == AnalysisStatus.SUCCESS
    assert len(context.ledger.query(stage="eda_findings")) == 2
    cache_files = list((tmp_path / "home" / "analyses" / ("a" * 64)).iterdir())
    assert cache_files
    assert all(
        set(path.name)
        <= set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.")
        for path in cache_files
    )


def test_corrupt_analysis_cache_is_ledgered_and_recomputed(tmp_path: Path) -> None:
    context = _context(tmp_path)
    analyzer = _Analyzer("cached")
    context.config["analyzers_by_name"] = {analyzer.name: analyzer}
    plan = plan_analyses([analyzer], context)
    assert run_analyses(plan, context).results[0].status == AnalysisStatus.SUCCESS
    cache_files = list(
        (tmp_path / "home" / "analyses" / ("a" * 64)).glob("cached_1_*.json")
    )
    assert len(cache_files) == 1
    cache_files[0].write_text("{broken", encoding="utf-8")

    result = run_analyses(plan, context)

    assert result.results[0].status == AnalysisStatus.SUCCESS
    assert analyzer.calls == 2
    entries = context.ledger.query(stage="analysis_cache")
    assert len(entries) == 1
    assert entries[0].decision == "corrupt_cache_invalidated"
    assert "ValidationError" in str(entries[0].evidence["error"])


def test_scheduler_retries_typed_memory_failure_in_sampled_mode(
    tmp_path: Path,
) -> None:
    context = _context(tmp_path)

    class RetryAnalyzer(_Analyzer):
        def run(self, context: AnalysisContext, plan: AnalyzerPlan) -> AnalysisResult:
            self.calls += 1
            if self.calls == 1:
                raise MemoryLimitError("injected")
            return AnalysisResult(
                analyzer=self.name,
                version=self.version,
                status=AnalysisStatus.SUCCESS,
                mode=plan.mode,
                columns_analyzed=1,
            )

    analyzer = RetryAnalyzer("retry")
    context.config["analyzers_by_name"] = {analyzer.name: analyzer}
    result = run_analyses(plan_analyses([analyzer], context), context)
    assert analyzer.calls == 2
    assert result.results[0].mode == AnalysisMode.SAMPLED


def test_cache_identity_changes_with_config_and_analyzer_version(
    tmp_path: Path,
) -> None:
    context = _context(tmp_path)
    analyzer = _Analyzer("versioned")
    context.config["analyzers_by_name"] = {analyzer.name: analyzer}
    plan = plan_analyses([analyzer], context)
    run_analyses(plan, context)
    context.config["setting"] = "changed"
    run_analyses(plan, context)
    assert analyzer.calls == 2
    analyzer.version = "2"
    run_analyses(plan, context)
    assert analyzer.calls == 3


def test_scheduler_topologically_orders_and_skips_missing_requirement(
    tmp_path: Path,
) -> None:
    context = _context(tmp_path)
    dependent = _Analyzer("dependent")
    dependent.requires = ("base",)
    base = _Analyzer("base")
    missing = _Analyzer("missing")
    missing.requires = ("not-registered",)
    context.config["analyzers_by_name"] = {
        item.name: item for item in (dependent, base, missing)
    }
    plan = plan_analyses([dependent, base, missing], context)
    result = run_analyses(plan, context)
    names = [item.analyzer for item in result.results]
    assert names.index("base") < names.index("dependent")
    missing_result = next(item for item in result.results if item.analyzer == "missing")
    assert missing_result.status == AnalysisStatus.SKIPPED


def test_planner_skips_when_sampled_cost_cannot_fit(tmp_path: Path) -> None:
    context = _context(tmp_path)
    context.budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
    analyzer = _Analyzer("slow")
    context.deadline = time.monotonic() - 1
    plan = plan_analyses([analyzer], context, time_budget_seconds=0)
    assert plan.items[0].mode == AnalysisMode.SKIP
    entry = context.ledger.query(stage="analysis_planning")[0]
    assert "est_seconds" in entry.evidence


def test_measured_cost_model_stays_between_one_and_two_times_actual() -> None:
    model = CostModel()
    measured = {
        "numerical": [
            (100_000, 29, 0.91544),
            (500_000, 29, 1.819),
            (1_000_000, 29, 3.014),
            (2_000_000, 29, 5.291),
        ],
        "categorical": [
            (100_000, 14, 0.165),
            (500_000, 14, 0.257),
            (1_000_000, 14, 0.323),
            (2_000_000, 14, 0.496),
        ],
    }
    for rows in (100_000, 500_000, 1_000_000, 2_000_000):
        numerical = next(item for item in measured["numerical"] if item[0] == rows)
        categorical = next(item for item in measured["categorical"] if item[0] == rows)
        numeric_estimate = (
            model.numerical_exact_fixed_seconds
            + (numerical[0] * numerical[1] / 1_000_000)
            * model.numerical_exact_seconds_per_million_cells
        )
        categorical_estimate = (
            model.categorical_exact_fixed_seconds
            + (categorical[0] * categorical[1] / 1_000_000)
            * model.categorical_exact_seconds_per_million_cells
        )
        assert 1 <= numeric_estimate / numerical[2] <= 2
        assert 1 <= categorical_estimate / categorical[2] <= 2
    real_rows, real_columns, real_seconds = 2_260_668, 22, 0.6011658
    real_estimate = (
        model.categorical_exact_fixed_seconds
        + (real_rows * real_columns / 1_000_000)
        * model.categorical_exact_seconds_per_million_cells
    )
    assert 1 <= real_estimate / real_seconds <= 2


def test_planner_caps_150_columns_in_role_priority_order(tmp_path: Path) -> None:
    context = _context(tmp_path)
    names = [f"numeric_{index:03d}" for index in range(120)] + [
        f"category_{index:03d}" for index in range(30)
    ]
    context.profile = context.profile.model_copy(
        update={
            "columns": len(names),
            "column_profiles": [
                ColumnProfile(
                    name=name,
                    dtype="DOUBLE" if name.startswith("numeric") else "VARCHAR",
                    null_count=0,
                    null_pct=0,
                    distinct_count=10,
                )
                for name in names
            ],
        }
    )
    context.classification = [
        ColumnClassification(
            name=name,
            role=(
                ColumnRole.NUMERICAL
                if name.startswith("numeric")
                else ColumnRole.CATEGORICAL
            ),
            confidence=1,
            reasons=["fixture"],
            evidence={},
        )
        for name in names
    ]
    analyzer = _Analyzer("numeric")
    plan = plan_analyses([analyzer], context, column_cap=100)
    chosen = plan.items[0].columns
    assert len(chosen) == 100
    assert all(name.startswith("numeric") for name in chosen)
    decision = context.ledger.query(stage="analysis_planning")[0]
    assert decision.evidence["columns"] == 100
    assert len(decision.evidence["columns_skipped"]) == 50
