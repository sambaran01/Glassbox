"""Measured-operation cost coefficients used by the M2 planner.

Coefficients were calibrated on the Glassbox synthetic 50-column datasets from
100K through 2M rows (DuckDB on the local benchmark host). Fixed overhead
captures per-analysis Python/engine setup; the row-column term captures scan
work. Recalibrate when hardware or query behavior changes.
"""

from pydantic import BaseModel, ConfigDict, Field


class CostModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    numerical_exact_seconds_per_million_cells: float = Field(default=0.137, gt=0)
    categorical_exact_seconds_per_million_cells: float = Field(default=0.045, gt=0)
    numerical_sampled_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    categorical_sampled_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    numerical_exact_fixed_seconds: float = Field(default=0.6, ge=0)
    categorical_exact_fixed_seconds: float = Field(default=0.11, ge=0)
    process_baseline_bytes: int = Field(default=300 * 1024**2, ge=1)
    exact_memory_per_batch_bytes: int = Field(default=96 * 1024**2, ge=1)
    sampled_memory_per_batch_bytes: int = Field(default=32 * 1024**2, ge=1)
    bytes_per_row_column: int = Field(default=4, ge=1)
    batch_columns: int = Field(default=20, ge=1)
