"""Safe terminal output for untrusted dataset-derived text."""

from __future__ import annotations

import re
import sys
import unicodedata

import typer

_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")


def configure_streams() -> None:
    """Prevent encoding failures when a Windows terminal is not UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def safe_text(value: object) -> str:
    """Escape ANSI and control characters while preserving printable Unicode."""
    text = _ANSI.sub(lambda match: "\\x1b" + match.group(0)[1:], str(value))
    escaped: list[str] = []
    for character in text:
        codepoint = ord(character)
        if character == "\n":
            escaped.append("\\n")
        elif character == "\r":
            escaped.append("\\r")
        elif character == "\t":
            escaped.append("\\t")
        elif unicodedata.category(character) in {"Cc", "Cf", "Zl", "Zp"}:
            escaped.append(f"\\u{codepoint:04x}")
        else:
            escaped.append(character)
    return "".join(escaped)


def safe_echo(
    value: object,
    *,
    nl: bool = True,
    err: bool = False,
    quiet: bool = False,
) -> None:
    """Write one safely escaped message through Typer's configured stream."""
    if not quiet:
        typer.echo(safe_text(value), nl=nl, err=err)
