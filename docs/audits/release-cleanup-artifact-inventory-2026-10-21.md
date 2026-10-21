# Release cleanup artifact inventory (2026-10-21)

## Scope

This inventory covers the exact tracked files staged for removal from `release/glassbox-consolidation`, whose parent is `f483eed297b43cf21f1c253257fc0433895a0e1f`. The files were introduced by commit `72b079b9` and are run outputs rather than maintained source. The removal set is 27,496 files totaling 473,062,380 blob bytes (451.1 MiB). Purpose labels are inferred from directory names and the file inventory; opaque run IDs are grouped as generated test scratch.

The review found no overlap with `src/`, `tests/`, `tests/fixtures/`, `docs/`, `frontend/src/`, `frontend/e2e/`, or `.github/`. Genuine fixtures, maintained source, docs, and frontend assets outside these output roots were retained. The cleanup adds narrow ignore rules for root and frontend hidden output directories; it does not ignore maintained source trees.

## Per-directory inventory

| Directory | Files | Blob bytes | Purpose |
|---|---:|---:|---|
| `.a1` | 238 | 3,049,914 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.b1` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.b2` | 107 | 1,124,234 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.c1` | 117 | 1,118,984 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.c2` | 70 | 852,458 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.c3` | 3 | 1,614 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.c4` | 3 | 1,614 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.d1` | 311 | 3,271,045 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.d2` | 317 | 3,369,289 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.d3` | 318 | 3,374,243 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e1` | 117 | 1,118,984 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e10-selector` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e11-selector-stack` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e12-selector-permitted` | 104 | 1,078,359 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e4` | 3,062 | 69,925,429 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e5` | 104 | 1,079,209 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e6` | 103 | 1,096,498 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e7` | 104 | 1,101,470 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e8` | 106 | 1,134,234 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.e9` | 106 | 1,134,267 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1` | 70 | 852,210 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-classification-final-20261020` | 7 | 170,251 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-generated-current-0ef487535a3b484fb8acaeb9de6aa911` | 15 | 465,497 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-generated-format` | 36 | 376,375 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-pytest-temp-20261020` | 215 | 106,034 | Generated test-run data, temporary DBs, and test results |
| `.f1a-regression-final` | 287 | 2,439,850 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-template-check` | 36 | 376,523 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-template-final` | 36 | 376,518 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1a-unit-acceptance` | 284 | 141,617 | Browser acceptance/test outputs |
| `.f1a-unit-current-942c269967714baebba77f0210d0db1e` | 531 | 266,373 | Generated test-run data, temporary DBs, and test results |
| `.f1a-unit-final-20261020` | 227 | 109,863 | Generated test-run data, temporary DBs, and test results |
| `.f1a-unit-final2-20261020` | 246 | 120,730 | Generated test-run data, temporary DBs, and test results |
| `.f1a-unit-final3` | 246 | 122,295 | Generated test-run data, temporary DBs, and test results |
| `.f1a-unit-final4` | 284 | 141,617 | Generated test-run data, temporary DBs, and test results |
| `.f1a-unit-last` | 303 | 151,171 | Generated test-run data, temporary DBs, and test results |
| `.f1b` | 70 | 1,076,478 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1b-real-tasks` | 175 | 2,359,926 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1b-unit-current` | 20 | 10,065 | Generated test-run data, temporary DBs, and test results |
| `.f1b-unit-current2` | 36 | 19,415 | Generated test-run data, temporary DBs, and test results |
| `.f1b-unit-first` | 1 | 20 | Generated test-run data, temporary DBs, and test results |
| `.f1c` | 70 | 852,216 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-api-unit-recovery-20261020` | 8 | 1,060,962 | Generated test-run data, temporary DBs, and test results |
| `.f1c-api-workflow-live-20261020` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-browser-acceptance-20261020` | 1 | 14,411 | Browser acceptance/test outputs |
| `.f1c-live-browser-20261020` | 8 | 348,599 | Browser acceptance/test outputs |
| `.f1c-playwright-temp-20261020` | 408 | 1,151,809 | Browser acceptance/test outputs |
| `.f1c-pytest-20261020` | 108 | 57,133 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-20261020b` | 6 | 263,341 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-final-20261020` | 108 | 57,151 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-final2-20261020` | 108 | 57,194 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-final3-20261020` | 108 | 57,194 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-policy-final-20261020` | 108 | 57,574 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-policy-final2-20261020` | 108 | 57,577 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-policy-final3-20261020` | 109 | 58,115 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-route-debug-20261020` | 4 | 262,667 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-route-debug2-20261020` | 4 | 262,667 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-route-final-20261020` | 4 | 262,667 | Generated test-run data, temporary DBs, and test results |
| `.f1c-pytest-routes-20261020` | 6 | 263,341 | Generated test-run data, temporary DBs, and test results |
| `.f1c-real-replay-20261020` | 8 | 129,094 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-real-training-final-20261020` | 19 | 513,014 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-recovery-acceptance-20261020` | 25 | 4,863,075 | Browser acceptance/test outputs |
| `.f1c-sqlite-probe-20261020` | 99 | 1,057,007 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-sqlite-probe-20261020b` | 1 | 0 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-sqlite-probe-20261020c` | 104 | 1,072,208 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-sqlite-probe-20261020d` | 106 | 1,075,943 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-sqlite-probe-20261020e` | 19 | 677,879 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-sqlite-probe-20261020f` | 110 | 1,122,043 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-underperforming-regression-20261020` | 5 | 155,049 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1c-unit-recovery-20261020` | 109 | 58,094 | Generated test-run data, temporary DBs, and test results |
| `.f1d` | 70 | 848,265 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1d-validation-20261020` | 921 | 45,697,160 | Validation reports and generated artifacts |
| `.f1e` | 70 | 852,300 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1f` | 70 | 1,076,544 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1g` | 70 | 852,302 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1h` | 70 | 1,076,578 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1j` | 210 | 2,792,040 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1k` | 120 | 11,761,665 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1m` | 185 | 21,511,447 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1n` | 865 | 3,202,100 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1p` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1q` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1r` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1s` | 1 | 151,552 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1v` | 865 | 3,209,789 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1w` | 27 | 690,419 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f1x` | 38 | 917,198 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f2bench` | 120 | 11,762,867 | Benchmark outputs and measurements |
| `.f2i` | 70 | 859,601 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f2integration` | 267 | 13,869,341 | Generated test-run data, temporary DBs, and test results |
| `.f2unit` | 1,027 | 5,124,822 | Generated test-run data, temporary DBs, and test results |
| `.f3b` | 120 | 11,764,071 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f3i` | 330 | 14,561,965 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f3provenance-current` | 1,046 | 5,144,182 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f3report` | 33 | 22,000,469 | Validation reports and generated artifacts |
| `.f3unit` | 586 | 661,369 | Generated test-run data, temporary DBs, and test results |
| `.f4` | 70 | 860,366 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f5` | 120 | 11,764,079 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f6` | 70 | 852,475 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f7` | 70 | 852,454 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8h` | 238 | 3,049,871 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8j` | 238 | 3,045,832 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8m` | 70 | 852,471 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8u` | 586 | 310,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8v` | 586 | 310,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8y` | 586 | 310,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f8z` | 586 | 310,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9aa` | 655 | 346,384 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9bb` | 238 | 3,045,754 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9g` | 238 | 3,049,864 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9h` | 238 | 3,049,910 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9k` | 120 | 11,764,058 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9kk` | 120 | 11,764,033 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9m` | 70 | 852,473 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9mb` | 70 | 852,450 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9u` | 586 | 310,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9v` | 618 | 329,107 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9w` | 636 | 336,868 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.f9x` | 636 | 336,868 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-final-focused-20261020` | 70 | 290,985 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-final-focused-20261020b` | 70 | 290,990 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-final-focused-20261020c` | 70 | 290,990 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-final-focused-20261020d` | 70 | 290,986 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-full-python-results` | 1 | 1,158,456 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-golden-pytest-base` | 9 | 174,933 | Generated test-run data, temporary DBs, and test results |
| `.h3e10-golden-update-20261020-a` | 5 | 105,251 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-golden-verify-20261020-a` | 5 | 105,253 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-linux-results` | 1 | 9,150 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-m5-local` | 40 | 214,368 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-m5-run13-results` | 98 | 1,215,482 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-m5-v2-local-20261020` | 106 | 1,129,129 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-m6-failure-logs` | 6 | 12,576,956 | Failure reproduction logs, traces, and diagnostics |
| `.h3e10-m6-repro` | 98 | 1,091,795 | Failure reproduction logs, traces, and diagnostics |
| `.h3e10-m6-trace` | 344 | 16,040,767 | Failure reproduction logs, traces, and diagnostics |
| `.h3e10-profile-golden-20261020-a` | 4 | 69,386 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e10-profile-verify-20261020-a` | 4 | 69,374 | Generated test scratch (packages, DBs, logs, traces, results) |
| `.h3e9-m5-repro` | 34 | 409,139 | Failure reproduction logs, traces, and diagnostics |
| `.h3e9-pytest-api` | 1 | 151,552 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-pytest-api2` | 1 | 151,552 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-pytest-final` | 10 | 326,498 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-pytest-final2` | 9 | 174,950 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-pytest-tmp` | 9 | 174,932 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-unit-check` | 1,262 | 18,542,007 | Generated test-run data, temporary DBs, and test results |
| `.h3e9-unit-check-3` | 53 | 1,541,751 | Generated test-run data, temporary DBs, and test results |
| `.z1` | 70 | 852,489 | Generated test scratch (packages, DBs, logs, traces, results) |
| `[root files]` | 4 | 176,656 | Root-level scratch outputs and logs |
| `frontend` | 113 | 56,047,399 | Browser acceptance screenshots, traces, and logs |

## File classes

Removed content includes generated Python package copies, JSON/JSONL run reports, SQLite databases and WAL/SHM files, Parquet/binary outputs, logs, screenshots, Playwright traces/results, and temporary benchmark/test outputs. The staged diff is deletion-only for these 27,496 paths; no fixtures or implementation files were deleted.

## History note

This commit removes the artifacts from the release branch's current tree but does not remove their blobs from Git history. A future history rewrite may be warranted if repository clone/storage costs or hosting limits justify it. Any rewrite requires an explicit migration plan, backups, and coordination because the published feature branch is retained; no history was rewritten here.

