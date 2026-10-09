"""Measured-operation cost coefficients used by the M2 planner.

Initial coefficients are conservative envelopes from local DuckDB scans; the
benchmark matrix in docs/benchmarks.md is the calibration authority and should
replace these defaults when the supported hardware profile changes.
"""

from pydantic import BaseModel, ConfigDict, Field


class CostModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    exact_seconds_per_million_cells: float = Field(default=0.30, gt=0)
    sampled_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    process_baseline_bytes: int = Field(default=300 * 1024**2, ge=1)
    exact_memory_per_batch_bytes: int = Field(default=96 * 1024**2, ge=1)
    sampled_memory_per_batch_bytes: int = Field(default=32 * 1024**2, ge=1)
    bytes_per_row_column: int = Field(default=4, ge=1)
    batch_columns: int = Field(default=20, ge=1)
