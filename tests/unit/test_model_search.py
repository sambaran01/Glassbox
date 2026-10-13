from __future__ import annotations

from glassbox.modeling.search import (
    SearchSpec,
    nested_training_order,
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
