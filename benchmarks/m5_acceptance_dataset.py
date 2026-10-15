"""Generate the frozen small M5 acceptance fixture without ML dependencies."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
from pathlib import Path

ROWS = 6000
SEED = 512
FIELDS = ("row_id", "signal_a", "signal_b", "signal_c", "member_flag", "target")


def generate(path: Path) -> dict[str, object]:
    """Write the deterministic fixture and return portable integrity evidence."""
    path = path.expanduser().resolve()
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing dataset: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for row_id in range(ROWS):
            signal_a = rng.normalvariate(0.0, 1.0)
            signal_b = rng.normalvariate(0.0, 1.0)
            signal_c = rng.normalvariate(0.0, 1.0)
            member_flag = rng.random() < 0.3
            missing_a = rng.random() < 0.08
            missing_b = rng.random() < 0.12
            adjusted_a = 0.0 if missing_a else signal_a
            adjusted_b = 0.0 if missing_b else signal_b
            logit = (
                0.9 * adjusted_a
                - 0.7 * adjusted_b
                + 0.45 * signal_c
                + 0.5 * member_flag
                + 0.65 * missing_a
                - 0.4 * missing_b
            )
            probability = 1.0 / (1.0 + math.exp(-logit))
            target = int(rng.random() < probability)
            writer.writerow(
                (
                    row_id,
                    "" if missing_a else format(signal_a, ".17g"),
                    "" if missing_b else format(signal_b, ".17g"),
                    format(signal_c, ".17g"),
                    str(member_flag).lower(),
                    target,
                )
            )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "schema_version": 1,
        "spec": "glassbox.m5_acceptance.v1",
        "rows": ROWS,
        "seed": SEED,
        "columns": list(FIELDS),
        "sha256": digest,
        "size_bytes": path.stat().st_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new CSV destination")
    parser.add_argument(
        "--evidence", type=Path, help="optional JSON dataset integrity evidence"
    )
    arguments = parser.parse_args()
    evidence = generate(arguments.output)
    encoded = json.dumps(evidence, sort_keys=True, indent=2) + "\n"
    if arguments.evidence:
        arguments.evidence.parent.mkdir(parents=True, exist_ok=True)
        arguments.evidence.write_text(encoded, encoding="utf-8", newline="\n")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
