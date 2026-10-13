"""Problem detection and deterministic split policy tests."""

import numpy as np
import pandas as pd
import pytest

from glassbox.core.errors import DataError, InvalidConfigError
from glassbox.ledger.ledger import Ledger
from glassbox.ledger.store import InMemoryLedgerStore
from glassbox.modeling.problem import detect_problem
from glassbox.modeling.split import (
    SplitSpec,
    TestSetAlreadyAccessedError,
    make_split,
    resolve_split_strategy,
    split_indices,
)
from glassbox.modeling.split import (
    TestSet as OneTimeTestSet,
)
from glassbox.profiling.models import (
    AnalysisStatus,
    ColumnClassification,
    ColumnProfile,
    ColumnRole,
    DatasetProfile,
    DuplicateSummary,
    MissingnessSummary,
    ValueCount,
)


def _profile(
    dtype: str,
    values: dict[str, int],
    *,
    nulls: int = 0,
    rows: int | None = None,
) -> DatasetProfile:
    n = rows if rows is not None else sum(values.values()) + nulls
    distinct = len(values)
    column = ColumnProfile(
        name="target",
        dtype=dtype,
        null_count=nulls,
        null_pct=nulls / n if n else 0,
        distinct_count=distinct,
        distinct_is_exact=True,
        unique_ratio=distinct / max(1, n - nulls),
        top_values=[
            ValueCount(value=value, count=count) for value, count in values.items()
        ],
    )
    return DatasetProfile(
        profiler_version="test",
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        rows=n,
        columns=1,
        file_size_bytes=1,
        estimated_memory_bytes=n,
        missingness=MissingnessSummary(
            columns_with_nulls=int(nulls > 0), worst_columns=[], total_null_cells=nulls
        ),
        duplicates=DuplicateSummary(
            full_row_duplicates=0, full_row_duplicate_fraction=0
        ),
        column_profiles=[column],
        seconds=0,
        analysis_status={"profile": AnalysisStatus.SUCCESS},
    )


def _target_role(name: str = "target") -> list[ColumnClassification]:
    return [
        ColumnClassification(
            name=name,
            role=ColumnRole.TARGET,
            confidence=1,
            reasons=["test target"],
            evidence={},
        )
    ]


@pytest.mark.parametrize(
    ("dtype", "values", "expected"),
    [
        ("INTEGER", {"0": 50, "1": 50}, "binary_classification"),
        ("VARCHAR", {"a": 20, "b": 20, "c": 20}, "multiclass_classification"),
        ("INTEGER", {str(x): 10 for x in range(3)}, "multiclass_classification"),
        ("INTEGER", {str(x): 10 for x in range(20)}, "multiclass_classification"),
        ("INTEGER", {str(x): 10 for x in range(21)}, "regression"),
        ("DOUBLE", {"1.2": 10, "2.3": 10, "3.4": 10}, "regression"),
    ],
)
def test_problem_detection_task_rules(
    dtype: str, values: dict[str, int], expected: str
) -> None:
    spec = detect_problem(
        _profile(dtype, values), _target_role(), "target", target_counts=values
    )
    assert spec.task == expected


def test_problem_detection_null_thresholds_and_class_minimum() -> None:
    balanced = {"no": 70, "yes": 30}
    spec = detect_problem(
        _profile("VARCHAR", balanced, nulls=30, rows=130),
        _target_role(),
        "target",
        target_counts=balanced,
    )
    assert spec.n_target_rows_dropped == 30
    assert spec.primary_metric == "roc_auc"
    assert spec.positive_class == "yes"
    with pytest.raises(DataError, match="nulls"):
        detect_problem(
            _profile("VARCHAR", balanced, nulls=101, rows=201),
            _target_role(),
            "target",
            target_counts=balanced,
        )
    with pytest.raises(DataError, match="minimum count of 10"):
        detect_problem(
            _profile("INTEGER", {"0": 9, "1": 100}),
            _target_role(),
            "target",
            target_counts={"0": 9, "1": 100},
        )


def test_problem_detection_ignores_null_and_blank_target_buckets() -> None:
    counts = {"Fully Paid": 80, "Charged Off": 40, "": 33, "   ": 2, None: 33}
    ledger = Ledger(InMemoryLedgerStore(), "null-labels")
    profile = _profile(
        "VARCHAR", {"Fully Paid": 80, "Charged Off": 40}, nulls=68, rows=188
    )
    profile = profile.model_copy(
        update={
            "column_profiles": [
                profile.column_profiles[0].model_copy(update={"name": "loan_status"})
            ]
        }
    )
    spec = detect_problem(
        profile,
        _target_role("loan_status"),
        "loan_status",
        ledger=ledger,
        target_counts=counts,
    )
    assert spec.classes == ["Charged Off", "Fully Paid"]
    assert spec.n_target_rows_dropped == 68
    dropped = next(
        entry
        for entry in ledger.query(stage="problem_detection")
        if entry.subject == "dropped_target_rows"
    )
    assert dropped.evidence["rows"] == 68


def test_problem_detection_names_every_rare_non_null_class() -> None:
    with pytest.raises(
        DataError, match=r"'rare-a' \(4\).*'rare-b' \(8\).*glassbox derive"
    ):
        detect_problem(
            _profile("VARCHAR", {"common": 20, "rare-a": 4, "rare-b": 8}),
            _target_role(),
            "target",
            target_counts={"common": 20, "rare-a": 4, "rare-b": 8},
        )


def test_feature_loader_drops_whitespace_only_target_labels() -> None:
    import pyarrow as pa

    from glassbox.modeling.preprocessing.portable import frame_from_arrow

    table = pa.table({"feature": [1, 2, 3, 4], "target": ["yes", "  ", None, "no"]})
    spec = {
        "numeric_columns": [],
        "boolean_columns": [],
        "categorical_low_columns": [],
        "categorical_high_columns": [],
        "gbdt_categorical_columns": [],
        "datetime_columns": [],
    }
    _features, labels, rows = frame_from_arrow(table, spec, {"target": "target"})
    assert labels.tolist() == ["yes", "no"]
    assert rows.tolist() == [0, 3]


def test_problem_detection_imbalance_constant_null_and_many_string_classes() -> None:
    imbalanced = {"no": 90, "yes": 10}
    store = InMemoryLedgerStore()
    ledger = Ledger(store, "imbalance")
    spec = detect_problem(
        _profile("VARCHAR", imbalanced),
        _target_role(),
        "target",
        ledger=ledger,
        target_counts=imbalanced,
    )
    assert spec.primary_metric == "average_precision"
    assert any(item.subject == "class_imbalance" for item in ledger.query())
    assert any(item.evidence.get("minority_share") == 0.1 for item in ledger.query())
    with pytest.raises(DataError, match="one or fewer"):
        detect_problem(_profile("INTEGER", {"1": 10}), _target_role(), "target")
    with pytest.raises(DataError, match="maximum supported"):
        detect_problem(
            _profile("VARCHAR", {str(x): 10 for x in range(60)}),
            _target_role(),
            "target",
            target_counts={str(x): 10 for x in range(60)},
        )
    all_null = _profile("INTEGER", {}, nulls=100, rows=100)
    with pytest.raises(DataError):
        detect_problem(all_null, _target_role(), "target")


def test_problem_override_is_appended_to_ledger() -> None:
    counts = {"yes": 70, "no": 30}
    ledger = Ledger(InMemoryLedgerStore(), "override")
    spec = detect_problem(
        _profile("VARCHAR", counts),
        _target_role(),
        "target",
        overrides={"positive_class": "yes"},
        ledger=ledger,
        target_counts=counts,
    )
    assert spec.positive_class == "yes"
    overridden = [
        item for item in ledger.query(include_superseded=True) if item.actor == "user"
    ]
    assert len(overridden) == 1
    assert overridden[0].overrides is not None
    with pytest.raises(InvalidConfigError):
        detect_problem(
            _profile("VARCHAR", counts),
            _target_role(),
            "target",
            overrides={"task": "clustering"},
            target_counts=counts,
        )


def test_problem_detection_requires_target_role_and_name() -> None:
    with pytest.raises(DataError, match="not in the dataset"):
        detect_problem(_profile("INTEGER", {"0": 10, "1": 10}), [], "absent")
    not_target = [
        ColumnClassification(
            name="target",
            role=ColumnRole.NUMERICAL,
            confidence=0.9,
            reasons=["numeric"],
            evidence={},
        )
    ]
    with pytest.raises(DataError, match="TARGET role"):
        detect_problem(_profile("INTEGER", {"0": 10, "1": 10}), not_target, "target")


def test_splits_are_deterministic_disjoint_and_stratified() -> None:
    y = np.repeat(np.array(["a", "b"]), 100)
    spec = SplitSpec(seed=7)
    first = make_split(y, spec, run_id="first")
    second = make_split(y, spec, run_id="second")
    assert np.array_equal(first.train_indices, second.train_indices)
    assert np.array_equal(first.valid_indices, second.valid_indices)
    train, valid = first.train_indices, first.valid_indices
    test = first.test_set.access("first")
    assert set(train).isdisjoint(valid)
    assert set(train).isdisjoint(test)
    assert set(valid).isdisjoint(test)
    assert set(np.concatenate([train, valid, test])) == set(range(len(y)))
    for indices in (train, valid, test):
        values, counts = np.unique(y[indices], return_counts=True)
        assert dict(zip(values, counts, strict=True)) == {
            "a": len(indices) // 2,
            "b": len(indices) // 2,
        }
    other = make_split(y, spec.model_copy(update={"seed": 8}))
    assert not np.array_equal(train, other.train_indices)


def test_split_fallback_unsupported_and_resolution_ledger() -> None:
    y = np.array(["rare"] * 8 + ["common"] * 92)
    result = make_split(y, SplitSpec())
    assert result.fallback_reason is not None
    test = result.test_set.access("default")
    assert len(result.train_indices) + len(result.valid_indices) + len(test) == len(y)
    with pytest.raises(ValueError, match="timestamp_column"):
        SplitSpec(strategy="temporal")
    with pytest.raises(ValueError, match="combined temporal and group"):
        SplitSpec(strategy="temporal_group")
    ledger = Ledger(InMemoryLedgerStore(), "split")
    resolution = resolve_split_strategy(
        y, SplitSpec(), task="regression", ledger=ledger
    )
    assert resolution.spec.strategy == "random"
    assert "quantile stratification is deferred" in resolution.reasons[0]
    assert ledger.query(stage="split")


def test_temporal_split_is_chronological_stable_and_respects_gap() -> None:
    dates = np.array(["2022-01-04", "2022-01-01", "2022-01-02", "2022-01-03"] * 5)
    labels = np.tile(["a", "b"], 10)
    spec = SplitSpec(strategy="temporal", timestamp_column="issued", seed=9)
    first = split_indices(
        labels,
        len(labels),
        spec.seed,
        spec.strategy,
        (spec.train_fraction, spec.valid_fraction, spec.test_fraction),
        timestamps=dates,
    )
    second = split_indices(
        labels,
        len(labels),
        spec.seed,
        spec.strategy,
        (spec.train_fraction, spec.valid_fraction, spec.test_fraction),
        timestamps=dates,
    )
    assert all(
        np.array_equal(left, right)
        for left, right in zip(first[:3], second[:3], strict=True)
    )
    train_dates, valid_dates, test_dates = (dates[idx] for idx in first[:3])
    assert max(train_dates) < min(valid_dates)
    assert max(valid_dates) < min(test_dates)
    time_sets = [set(dates[partition]) for partition in first[:3]]
    assert time_sets[0].isdisjoint(time_sets[1])
    assert time_sets[0].isdisjoint(time_sets[2])
    assert time_sets[1].isdisjoint(time_sets[2])
    with pytest.raises(ValueError, match="invalid timestamp"):
        split_indices(
            labels,
            len(labels),
            1,
            "temporal",
            (0.6, 0.2, 0.2),
            timestamps=[*dates[:-1], "bad"],
        )
    aware = np.array(
        [
            "2022-01-01T00:00:00+02:00",
            "2022-01-02T00:00:00+02:00",
            "2022-01-03T00:00:00+02:00",
        ]
        * 4,
        dtype=object,
    )
    aware_labels = np.tile(["a", "b"], 6)
    aware_split = split_indices(
        aware_labels,
        len(aware_labels),
        1,
        "temporal",
        (0.6, 0.2, 0.2),
        timestamps=aware,
    )
    assert all(len(part) > 0 for part in aware_split[:3])
    with pytest.raises(ValueError, match="mixed timezone"):
        split_indices(
            np.arange(4),
            4,
            1,
            "temporal",
            (0.5, 0.25, 0.25),
            timestamps=[
                "2022-01-01T00:00:00+02:00",
                "2022-01-02T00:00:00",
                "2022-01-03T00:00:00+02:00",
                "2022-01-04T00:00:00+02:00",
            ],
        )
    dense_dates = np.datetime64("2022-01-01") + np.arange(100).astype("timedelta64[h]")
    dense_labels = np.tile(["a", "b"], 50)
    embargoed = split_indices(
        dense_labels,
        len(dense_labels),
        spec.seed,
        spec.strategy,
        (0.6, 0.2, 0.2),
        timestamps=dense_dates,
        temporal_gap_seconds=3_600,
    )
    assert "omitted" in str(embargoed[3])
    assert len(embargoed[0]) + len(embargoed[1]) + len(embargoed[2]) < len(dense_labels)


def test_group_split_is_deterministic_disjoint_and_rejects_missing_ids() -> None:
    groups = np.repeat(np.arange(12), np.arange(12) + 1)
    labels = np.arange(len(groups)) % 2
    args = (labels, len(labels), 42, "group", (0.6, 0.2, 0.2))
    first = split_indices(*args, groups=groups)
    second = split_indices(*args, groups=groups)
    assert all(
        np.array_equal(left, right)
        for left, right in zip(first[:3], second[:3], strict=True)
    )
    partitions = [set(groups[idx]) for idx in first[:3]]
    assert partitions[0].isdisjoint(partitions[1])
    assert partitions[0].isdisjoint(partitions[2])
    assert partitions[1].isdisjoint(partitions[2])
    with pytest.raises(ValueError, match="missing group"):
        split_indices(
            labels,
            len(labels),
            42,
            "group",
            (0.6, 0.2, 0.2),
            groups=[*groups[:-1], None],
        )


def test_generated_split_helper_matches_local_temporal_and_group_results() -> None:
    from sklearn.model_selection import train_test_split

    from glassbox.artifacts.generator import _split_source

    namespace = {
        "np": np,
        "pd": pd,
        "Any": object,
        "train_test_split": train_test_split,
    }
    exec(_split_source(), namespace)
    labels = np.tile([0, 1], 30)
    dates = np.datetime64("2022-01-01") + np.arange(60).astype("timedelta64[D]")
    groups = np.repeat(np.arange(10), 6)
    for strategy, extra in (
        ("temporal", {"timestamps": dates}),
        ("group", {"groups": groups}),
    ):
        local = split_indices(
            labels, len(labels), 42, strategy, (0.6, 0.2, 0.2), **extra
        )
        generated = namespace["split_indices"](
            labels, len(labels), 42, strategy, (0.6, 0.2, 0.2), **extra
        )
        assert all(
            np.array_equal(left, right)
            for left, right in zip(local[:3], generated[:3], strict=True)
        )


def test_test_set_lockbox_is_read_once_per_run() -> None:
    lockbox = OneTimeTestSet("run-1", np.array([2, 4], dtype=np.int64))
    assert lockbox.access("run-1").tolist() == [2, 4]
    with pytest.raises(TestSetAlreadyAccessedError):
        lockbox.access("run-1")
    with pytest.raises(PermissionError):
        OneTimeTestSet("run-2", np.array([1], dtype=np.int64)).access("run-1")
