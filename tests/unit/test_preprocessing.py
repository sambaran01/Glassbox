"""Preprocessing planner, transformer, and portable spec tests."""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pandas.testing import assert_frame_equal

from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, ResourceEstimateError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger.ledger import Ledger
from glassbox.ledger.store import InMemoryLedgerStore
from glassbox.modeling.preprocessing.builder import build_preprocessor
from glassbox.modeling.preprocessing.loader import load_features
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import (
    check_fits,
    estimate_memory_breakdown,
    estimate_memory_bytes,
    memory_estimate_status,
    plan_preprocessing,
)
from glassbox.modeling.preprocessing.portable import (
    fit_preprocessor_in_groups,
    transform_in_batches,
)
from glassbox.modeling.preprocessing.spec import (
    PreprocessingSpec,
)
from glassbox.modeling.preprocessing.transformers import (
    BooleanCaster,
    BoundedQuantileTransformer,
    CategoryCaster,
    DatetimeFeatures,
    FrequencyEncoder,
    MissingIndicator,
)
from glassbox.modeling.problem import ProblemSpec, detect_problem
from glassbox.modeling.split import (
    SplitSpec,
    make_split,
    nested_training_sample,
    resolve_split_strategy,
)
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.models import (
    AnalysisStatus,
    ColumnClassification,
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
)


def _profile(
    specs: list[tuple[str, str, ColumnRole, int, float]], rows: int = 100
) -> tuple[DatasetProfile, list[ColumnClassification]]:
    columns: list[ColumnProfile] = []
    classifications: list[ColumnClassification] = []
    for name, dtype, role, distinct, null_pct in specs:
        columns.append(
            ColumnProfile(
                name=name,
                dtype=dtype,
                null_count=int(rows * null_pct),
                null_pct=null_pct,
                distinct_count=distinct,
                distinct_is_exact=True,
                unique_ratio=distinct / max(1, rows - int(rows * null_pct)),
                avg_length=12.0 if dtype == "VARCHAR" else None,
            )
        )
        classifications.append(
            ColumnClassification(
                name=name,
                role=role,
                confidence=0.9,
                reasons=[f"test role {role.value}"],
                evidence={"dtype": dtype},
            )
        )
    return (
        DatasetProfile(
            profiler_version="test",
            dataset_hash="a" * 64,
            schema_hash="b" * 64,
            rows=rows,
            columns=len(columns),
            file_size_bytes=100,
            estimated_memory_bytes=rows * len(columns) * 8,
            missingness=MissingnessSummary(
                columns_with_nulls=sum(item.null_count > 0 for item in columns),
                worst_columns=[],
                total_null_cells=sum(item.null_count or 0 for item in columns),
            ),
            duplicates=DuplicateSummary(
                full_row_duplicates=0, full_row_duplicate_fraction=0
            ),
            column_profiles=columns,
            seconds=0,
            analysis_status={"profile": AnalysisStatus.SUCCESS},
        ),
        classifications,
    )


def _problem() -> ProblemSpec:
    return ProblemSpec(
        target="target",
        task="binary_classification",
        classes=["no", "yes"],
        positive_class="yes",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=0,
    )


def _spec(family: str) -> PreprocessingSpec:
    return PreprocessingSpec(
        model_family=family,  # type: ignore[arg-type]
        included_columns=['measure "🧪', "kind", "many", "when", "flag"],
        excluded_columns=[],
        numeric_columns=['measure "🧪'],
        numeric_standard_columns=['measure "🧪'],
        boolean_columns=["flag"],
        categorical_low_columns=["kind"] if family == "linear" else [],
        categorical_high_columns=["many"],
        datetime_columns=["when"],
        gbdt_categorical_columns=["kind"] if family == "gbdt" else [],
        target="target",
        numeric_impute_strategy="median",
        scale_numeric=family == "linear",
        log_transform_numeric=False,
        min_frequency=2,
        frequency_smoothing=1,
        missing_indicator_columns=['measure "🧪', "kind", "when"],
        nan_policy="impute_and_indicate" if family == "linear" else "preserve",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
    )


def test_train_fitted_transformers_learn_only_training_rows() -> None:
    train = pd.DataFrame(
        {
            'kind "☃': ["a", "a", "b"],
            "when": pd.to_datetime(["2020-01-01", "2020-01-03", None]),
        }
    )
    original = train.copy(deep=True)
    frequency = FrequencyEncoder(smoothing=1).fit(train[['kind "☃']])
    dates = DatetimeFeatures().fit(train[["when"]])
    categories = CategoryCaster().fit(train[['kind "☃']])
    learned_frequency = frequency.frequencies_.copy()
    learned_minimum = dates.training_min_.copy()
    learned_categories = categories.categories_.copy()

    validation = pd.DataFrame(
        {
            'kind "☃': ["new", None],
            "when": pd.to_datetime(["2030-01-01", "2040-01-01"]),
        }
    )
    frequency.transform(validation[['kind "☃']])
    dates.transform(validation[["when"]])
    categories.transform(validation[['kind "☃']])
    assert frequency.frequencies_ == learned_frequency
    assert dates.training_min_ == learned_minimum
    assert categories.categories_ == learned_categories
    assert_frame_equal(train, original)
    assert frequency.transform(validation[['kind "☃']]).iloc[0, 0] == 0
    assert pd.isna(categories.transform(validation[['kind "☃']]).iloc[0, 0])
    assert dates.transform(validation[["when"]]).iloc[0, -1] > 0


def test_pipeline_learns_statistics_only_from_training_rows() -> None:
    train = pd.DataFrame(
        {
            'measure "🧪': [1.0, 3.0, np.nan, 5.0],
            "kind": ["a", "a", "b", "b"],
            "many": ["x", "x", "y", "y"],
            "when": pd.to_datetime(["2020-01-01", "2020-01-03", None, "2020-01-05"]),
            "flag": [True, False, True, False],
        }
    )
    pipeline = build_preprocessor(_spec("linear")).fit(train)
    numeric = pipeline.named_transformers_["numeric_standard"]
    categorical = pipeline.named_transformers_["categorical_low"]
    high = pipeline.named_transformers_["categorical_high"]
    dates = pipeline.named_transformers_["datetime"].named_steps["parts"]
    learned = (
        numeric.named_steps["impute"].statistics_.copy(),
        numeric.named_steps["scale"].mean_.copy(),
        [values.copy() for values in categorical.categories_],
        high.named_steps["encode"].frequencies_.copy(),
        dates.training_min_.copy(),
    )
    changed_valid_test = pd.DataFrame(
        {
            'measure "🧪': [1000.0, 2000.0],
            "kind": ["unseen", "unseen"],
            "many": ["new", "new"],
            "when": pd.to_datetime(["2040-01-01", "2050-01-01"]),
            "flag": [None, True],
        }
    )
    output = pipeline.transform(changed_valid_test)
    assert output.shape[0] == 2
    assert np.array_equal(numeric.named_steps["impute"].statistics_, learned[0])
    assert np.array_equal(numeric.named_steps["scale"].mean_, learned[1])
    assert all(
        np.array_equal(actual, before)
        for actual, before in zip(categorical.categories_, learned[2], strict=True)
    )
    assert high.named_steps["encode"].frequencies_ == learned[3]
    assert dates.training_min_ == learned[4]


def test_transformers_support_all_null_empty_and_hostile_columns() -> None:
    empty = pd.DataFrame({'name with spaces "雪': pd.Series(dtype=object)})
    for transformer in (
        BooleanCaster(),
        FrequencyEncoder(),
        CategoryCaster(),
        MissingIndicator(),
    ):
        fitted = transformer.fit(empty)
        assert fitted.transform(empty).empty
        assert len(fitted.get_feature_names_out()) == 1

    all_null = pd.DataFrame({"all-null": [None, None]})
    encoded = FrequencyEncoder().fit_transform(all_null)
    cast = CategoryCaster().fit_transform(all_null)
    flags = MissingIndicator().fit_transform(all_null)
    assert encoded["all-null"].tolist() == [0.0, 0.0]
    assert cast["all-null"].isna().all()
    assert flags["all-null__missing"].tolist() == [True, True]


def test_portable_boolean_cast_supports_yes_no_flags() -> None:
    from glassbox.modeling.preprocessing.portable import cast_feature_frame

    frame = pd.DataFrame({"flag": ["Y", "N", None, " y "]})
    linear = cast_feature_frame(
        frame,
        {
            "numeric_columns": [],
            "boolean_columns": ["flag"],
            "categorical_low_columns": [],
            "categorical_high_columns": [],
            "gbdt_categorical_columns": [],
            "datetime_columns": [],
            "model_family": "linear",
        },
    )
    assert linear["flag"].dtype == np.float32
    assert linear["flag"].tolist()[:2] == [1.0, 0.0]
    assert pd.isna(linear.loc[2, "flag"])

    gbdt = cast_feature_frame(
        frame,
        {
            "numeric_columns": [],
            "boolean_columns": ["flag"],
            "categorical_low_columns": [],
            "categorical_high_columns": [],
            "gbdt_categorical_columns": [],
            "datetime_columns": [],
            "model_family": "gbdt",
        },
    )
    assert str(gbdt["flag"].dtype) == "boolean"
    assert gbdt["flag"].tolist()[:2] == [True, False]


def test_datetime_features_use_train_min_and_emit_names() -> None:
    train = pd.DataFrame({"event date": pd.to_datetime(["2020-03-04", "2020-03-05"])})
    transformer = DatetimeFeatures().fit(train)
    validation = pd.DataFrame({"event date": pd.to_datetime(["2020-03-07", None])})
    transformed = transformer.transform(validation)
    assert transformed.loc[0, "event date__days_since_train_min"] == 3
    assert transformed.loc[1].isna().all()
    assert list(transformer.get_feature_names_out()) == [
        "event date__year",
        "event date__month",
        "event date__day",
        "event date__weekday",
        "event date__hour",
        "event date__days_since_train_min",
    ]


def test_transformer_sources_only_import_supported_dependencies() -> None:
    classes = [
        BoundedQuantileTransformer,
        BooleanCaster,
        FrequencyEncoder,
        DatetimeFeatures,
        CategoryCaster,
        MissingIndicator,
    ]
    for transformer in classes:
        source = inspect.getsource(transformer)
        ast.parse(source)
    module = Path(inspect.getsourcefile(FrequencyEncoder) or "").read_text()
    tree = ast.parse(module)
    allowed = {"numpy", "pandas", "sklearn", "__future__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] in allowed for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] in allowed


def test_planner_routes_columns_records_exclusions_and_round_trips() -> None:
    profile, classes = _profile(
        [
            ("target", "VARCHAR", ColumnRole.TARGET, 2, 0),
            ("customer_id", "BIGINT", ColumnRole.IDENTIFIER, 100, 0),
            ("constant", "DOUBLE", ColumnRole.CONSTANT, 1, 0),
            ("measure", "DOUBLE", ColumnRole.NUMERICAL, 80, 0.1),
            ("flag", "BOOLEAN", ColumnRole.BOOLEAN, 2, 0),
            ("few", "VARCHAR", ColumnRole.CATEGORICAL, 5, 0),
            ("many", "VARCHAR", ColumnRole.HIGH_CARDINALITY, 100, 0),
            ("merchant_code", "VARCHAR", ColumnRole.HIGH_CARDINALITY, 50_000, 0),
            ("when", "TIMESTAMP", ColumnRole.DATETIME, 100, 0.1),
            ("free text", "VARCHAR", ColumnRole.TEXT, 90, 0),
        ]
    )
    ledger = Ledger(InMemoryLedgerStore(), "planner")
    linear = plan_preprocessing(profile, classes, _problem(), "linear", ledger=ledger)
    gbdt = plan_preprocessing(profile, classes, _problem(), "gbdt")
    assert "customer_id" not in linear.included_columns
    assert "constant" not in linear.included_columns
    assert linear.categorical_low_columns == ["few"]
    assert linear.categorical_high_columns == ["many", "merchant_code"]
    assert "many" in gbdt.gbdt_categorical_columns
    assert "merchant_code" in gbdt.categorical_high_columns
    assert linear.missing_indicator_columns == ["measure", "when"]
    assert linear.numeric_standard_columns == ["measure"]
    assert any("Constant" in item.reason for item in linear.excluded_columns)
    assert (
        len(
            [
                item
                for item in ledger.query(stage="preprocessing")
                if item.subject != "leakage_detection"
            ]
        )
        >= profile.columns
    )
    encoded = linear.model_dump_json()
    assert type(linear).model_validate_json(encoded) == linear

    forced = plan_preprocessing(
        profile,
        classes,
        _problem(),
        "linear",
        overrides={"customer_id": "include"},
        ledger=ledger,
    )
    assert "customer_id" in forced.numeric_columns
    assert any(item.actor == "user" for item in ledger.query(include_superseded=True))
    with pytest.raises(DataError, match="unknown columns"):
        plan_preprocessing(
            profile,
            classes,
            _problem(),
            "linear",
            overrides={"missing": "include"},
        )


def test_planner_selects_quantile_scaling_from_profile_and_records_evidence() -> None:
    profile, classes = _profile(
        [
            ("target", "INTEGER", ColumnRole.TARGET, 2, 0),
            ("heavy", "DOUBLE", ColumnRole.NUMERICAL, 90, 0),
        ]
    )
    columns = [
        item.model_copy(update={"skewness": 8.0, "kurtosis": 90.0})
        if item.name == "heavy"
        else item
        for item in profile.column_profiles
    ]
    profile = profile.model_copy(update={"column_profiles": columns})
    ledger = Ledger(InMemoryLedgerStore(), "scale-policy")
    plan = plan_preprocessing(profile, classes, _problem(), "linear", ledger=ledger)
    assert plan.numeric_quantile_columns == ["heavy"]
    assert plan.numeric_standard_columns == []
    choice = next(
        entry
        for entry in ledger.query(stage="preprocessing")
        if entry.subject == "heavy" and entry.decision.startswith("numeric_scaling")
    )
    assert choice.evidence["statistic"] == "skewness"
    assert choice.evidence["value"] == 8.0


def test_linear_transforms_are_float32_finite_and_bounded() -> None:
    spec = _spec("linear")
    frame = pd.DataFrame(
        {
            'measure "🧪': np.asarray(
                [1.0, 2.0, 3.0, 1_000_000.0] * 100, dtype=np.float32
            ),
            "kind": ["a", "b", "a", "c"] * 100,
            "many": [f"level-{i % 80}" for i in range(400)],
            "when": pd.date_range("2020-01-01", periods=400),
            "flag": [True, False, True, False] * 100,
        }
    )
    fitted = build_preprocessor(spec).fit(frame)
    output = fitted.transform(frame)
    assert all(dtype == np.dtype("float32") for dtype in output.dtypes)
    assert np.isfinite(output.to_numpy()).all()
    assert float(np.nanmax(output.std(axis=0).to_numpy())) < 10.0


def test_bounded_quantile_transform_has_a_deterministic_fit_bound() -> None:
    values = np.linspace(-5, 5, 2_000, dtype=np.float32).reshape(-1, 1)
    transformer = BoundedQuantileTransformer(
        n_quantiles=1000, random_state=42, subsample=100_000
    ).fit(values)
    assert transformer.transformer_.subsample <= 100_000
    assert transformer.transformer_.n_quantiles <= 1_000


def test_estimate_and_budget_guard_report_bytes_and_m4() -> None:
    profile, classes = _profile(
        [
            ("target", "DOUBLE", ColumnRole.TARGET, 100, 0),
            ("x", "DOUBLE", ColumnRole.NUMERICAL, 100, 0),
        ],
        rows=1_000,
    )
    spec = plan_preprocessing(profile, classes, _problem(), "linear")
    estimate = estimate_memory_bytes(spec, 1_000, profile)
    assert estimate > 8_000
    check_fits(ResourceBudget(memory_gb=2, threads=1, time_minutes=1), estimate)
    with pytest.raises(ResourceEstimateError, match="70%.*one-hot threshold"):
        check_fits(ResourceBudget(memory_gb=2, threads=1, time_minutes=1), 2**31)
    breakdown = estimate_memory_breakdown(spec, 1_000, profile)
    assert breakdown["group_output_widths"]["numeric"] == 1
    assert breakdown["raw_loaded_frame_estimate_bytes"] > 0
    assert breakdown["allowed_bytes_at_70_percent"] is None
    assert memory_estimate_status(150 * 1024**2, 100) == "within_calibration"
    assert memory_estimate_status(90 * 1024**2, 100) == "underestimate"
    assert memory_estimate_status(170 * 1024**2, 100) == "overestimate"


def test_nested_training_samples_are_deterministic_and_prefixes() -> None:
    labels = np.array([0] * 80 + [1] * 20)
    indices = np.arange(len(labels), dtype=np.int64)
    small = nested_training_sample(indices, labels, 30, 7, stratified=True)
    large = nested_training_sample(indices, labels, 60, 7, stratified=True)
    repeated = nested_training_sample(indices, labels, 30, 7, stratified=True)
    assert np.array_equal(small, large[:30])
    assert np.array_equal(small, repeated)
    assert abs(np.mean(labels[small]) - 0.2) < 0.04


def test_training_mode_uses_full_split_when_estimated_to_fit() -> None:
    profile, classes = _profile(
        [
            ("target", "INTEGER", ColumnRole.TARGET, 2, 0),
            ("x", "DOUBLE", ColumnRole.NUMERICAL, 100, 0),
        ],
        rows=1000,
    )
    spec = plan_preprocessing(profile, classes, _problem(), "linear")
    selected, used, estimate = choose_training_mode(
        spec, profile, 600, ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
    )
    assert selected.training_mode == "IN_MEMORY"
    assert used == 600
    assert estimate > 0


def test_training_mode_samples_largest_fitting_train_size() -> None:
    columns = [("target", "INTEGER", ColumnRole.TARGET, 2, 0.0)] + [
        (f"x{i}", "DOUBLE", ColumnRole.NUMERICAL, 100, 0.0) for i in range(45)
    ]
    profile, classes = _profile(columns, rows=2_000_000)
    spec = plan_preprocessing(profile, classes, _problem(), "linear")
    selected, used, estimate = choose_training_mode(
        spec,
        profile,
        1_200_000,
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    assert selected.training_mode == "SAMPLED"
    assert 50_000 <= used < 1_200_000
    assert estimate <= int(2 * 1024**3 * 0.7)


def test_training_mode_refuses_when_minimum_sample_cannot_fit() -> None:
    columns = [("target", "INTEGER", ColumnRole.TARGET, 2, 0.0)] + [
        (f"x{i}", "DOUBLE", ColumnRole.NUMERICAL, 100, 0.0) for i in range(1500)
    ]
    profile, classes = _profile(columns, rows=2_000_000)
    spec = plan_preprocessing(profile, classes, _problem(), "linear")
    with pytest.raises(ResourceEstimateError, match="minimum 50,000-row.*M4"):
        choose_training_mode(
            spec,
            profile,
            1_200_000,
            ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )


def test_loader_projects_columns_drops_null_targets_and_uses_float32(
    tmp_path: Path,
) -> None:
    profile, classifications = _profile(
        [
            ("target", "INTEGER", ColumnRole.TARGET, 2, 0.25),
            ("measure", "DOUBLE", ColumnRole.NUMERICAL, 3, 0),
            ("row key", "BIGINT", ColumnRole.IDENTIFIER, 4, 0),
        ],
        rows=4,
    )
    path = tmp_path / "loader.parquet"
    pq.write_table(
        pa.table(
            {
                "target": [0, None, 1, 1],
                "measure": [1.0, 2.0, None, 4.0],
                "row key": [10, 11, 12, 13],
            }
        ),
        path,
    )
    problem = ProblemSpec(
        target="target",
        task="binary_classification",
        classes=["0", "1"],
        positive_class="1",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=1,
    )
    spec = plan_preprocessing(profile, classifications, problem, "linear")
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=1)
    with DuckDBEngine(budget, tmp_path) as engine:
        X, y, row_index = load_features(
            engine,
            DatasetRef(path=path),
            spec,
            problem,
            profile=profile,
            budget=budget,
        )
    assert list(X.columns) == ["measure"]
    assert str(X["measure"].dtype) == "float32"
    assert y.tolist() == [0.0, 1.0, 1.0]
    assert row_index.tolist() == [0, 2, 3]


def test_loader_reads_selected_rows_in_arrow_before_pandas(tmp_path: Path) -> None:
    profile, classifications = _profile(
        [
            ("target", "INTEGER", ColumnRole.TARGET, 2, 0),
            ("measure", "DOUBLE", ColumnRole.NUMERICAL, 3, 0),
        ],
        rows=4,
    )
    path = tmp_path / "selected.parquet"
    pq.write_table(pa.table({"target": [0, 0, 1, 1], "measure": [1, 2, 3, 4]}), path)
    problem = ProblemSpec(
        target="target",
        task="binary_classification",
        classes=["0", "1"],
        positive_class="1",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=0,
    )
    spec = plan_preprocessing(profile, classifications, problem, "linear")
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    ) as engine:
        X, y, row_index = load_features(
            engine,
            DatasetRef(path=path),
            spec,
            problem,
            profile=profile,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
            row_indices=np.array([1, 3], dtype=np.int64),
        )
    assert X["measure"].tolist() == [2.0, 4.0]
    assert y.tolist() == [0, 1]
    assert row_index.tolist() == [1, 3]


@pytest.mark.slow
def test_generated_data_end_to_end_for_both_preprocessing_families(
    tmp_path: Path,
) -> None:
    from benchmarks.generate import generate

    from glassbox.storage.local import LocalDatasetStorage

    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=20)
    settings = Settings(home=tmp_path / "home", _env_file=None)
    storage = LocalDatasetStorage(settings.home)
    source = generate(20_000, tmp_path / "generated.parquet", seed=42)
    report = ingest_dataset(source, storage, settings, budget)
    dataset_ref = DatasetRef(
        path=storage.dataset_path(report.dataset_hash) / "data.parquet"
    )
    ledger = Ledger(InMemoryLedgerStore(), "end-to-end")
    with DuckDBEngine(budget, tmp_path / "temp", settings=settings) as engine:
        profile = profile_dataset(
            engine,
            dataset_ref,
            ledger,
            ProfilerConfig(),
            budget,
            storage=storage,
            dataset_hash=report.dataset_hash,
            schema_hash=report.schema_hash,
        )
        classifications = classify_columns(
            profile,
            ClassifierConfig(),
            target="churn",
            engine=engine,
            dataset_ref=dataset_ref,
            storage=storage,
        )
        target_counts = {
            str(value.value): value.count
            for value in next(
                column for column in profile.column_profiles if column.name == "churn"
            ).top_values
        }
        problem = detect_problem(
            profile,
            classifications,
            "churn",
            ledger=ledger,
            target_counts=target_counts,
        )
        labels = (
            engine.to_arrow(dataset_ref, columns=["churn"])
            .to_pandas()["churn"]
            .dropna()
        )
        resolution = resolve_split_strategy(
            labels.to_numpy(), SplitSpec(), task=problem.task, ledger=ledger
        )
        split = make_split(labels.to_numpy(), resolution.spec, run_id="end-to-end")
        X_by_family: dict[str, pd.DataFrame] = {}
        for family in ("linear", "gbdt"):
            preprocessing = plan_preprocessing(
                profile,
                classifications,
                problem,
                family,  # type: ignore[arg-type]
                ledger=ledger,
            )
            X, y_values, _ = load_features(
                engine,
                dataset_ref,
                preprocessing,
                problem,
                profile=profile,
                budget=budget,
            )
            train = X.iloc[split.train_indices]
            valid = X.iloc[split.valid_indices]
            test_indices = (
                split.test_set.access("end-to-end") if family == "linear" else None
            )
            if test_indices is None:
                # Use a separate split/lockbox for the second family in the test.
                split_for_gbdt = make_split(
                    y_values.to_numpy(), resolution.spec, run_id="end-to-end-gbdt"
                )
                test_indices = split_for_gbdt.test_set.access("end-to-end-gbdt")
                train = X.iloc[split_for_gbdt.train_indices]
                valid = X.iloc[split_for_gbdt.valid_indices]
            test = X.iloc[test_indices]
            transformer = build_preprocessor(preprocessing).fit(train)
            transformed_train = transformer.transform(train)
            transformed_valid = transformer.transform(valid)
            transformed_test = transformer.transform(test)
            assert transformed_train.shape[0] == len(train)
            assert transformed_valid.shape[0] == len(valid)
            assert transformed_test.shape[0] == len(test)
            assert len(y_values) == profile.rows - problem.n_target_rows_dropped
            assert not set(
                preprocessing.excluded_columns[i].name
                for i in range(len(preprocessing.excluded_columns))
            ) & set(X.columns)
            if family == "linear":
                assert not transformed_train.isna().any().any()
                assert not transformed_valid.isna().any().any()
                assert not transformed_test.isna().any().any()
            else:
                category_names = preprocessing.gbdt_categorical_columns
                assert all(
                    transformed_train[name].dtype.name == "category"
                    for name in category_names
                )
                assert transformed_train.isna().any().any()
            estimated = estimate_memory_bytes(preprocessing, len(X), profile)
            actual = int(
                transformed_train.memory_usage(deep=True).sum()
                + transformed_valid.memory_usage(deep=True).sum()
                + transformed_test.memory_usage(deep=True).sum()
                + y_values.memory_usage(deep=True)
            )
            assert actual <= estimated
            X_by_family[family] = X
        assert problem.task == "binary_classification"
        assert X_by_family["linear"].shape[1] == X_by_family["gbdt"].shape[1]


@pytest.mark.parametrize("family", ["linear", "gbdt"])
def test_built_pipeline_is_deterministic_and_respects_nan_policy(family: str) -> None:
    spec = _spec(family)
    train = pd.DataFrame(
        {
            'measure "🧪': [1.0, np.nan, 3.0, 4.0],
            "kind": ["a", "a", "b", None],
            "many": pd.Categorical(["x", "x", "y", "z"]),
            "when": pd.to_datetime(["2020-01-01", None, "2020-01-03", "2020-01-04"]),
            "flag": pd.Series([True, False, True, None], dtype="boolean"),
        }
    )
    validation = train.iloc[[0, 1]].copy()
    validation.loc[0, "kind"] = "unseen"
    validation["many"] = validation["many"].astype(object)
    validation.loc[0, "many"] = "unseen-level"
    fitted = build_preprocessor(spec).fit(train)
    first = fitted.transform(validation)
    second = fitted.transform(validation)
    assert_frame_equal(first, second)
    assert len(fitted.get_feature_names_out()) == first.shape[1]
    if family == "linear":
        assert not first.isna().any().any()
        assert any("kind_" in name for name in first.columns)
    else:
        assert first["kind"].dtype.name == "category"
        assert pd.isna(first.loc[0, "kind"])
        assert first.isna().any().any()


def test_5000_row_preprocessor_golden_outputs_remain_unchanged() -> None:
    fixture_path = (
        Path(__file__).parents[1] / "fixtures" / "preprocessing_golden_5k.json"
    )
    golden = json.loads(fixture_path.read_text(encoding="utf-8"))
    rows = int(golden["rows"])
    frame = pd.DataFrame(
        {
            'measure "🧪': np.arange(rows, dtype=np.float32) % 101,
            "kind": np.array(["a", "b", "c", "d", "e"] * 1000, dtype=object),
            "many": np.array([f"v{i % 127}" for i in range(rows)], dtype=object),
            "when": pd.date_range("2020-01-01", periods=rows),
            "flag": np.arange(rows) % 2 == 0,
        }
    )
    frame.loc[::13, 'measure "🧪'] = np.nan
    frame.loc[::17, "kind"] = None
    frame.loc[::19, "many"] = None
    frame.loc[::23, "when"] = pd.NaT
    for family in ("linear", "gbdt"):
        output = (
            build_preprocessor(_spec(family))
            .fit(frame.iloc[: int(golden["train_rows"])])
            .transform(frame)
        )
        actual = hashlib.sha256(
            pd.util.hash_pandas_object(output, index=True).to_numpy().tobytes()
        ).hexdigest()
        expected = golden[family]
        assert list(output.shape) == expected["shape"]
        assert actual == expected["hash"]


def test_groupwise_fit_matches_column_transformer_fit_without_full_fit_output() -> None:
    rows = 500
    frame = pd.DataFrame(
        {
            'measure "🧪': np.linspace(-5, 5, rows, dtype=np.float32),
            "kind": np.asarray(["a", "b", "c", "d", "e"] * 100),
            "many": np.asarray([f"level-{i % 80}" for i in range(rows)]),
            "when": pd.date_range("2020-01-01", periods=rows),
            "flag": np.arange(rows) % 2 == 0,
        }
    )
    frame.loc[::11, 'measure "🧪'] = np.nan
    frame.loc[::13, "kind"] = None
    target = pd.Series(np.arange(rows) % 2)
    expected = build_preprocessor(_spec("linear")).fit(frame, target).transform(frame)
    actual_transformer = fit_preprocessor_in_groups(
        build_preprocessor(_spec("linear")), frame, target
    )
    actual = actual_transformer.transform(frame)
    assert_frame_equal(actual, expected)


def test_wide_onehot_transform_stays_sparse_and_float32() -> None:
    rows = 400
    frame = pd.DataFrame(
        {
            'measure "🧪': np.linspace(-5, 5, rows, dtype=np.float32),
            "kind": np.asarray([f"category-{i}" for i in range(rows)]),
            "many": np.asarray([f"level-{i % 80}" for i in range(rows)]),
            "when": pd.date_range("2020-01-01", periods=rows),
            "flag": np.arange(rows) % 2 == 0,
        }
    )
    spec = _spec("linear").model_copy(update={"sparse_one_hot": True})
    transformer = fit_preprocessor_in_groups(
        build_preprocessor(spec), frame, pd.Series(np.arange(rows) % 2)
    )
    actual = transform_in_batches(transformer, frame, batch_size=73)
    expected = transformer.transform(frame)
    assert hasattr(actual, "tocsr")
    assert actual.dtype == np.float32
    assert actual.shape == expected.shape
    assert np.array_equal(actual.toarray(), expected.toarray())


def test_wide_onehot_plan_is_ledgered_as_sparse() -> None:
    specs = [("target", "INTEGER", ColumnRole.TARGET, 2, 0.0)] + [
        (f"category_{index}", "VARCHAR", ColumnRole.CATEGORICAL, 30, 0.0)
        for index in range(34)
    ]
    profile, classifications = _profile(specs)
    ledger = Ledger(InMemoryLedgerStore(), "sparse-one-hot")
    spec = plan_preprocessing(
        profile, classifications, _problem(), "linear", ledger=ledger
    )
    assert spec.sparse_one_hot
    decisions = [
        entry
        for entry in ledger.query(stage="preprocessing")
        if entry.decision == "one_hot_output=sparse"
    ]
    assert len(decisions) == 34
    assert decisions[0].evidence["planned_total_width"] == 1020


def test_quantile_fit_is_deterministic_and_bounded() -> None:
    values = pd.DataFrame({"tail": np.linspace(0, 1, 2_000, dtype=np.float32) ** 4})
    first = BoundedQuantileTransformer(
        n_quantiles=50, random_state=17, subsample=100
    ).fit(values)
    second = BoundedQuantileTransformer(
        n_quantiles=50, random_state=17, subsample=100
    ).fit(values)
    assert first.transformer_.quantiles_.shape == (50, 1)
    assert np.array_equal(first.transformer_.quantiles_, second.transformer_.quantiles_)
