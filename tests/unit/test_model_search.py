from __future__ import annotations

import pytest

from glassbox.experiments.search_runtime import SearchExecutionError, run_search_rounds
from glassbox.modeling.search import (
    SearchSpec,
    nested_training_order,
    out_of_core_parameter_candidates,
    promoted_candidates,
    training_fractions,
)


def test_search_fractions_are_monotone_and_reach_full_data() -> None:
    spec = SearchSpec(
        strategy="successive_halving",
        initial_fraction=0.125,
        reduction_factor=2,
        max_rounds=4,
    )
    assert training_fractions(spec) == [0.125, 0.25, 0.5, 1.0]


@pytest.mark.parametrize(
    ("model_name", "expected_keys"),
    [
        ("sgd_classifier", {"alpha", "penalty", "learning_rate", "eta0"}),
        ("sgd_regressor", {"alpha", "penalty", "learning_rate", "eta0"}),
        ("lightgbm", {"num_leaves", "learning_rate", "min_child_samples"}),
        ("xgboost", {"max_depth", "eta", "min_child_weight"}),
    ],
)
def test_out_of_core_parameter_grids_are_bounded_and_reproducible(
    model_name: str, expected_keys: set[str]
) -> None:
    first = out_of_core_parameter_candidates(model_name, maximum=3, seed=512)
    assert first == out_of_core_parameter_candidates(model_name, maximum=3, seed=512)
    assert len(first) == 3
    assert all(set(candidate) == expected_keys for candidate in first)
    assert first != out_of_core_parameter_candidates(model_name, maximum=3, seed=513)


def test_out_of_core_parameter_grids_reject_unbounded_or_unknown_requests() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        out_of_core_parameter_candidates("arbitrary", maximum=3, seed=1)
    with pytest.raises(ValueError, match="maximum candidates"):
        out_of_core_parameter_candidates("xgboost", maximum=33, seed=1)


def test_nested_training_order_is_reproducible_and_prefix_nested() -> None:
    first = nested_training_order(100, 7)
    assert first == nested_training_order(100, 7)
    assert set(first[:20]).issubset(first[:50])
    assert len(set(first)) == 100


def test_promotion_uses_metric_direction_and_marks_undefined_candidates() -> None:
    promoted, reasons = promoted_candidates(
        {"a": {"ap": 0.7}, "b": {"ap": 0.8}, "c": {"ap": None}},
        metric="ap",
        direction="maximize",
        reduction_factor=2,
    )
    assert promoted == ["b"]
    assert reasons == {
        "b": "promoted=validation_rank",
        "a": "eliminated=outside_top_1",
        "c": "eliminated=undefined_ap",
    }


def test_equal_metric_candidates_break_ties_by_name() -> None:
    promoted, _ = promoted_candidates(
        {"z": {"rmse": 1.0}, "a": {"rmse": 1.0}},
        metric="rmse",
        direction="minimize",
        reduction_factor=2,
    )
    assert promoted == ["a"]


def test_runtime_isolates_exception_and_nonzero_exit_candidate() -> None:
    seen: list[tuple[str, int]] = []

    def execute(name: str, rung: int, _fraction: float, _remaining: float | None):
        seen.append((name, rung))
        if name == "crash" and rung == 0:
            raise RuntimeError("injected exit status 17")
        return {"status": "succeeded", "validation_metrics": {"ap": 0.7}}

    result = run_search_rounds(
        ["crash", "stable"],
        [0.5, 1.0],
        reduction_factor=2,
        metric="ap",
        direction="maximize",
        execute=execute,
    )
    assert result["selected_candidate"] == "stable"
    assert result["rounds"][0]["candidates"]["crash"]["status"] == "FAILED"
    assert seen == [("crash", 0), ("stable", 0), ("stable", 1)]


def test_runtime_excludes_timeout_and_resource_rejection() -> None:
    def execute(name: str, _rung: int, _fraction: float, _remaining: float | None):
        if name == "slow":
            return {"status": "TIMED_OUT", "error": "deadline"}
        if name == "large":
            return {"status": "SKIPPED_RESOURCE", "error": "estimate"}
        return {"status": "succeeded", "validation_metrics": {"ap": 0.5}}

    result = run_search_rounds(
        ["slow", "large", "ok"],
        [1.0],
        reduction_factor=2,
        metric="ap",
        direction="maximize",
        execute=execute,
    )
    assert result["selected_candidate"] == "ok"
    assert result["rounds"][0]["candidates"]["slow"]["status"] == "TIMED_OUT"
    assert result["rounds"][0]["candidates"]["large"]["status"] == "SKIPPED_RESOURCE"


def test_runtime_cancellation_stops_scheduling_and_preserves_status() -> None:
    seen: list[str] = []

    def execute(name: str, _rung: int, _fraction: float, _remaining: float | None):
        seen.append(name)
        return {"status": "CANCELLED", "error": "keyboard interrupt"}

    result = run_search_rounds(
        ["cancelled", "not_started"],
        [0.5, 1.0],
        reduction_factor=2,
        metric="ap",
        direction="maximize",
        execute=execute,
    )
    assert result["status"] == "CANCELLED"
    assert result["selected_candidate"] is None
    assert seen == ["cancelled"]
    assert result["rounds"][0]["candidates"]["cancelled"]["status"] == "CANCELLED"
    assert result["rounds"][0]["candidates"]["not_started"]["status"] == "CANCELLED"


def test_runtime_marks_corrupt_and_nonfinite_candidate_results() -> None:
    def execute(name: str, _rung: int, _fraction: float, _remaining: float | None):
        if name == "missing":
            return {"status": "succeeded"}
        if name == "nan":
            return {"status": "succeeded", "validation_metrics": {"ap": float("nan")}}
        return {"status": "succeeded", "validation_metrics": {"ap": 0.4}}

    result = run_search_rounds(
        ["missing", "nan", "valid"],
        [1.0],
        reduction_factor=2,
        metric="ap",
        direction="maximize",
        execute=execute,
    )
    outcomes = result["rounds"][0]["candidates"]
    assert outcomes["missing"]["status"] == "FAILED"
    assert outcomes["nan"]["status"] == "FAILED"
    assert outcomes["missing"]["failure_category"] == "CORRUPT_OUTPUT"
    assert outcomes["nan"]["failure_category"] == "CORRUPT_OUTPUT"
    assert result["selected_candidate"] == "valid"


def test_runtime_fails_structurally_when_every_candidate_fails() -> None:
    def execute(name: str, _rung: int, _fraction: float, _remaining: float | None):
        raise ValueError(f"{name} invalid hyperparameters")

    with pytest.raises(SearchExecutionError, match="Every candidate failed") as error:
        run_search_rounds(
            ["bad_a", "bad_b"],
            [0.5, 1.0],
            reduction_factor=2,
            metric="ap",
            direction="maximize",
            execute=execute,
        )
    assert error.value.result["status"] == "FAILED"
    assert error.value.result["rounds"][0]["candidates"]["bad_a"]["status"] == "FAILED"


def test_runtime_stops_scheduling_after_overall_budget_expires() -> None:
    now = [0.0]
    seen: list[tuple[str, int]] = []

    def clock() -> float:
        return now[0]

    def execute(name: str, rung: int, _fraction: float, _remaining: float | None):
        seen.append((name, rung))
        now[0] += 2.0
        return {"status": "succeeded", "validation_metrics": {"ap": 0.9}}

    with pytest.raises(SearchExecutionError) as error:
        run_search_rounds(
            ["a", "b"],
            [0.5, 1.0],
            reduction_factor=2,
            metric="ap",
            direction="maximize",
            execute=execute,
            time_budget_seconds=1.0,
            clock=clock,
        )
    assert seen == [("a", 0)]
    assert error.value.result["rounds"][0]["candidates"]["b"]["status"] == "TIMED_OUT"
    assert error.value.result["rounds"][1]["candidates"]["a"]["status"] == "TIMED_OUT"


def test_runtime_rejects_nonfinite_metrics_without_promoting_candidate() -> None:
    def execute(name: str, _rung: int, _fraction: float, _remaining: float | None):
        value = float("inf") if name == "bad" else 0.8
        return {"status": "succeeded", "validation_metrics": {"ap": value}}

    result = run_search_rounds(
        ["bad", "good"],
        [0.5, 1.0],
        reduction_factor=2,
        metric="ap",
        direction="maximize",
        execute=execute,
    )
    assert result["selected_candidate"] == "good"
    assert result["rounds"][0]["candidates"]["bad"]["status"] == "FAILED"
    assert (
        result["rounds"][0]["candidates"]["bad"]["failure_category"] == "CORRUPT_OUTPUT"
    )


def test_runtime_records_promoted_candidate_failure_on_later_round() -> None:
    def execute(name: str, rung: int, _fraction: float, _remaining: float | None):
        if name == "promoted" and rung == 1:
            raise RuntimeError("injected child exit code 17")
        value = 0.9 if name == "promoted" else 0.1
        return {"status": "succeeded", "validation_metrics": {"ap": value}}

    with pytest.raises(SearchExecutionError) as error:
        run_search_rounds(
            ["promoted", "eliminated"],
            [0.5, 1.0],
            reduction_factor=2,
            metric="ap",
            direction="maximize",
            execute=execute,
        )
    rounds = error.value.result["rounds"]
    assert rounds[0]["promoted"] == ["promoted"]
    assert rounds[1]["candidates"]["promoted"]["status"] == "FAILED"
