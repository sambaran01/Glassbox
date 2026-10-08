"""Safe human-readable ledger renderers."""

import html
import json
from collections.abc import Sequence

from glassbox.ledger.models import LedgerEntry


def render_markdown(entries: Sequence[LedgerEntry]) -> str:
    """Render ledger entries as a compact Markdown list."""
    lines = ["# Decision ledger", ""]
    for entry in entries:
        lines.extend(
            [
                f"## {entry.display_id}: {entry.stage} / {entry.subject}",
                "",
                f"- **Decision:** {entry.decision}",
                f"- **Reasons:** {'; '.join(entry.reasons)}",
                f"- **Confidence:** {entry.confidence:.2f}",
                f"- **Evidence:** `{json.dumps(entry.evidence, ensure_ascii=False)}`",
                "",
            ]
        )
    return "\n".join(lines)


def render_html_fragment(entries: Sequence[LedgerEntry]) -> str:
    """Render an HTML list with every data-derived value escaped."""
    items: list[str] = []
    for entry in entries:
        reasons = "; ".join(entry.reasons)
        evidence = json.dumps(entry.evidence, ensure_ascii=False)
        items.append(
            "<li><strong>"
            + html.escape(entry.display_id)
            + "</strong> <span>"
            + html.escape(entry.stage)
            + " / "
            + html.escape(entry.subject)
            + "</span><p>"
            + html.escape(entry.decision)
            + "</p><p>"
            + html.escape(reasons)
            + "</p><code>"
            + html.escape(evidence)
            + "</code></li>"
        )
    return "<ol>" + "".join(items) + "</ol>"
