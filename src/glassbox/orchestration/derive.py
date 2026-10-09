"""Safe parsing and compilation for user supplied dataset filters."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from glassbox.core.errors import InvalidConfigError
from glassbox.engine.identifiers import quote_identifier

FilterOperator = Literal[
    "=", "!=", "in", "not in", "is null", "is not null", "<", "<=", ">", ">="
]


class FilterSpec(BaseModel):
    """A parsed, data-only filter expression."""

    model_config = ConfigDict(frozen=True)

    column: str
    op: FilterOperator
    values: tuple[str | int | float, ...] = ()


_OPERATOR = re.compile(
    r"\s+(not\s+in|is\s+not\s+null|is\s+null|in|!=|<=|>=|=|<|>)(?:\s+|$)",
    re.I,
)
_VALUE = re.compile(
    r"\s*(?:'((?:''|[^'])*)'|\"((?:\"\"|[^\"])*)\"|([-+]?(?:\d+\.\d*|\d*\.\d+|\d+)(?:[eE][-+]?\d+)?))\s*"
)


def parse_filter(expression: str) -> FilterSpec:
    """Parse a small comparison grammar without evaluating user text."""
    match = _OPERATOR.search(expression)
    if match is None:
        raise InvalidConfigError(
            "Invalid --where expression: expected a supported operator"
        )
    column = expression[: match.start()].strip()
    if not column or any(char in column for char in "\0\r\n'"):
        raise InvalidConfigError("Invalid column name in --where expression")
    raw_op = re.sub(r"\s+", " ", match.group(1).lower())
    op: FilterOperator = raw_op  # type: ignore[assignment]
    tail = expression[match.end() :].strip()
    if op in {"is null", "is not null"}:
        if tail:
            raise InvalidConfigError(f"{op} does not accept a value")
        return FilterSpec(column=column, op=op)
    parts = _split_values(tail) if op in {"in", "not in"} else [tail]
    parsed = tuple(_parse_value(part) for part in parts)
    if not parsed:
        raise InvalidConfigError("Filter comparison requires at least one value")
    if op not in {"in", "not in"} and len(parsed) != 1:
        raise InvalidConfigError("Filter comparison accepts exactly one value")
    return FilterSpec(column=column, op=op, values=parsed)


def compile_filters(filters: list[FilterSpec]) -> tuple[str, list[str | int | float]]:
    """Compile filters with quoted identifiers and bound values only."""
    clauses: list[str] = []
    params: list[str | int | float] = []
    for item in filters:
        col = quote_identifier(item.column)
        if item.op == "is null":
            clauses.append(f"{col} IS NULL")
        elif item.op == "is not null":
            clauses.append(f"{col} IS NOT NULL")
        elif item.op in {"in", "not in"}:
            if not item.values:
                raise InvalidConfigError("IN filter cannot be empty")
            marks = ", ".join("?" for _ in item.values)
            keyword = "NOT IN" if item.op == "not in" else "IN"
            clauses.append(f"{col} {keyword} ({marks})")
            params.extend(item.values)
        else:
            clauses.append(f"{col} {item.op} ?")
            params.extend(item.values)
    return " AND ".join(clauses) if clauses else "TRUE", params


def _split_values(text: str) -> list[str]:
    result: list[str] = []
    start = 0
    quote: str | None = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            if char == quote:
                if index + 1 < len(text) and text[index + 1] == quote:
                    index += 1
                else:
                    quote = None
        elif char in "'\"":
            quote = char
        elif char == ",":
            result.append(text[start:index].strip())
            start = index + 1
        index += 1
    if quote:
        raise InvalidConfigError("Unterminated quoted filter value")
    result.append(text[start:].strip())
    return result


def _parse_value(text: str) -> str | int | float:
    match = _VALUE.fullmatch(text)
    if match is None:
        raise InvalidConfigError("Filter values must be quoted strings or numbers")
    if match.group(1) is not None:
        return match.group(1).replace("''", "'")
    if match.group(2) is not None:
        return match.group(2).replace('""', '"')
    number = match.group(3)
    assert number is not None
    return float(number) if any(char in number for char in ".eE") else int(number)
