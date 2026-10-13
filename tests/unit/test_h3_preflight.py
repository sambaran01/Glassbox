"""The H3 host gate reserves measured concurrent RSS once."""

from scripts.verify_lending_club_h3 import (
    MIB,
    required_available_bytes,
    training_tree_estimate_bytes,
)


def test_training_gate_adds_concurrent_parent_and_one_safety_margin() -> None:
    child_estimate = 1_503_235_415
    process_tree = training_tree_estimate_bytes(
        child_estimate, parent_mib=750, preparation_mib=1107
    )
    assert process_tree == child_estimate + 750 * MIB
    assert required_available_bytes(process_tree, 256) == (child_estimate + 1006 * MIB)


def test_preparation_peak_can_dominate_small_trainer() -> None:
    assert (
        training_tree_estimate_bytes(300 * MIB, parent_mib=750, preparation_mib=1107)
        == 1107 * MIB
    )
