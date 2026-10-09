"""Expand explicit names and glob exclusions against a known schema."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from glassbox.core.errors import DataError


def expand_exclusions(
    columns: list[str],
    *,
    explicit: list[str] | None = None,
    patterns: list[str] | None = None,
    exclude_file: Path | None = None,
    target: str | None = None,
) -> tuple[list[str], list[str]]:
    """Return matched names and warnings for patterns that matched nothing."""
    names = set(columns)
    exclusions = set(explicit or [])
    requested_patterns = list(patterns or [])
    if exclude_file is not None:
        try:
            lines = exclude_file.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise DataError(f"Could not read exclusion file: {exclude_file}") from exc
        requested_patterns.extend(
            line.strip()
            for line in lines
            if line.strip() and not line.lstrip().startswith("#")
        )
    warnings: list[str] = []
    for pattern in requested_patterns:
        matched = {column for column in columns if fnmatch.fnmatchcase(column, pattern)}
        if not matched:
            warnings.append(f"Exclusion pattern {pattern!r} matched no columns")
        exclusions.update(matched)
    unknown = exclusions - names
    if unknown:
        raise DataError(f"Unknown excluded column: {sorted(unknown)[0]}")
    if target is not None and target in exclusions:
        raise DataError(f"Target column {target!r} cannot be excluded")
    return sorted(exclusions), warnings
