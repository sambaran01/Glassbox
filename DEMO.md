# DEMO.md

A 5-minute demo script for Glassbox. **Status:** the commands below are the planned interface. Each step becomes runnable when its milestone lands; the table shows which.

## Demo goals

1. Show that a 2M-row dataset is processed with bounded memory.
2. Show that every automated decision is explained (Decision Ledger).
3. Show that the packaged `training.py` is the script that actually ran.
4. Show the benchmark table that backs the scale claim.

## Prerequisites

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
```

## Script

| Step | Command | What to say / show | Milestone |
|---|---|---|---|
| 1. Make data | `python -m benchmarks.generate --rows 2000000 --cols 50 --out data/synth_2m.parquet` | Mixed numeric, categorical, datetime, missing values, an ID column and a leaky column | M0 |
| 2. Profile | `glassbox profile data/synth_2m.parquet` | Rows, columns, memory, missingness, duplicates, roles; note runtime and peak RSS | M1 |
| 3. Plan | `glassbox plan data/synth_2m.parquet --target churn` | Open `plan.yaml`; show detected problem type and the leakage warning that needs acknowledgement | M2 |
| 4. Review | Edit `plan.yaml`: mark the leaky column `include: false` | Human-in-the-loop gate; override is recorded in the ledger | M2 |
| 5. Clean and engineer | `glassbox clean ...` then `glassbox features plan.yaml` | Cleaning log; engineered features listed in the ledger | M3 |
| 6. Train | `glassbox train plan.yaml --mode auto` | Planner picks training mode and explains why; successive halving progress | M2 / M4 |
| 7. Compare | `glassbox compare EXP-2026-00001 EXP-2026-00002 --metric f1` | Metrics with confidence intervals; training time and memory | M2 |
| 8. Inspect artifact | open `exp_.../source/training.py` | Show it is the executed script, not a template | M1 |
| 9. Verify | `glassbox verify exp_2026_00001/` | Reproducibility tier achieved and metric diff | M5 |
| 10. Benchmarks | open `docs/benchmarks.md` | 100K -> 2M rows: time, peak RSS, disk, rows/sec | M0+ |

## Talking points

- **Transparent, not black-box:** open the ledger and read three entries aloud.
- **Resource-aware:** show the planner choosing SAMPLED or OUT_OF_CORE under a small memory budget.
- **Honest reproducibility:** explain tiers T1/T2/T3 rather than promising bit-exactness.
- **Safety:** never loads whole files into pandas; HTML-escaped reports; quoted SQL identifiers.

## Fallback plan

If a live run is too slow, use the precomputed artifact in `examples/` and the recorded benchmark table.

## Demo checklist

- [ ] Synthetic dataset generated
- [ ] Benchmarks recorded in `docs/benchmarks.md`
- [ ] Example artifact stored in `examples/`
- [ ] Screenshots of the report and ledger saved
