"""Streaming CSV conversion through the configured DuckDB engine."""

from pathlib import Path

from glassbox.core.errors import DataError
from glassbox.engine.duckdb_engine import DuckDBEngine


def csv_to_parquet(
    src: Path, dst: Path, engine: DuckDBEngine, *, lenient: bool = False
) -> bool:
    """Convert CSV without materializing it; return whether VARCHAR fallback ran."""
    try:
        return engine.convert_csv_to_parquet(src, dst, lenient=lenient)
    except DataError:
        raise
    except Exception as exc:
        # DuckDB errors are normalized at the engine boundary; this also keeps
        # filesystem and conversion implementation failures inside the typed API.
        raise DataError(f"CSV conversion failed: {exc}") from exc
