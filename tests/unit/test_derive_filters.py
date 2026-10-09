"""Tests for the restricted dataset-filter grammar."""

import pytest

from glassbox.core.errors import InvalidConfigError
from glassbox.orchestration.derive import compile_filters, parse_filter


@pytest.mark.parametrize(
    ("source", "op", "values"),
    [
        ("status = 'Fully Paid'", "=", ("Fully Paid",)),
        ('status != "Charged Off"', "!=", ("Charged Off",)),
        ("status in 'Paid','Off'", "in", ("Paid", "Off")),
        ("status not in 'Paid','Off'", "not in", ("Paid", "Off")),
        ("id < 10", "<", (10,)),
        ("id <= 10.5", "<=", (10.5,)),
        ("id > -2", ">", (-2,)),
        ("id >= +1", ">=", (1,)),
        ("name is null", "is null", ()),
        ("name is not null", "is not null", ()),
        ("label = '東京, 日本'", "=", ("東京, 日本",)),
    ],
)
def test_filter_parser(source: str, op: str, values: tuple[object, ...]) -> None:
    parsed = parse_filter(source)
    assert parsed.op == op
    assert parsed.values == values


def test_filter_compiler_quotes_identifier_and_binds_values() -> None:
    parsed = parse_filter("a\"; DROP TABLE x; -- in 'safe','hostile'")
    sql, params = compile_filters([parsed])
    assert '"a""; DROP TABLE x; --" IN (?, ?)' == sql
    assert params == ["safe", "hostile"]


@pytest.mark.parametrize(
    "source",
    [
        "status =",
        "status in",
        "status = unquoted",
        "status = 'unterminated",
        "'; DROP TABLE x; --",
    ],
)
def test_invalid_filter_syntax_is_typed(source: str) -> None:
    with pytest.raises(InvalidConfigError):
        parse_filter(source)
