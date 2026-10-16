# Testing Strategy

| Level | Location | What |
|---|---|---|
| Unit | `tests/unit` | classifier rules, analyzers on tiny fixtures, planner decisions, preprocessing profiles, metrics, code rendering |
| Property-based | `tests/unit` (hypothesis) | hash stability, classifier robustness on arbitrary schemas, SQL quoting |
| Integration | `tests/integration` | ingest -> profile -> EDA -> train -> package workflows; worker CLI and metadata paths |
| PostgreSQL integration | `tests/integration/test_postgres_jobs.py` | Real PostgreSQL migrations, claims, leases, idempotency and recovery; skipped without `GLASSBOX_TEST_POSTGRES_URL` |
| Round-trip | `tests/roundtrip` | rerun generated `training.py` and compare metrics within tier |
| Fault injection | `tests/fault_injection` | corrupt Parquet, malformed CSV, one-class target, forced OOM, timeout, missing dependency |
| Scale benchmarks | `benchmarks/` | 100K, 500K, 1M, 2M synthetic rows x ~50 columns |

## Rules

- Tests are fast by default; slow tests are marked `@pytest.mark.slow`.
- Fixtures stay tiny; large data comes from the synthetic generator.
- Every automatic decision has a test asserting the ledger entry.
- CI: lint -> type check -> unit -> integration; nightly: benchmarks and round-trip.
- A benchmark gate fails if peak RSS or runtime regresses by more than 20% against the stored baseline.

## Commands

```bash
pytest -q
pytest -m "not slow"
pytest --cov=glassbox --cov-report=term-missing
```
