"""Schema-aware plan exclusion expansion tests."""

from pathlib import Path

import pytest

from glassbox.core.errors import DataError
from glassbox.orchestration.columns import expand_exclusions


def test_patterns_file_expansion_precedence_inputs_and_warnings(tmp_path: Path) -> None:
    path = tmp_path / "columns.txt"
    path.write_text("# comment\nsettlement_*\n\nlast_pymnt_d\n", encoding="utf-8")
    expanded, warnings = expand_exclusions(
        ["settlement_date", "last_pymnt_d", "loan_status"],
        explicit=["last_pymnt_d"],
        patterns=["missing_*"],
        exclude_file=path,
        target="loan_status",
    )
    assert expanded == ["last_pymnt_d", "settlement_date"]
    assert len(warnings) == 1


def test_patterns_reject_target_and_unknown_explicit_columns() -> None:
    with pytest.raises(DataError, match="cannot be excluded"):
        expand_exclusions(["target", "x"], patterns=["target"], target="target")
    with pytest.raises(DataError, match="Unknown excluded"):
        expand_exclusions(["target", "x"], explicit=["missing"])
