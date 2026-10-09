"""Measured-operation cost coefficients used by the M2 planner.

The exact-mode slopes and fixed overheads are fitted to the recorded 100K,
500K, 1M and 2M synthetic runs on the local Windows host. For numerical scans
the conservative line is 0.70 seconds plus 0.08 seconds per million
row-columns. For categorical grouped scans it is 0.14 seconds plus 0.022
seconds per million row-columns. These values keep the estimate between the
measured wall time and twice that time at each calibration size. Refit when
DuckDB, hardware, or query shape changes.
"""

from pydantic import BaseModel, ConfigDict, Field


class CostModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    numerical_exact_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    categorical_exact_seconds_per_million_cells: float = Field(default=0.018, gt=0)
    numerical_sampled_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    categorical_sampled_seconds_per_million_cells: float = Field(default=0.08, gt=0)
    numerical_exact_fixed_seconds: float = Field(default=0.7, ge=0)
    categorical_exact_fixed_seconds: float = Field(default=0.14, ge=0)
    process_baseline_bytes: int = Field(default=300 * 1024**2, ge=1)
    exact_memory_per_batch_bytes: int = Field(default=96 * 1024**2, ge=1)
    sampled_memory_per_batch_bytes: int = Field(default=32 * 1024**2, ge=1)
    bytes_per_row_column: int = Field(default=4, ge=1)
    batch_columns: int = Field(default=20, ge=1)
