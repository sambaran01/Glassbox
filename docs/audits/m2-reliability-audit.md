# M2 Part 7 reliability audit

## Coverage checklist

| Requirement | Implementation | Verification evidence | Classification / limitation |
|---|---|---|---|
| Reusable analysis presets | `src/glassbox/eda/presets.py`, `glassbox eda --preset` | `tests/unit/test_eda_presets.py`; 5K EDA lifecycle measurement below | Implemented and locally verified. Custom YAML is capped at 64 KiB, safe-loaded, strict, duplicate/alias/tag/non-finite/unknown-field rejecting. |
| Analyzer failure isolation | `src/glassbox/eda/scheduler.py` | `tests/unit/test_eda_framework.py`, `tests/unit/test_eda_advanced.py` | Exceptions become per-analyzer FAILED results. Deadlines are cooperative inside analyzers; the in-process scheduler cannot preempt arbitrary hung Python code. |
| Analyzer cache corruption | Scheduler validates cached JSON plus analyzer/version identity | `test_corrupt_analysis_cache_is_ledgered_and_recomputed` | Implemented and locally verified; corrupt cache is Ledgered and recomputed. Cache writes use a temp file and atomic replace in `LocalDatasetStorage`. |
| Ingestion faults and cleanup | `src/glassbox/ingest/registry.py`, `src/glassbox/storage/local.py` | `tests/unit/test_ingest.py`: malformed/missing inputs, disk preflight, storage failure cleanup, interrupted conversion cleanup; `test_forced_termination_leaves_recoverable_owned_staging` | Controlled and forced-termination cleanup verified on Windows. Startup recovery is conservative; ambiguous stages remain. Dataset publication precedes metadata registration. |
| Plan tamper / stale approval / resource recheck | `src/glassbox/plans/schema.py`, `src/glassbox/cli/main.py`, `src/glassbox/experiments/run_experiment.py` | `tests/unit/test_plan_schema.py`, `tests/unit/test_plan_cli.py` | Implemented and locally verified. Invalid pending/tampered plans are rejected before generated training starts. |
| Search and generated-script failures | `src/glassbox/experiments/search_runtime.py`, `src/glassbox/orchestration/runner.py`, generated `search.py` | `tests/unit/test_model_search.py`, `tests/unit/test_generator.py`, `tests/unit/test_artifacts_runner.py`, `tests/unit/test_generated_experiment_run.py` | Candidate errors, timeout, corrupt/non-finite output, all-failed state and child cleanup have focused tests. OS-level OOM pressure is simulated rather than induced. |
| Package publication | `src/glassbox/artifacts/package.py` | `test_interrupted_package_build_does_not_publish_partial_directory`; `test_package_manifest_is_verified_before_atomic_publication`; manifest tests | Package is assembled in owned sibling staging, manifest-verified before rename, and only then published. Startup recovery removes eligible orphan staging while preserving conflicts and ambiguity. |
| Artifact and report input validation | `src/glassbox/artifacts/package.py`, `src/glassbox/reporting/` | `tests/unit/test_experiment_core.py`, `tests/unit/test_reporting.py` | Missing/modified/extra package files are detected; hostile HTML evidence is escaped; oversized/malformed evidence is rejected; reports use recorded JSON only. Corrupt manifest JSON raises an explicit parse failure. |
| Resource limits | `ResourceBudget`, planner, `src/glassbox/orchestration/runner.py`, coordinator | Budget/planner/watchdog tests plus low-availability and simultaneous-process tests | Configured caps, planner estimates, host admission, 85% child watchdog and per-home exclusive coordination are locally verified. Non-Glassbox processes can still consume host resources after admission; no reservation is claimed. |
| End-to-end standard workflow | Existing plan lifecycle plus EDA additions in `tests/unit/test_plan_cli.py` | 5K deterministic dataset: ingest, preset EDA/leakage/quality/target, saved evidence/report, plan override, validate, approve, generated standard run, lockbox metrics, manifest, isolated replay, experiment report | Implemented and locally verified. Metrics, prediction sample, partition identity, plan identity and manifest are compared to recorded package evidence. |
| Successive-halving workflow | Generated experiment/search path | Search integration/replay in `tests/unit/test_generated_experiment_run.py`; measured in the reliability benchmark | Implemented and locally verified as a separate search test/scenario; deliberately not duplicated into the already broad standard lifecycle test. |
| Reproducibility | Dataset/config/plan hashes, deterministic analyzer sampling, split identity, generated scripts, report renderer | Preset tests, plan/search replay tests, reporting tests, benchmark below | Same-host replay comparisons passed for the recorded fixtures. See reproducibility classes below; no universal cross-machine bitwise guarantee. |
| Scale and Lending Club | Existing recorded benchmark suite and H3 audit | `docs/benchmarks.md`, `docs/audits/lending-club-model-runs.md` | Historical 100K–2M EDA/model benchmarks remain valid for their recorded commits. H3 Logistic/LightGBM real-data verification is still resource-blocked. No new 1M+ or Lending Club training was run here. |

## Measured local workflow

`benchmarks/plan_gate.py` was run from a clean tree at commit
`76e677f931dde3ed84a764ad8ca1fb447fd54271` (`dirty=false`) on Windows 11,
Python 3.12.10, 12 logical CPUs and 8,301,043,712 bytes physical RAM. The
deterministic 5,000-row, 3-column fixture with seed 407 used 2 GB configured memory, 1 thread,
and a 15-minute operation limit. It ran target/quality/leakage EDA using the
`thorough` preset, rendered the EDA report, generated/validated/approved a plan,
executed its standard training scripts, verified the package, replayed the
winner's generated `training.py` in isolation, and ran a separate two-candidate,
two-round successive-halving experiment sequentially. The ignored raw JSON is
`benchmarks/results/audit/m2-reliability.json`.

| Measurement | Recorded value |
|---|---:|
| Whole process-tree wall time | 33.8483411 s |
| Peak process-tree RSS | 445.21484375 MiB |
| Peak sampled Glassbox temp-directory disk use | 30,441 bytes |
| Ingest | 0.1714470 s |
| EDA (`target`, `quality`, `leakage`) | 0.4707769 s |
| EDA HTML report | 0.0531714 s; 39,145 bytes |
| Plan generation / validation / approval | 0.3438701 / 0.0920791 / 0.1207949 s |
| Canonicalization | 0.0002703 s |
| Approval-gated standard training | 8.9995086 s |
| Isolated generated `training.py` replay | 3.0640285 s; 173.109375 MiB peak RSS |
| Separate successive-halving run | 16.8135500 s; completed |
| Standard package size | 145,799 bytes |
| Manifest | Passed |
| Validation metrics / validation prediction sample / partition identity | Identical on replay |
| Approved and executed plan identity | Matched: `106239792bb54aa880422b69d8fdd55e192a0aba51b892f73e3a0d015d922071` |

Temporary directory size is sampled every 50 ms during the worker; shorter-lived
files between samples may not have been observed. This fixture is
functional evidence only, not a scale or resource-calibration claim.

## Determinism and recovery guarantees

- **Byte-identical where verified:** canonical plan identity for the same
  executable plan; report HTML for identical evidence/configuration. Preset
  identity is SHA-256 over canonical validated configuration and excludes
  timestamps and source paths.
- **Numerically/data identical where verified:** the local standard replay
  compared validation metric JSON, the saved validation prediction sample and
  partition identity; all matched. Search replay tests compare round/candidate
  decisions and generated outputs on their fixture.
- **Environment-dependent:** wall time, RSS, temp disk, platform/package
  metadata, and any floating-point/model behavior across different numerical
  libraries or CPU architectures.
- **Not guaranteed:** bit-identical model serialization or predictions across
  arbitrary machines/library versions; resource behavior under competing
  non-Glassbox processes; network-filesystem lock semantics; or POSIX lock
  behavior until exercised on Linux.

Filesystem writes stage data before publication, cache values are atomically
replaced, and package creation verifies its manifest before atomically
renaming a complete staged directory. Python exceptions and `KeyboardInterrupt`
clean their staging directories. Forced termination can leave an owned stage;
the next coordinated command recovers it only when ownership and path safety
are verifiable. Otherwise it stays in place and is reported for review.

## Deferred cloud verification checklist

Do not execute this checklist locally as part of M2 Part 7. Keep the exact
commit, dataset fingerprint, configuration, host, budgets, per-stage time, peak
process-tree RSS, peak temporary disk, exit reason, metrics and artifact
verification with each result.

| Workload | Deferred run | Acceptance evidence |
|---|---|---|
| Synthetic row scaling | 1M, 2M, 5M rows at 4/8/16 GB; optional 10M stress run | Successful/failed/skipped status, estimate vs measured RSS, watchdog margin, spill/temp disk, stage time and output identity for each budget. |
| Lending Club H3 | Logistic and LightGBM on the recorded binary subset with explicit leakage exclusions and comparable no-exclusion controls | Dataset lineage reconciled first; resource-safe preflight; validation-only selection; one-use test evaluation; generated package prediction, manifest and isolated replay. Do not substitute historical H2 metrics. |
| Temporal credit-risk evaluation | `issue_d` chronological split with prediction-time feature review | Partition chronology/identity, embargo, feature availability audit, class counts and validation/test results; a date column alone is not proof of leakage freedom. |
| Wide/high-cardinality tables | Synthetic wide and high-cardinality cases at 4/8/16 GB | Planner estimates, selected/skipped columns and pairs, time/RSS/temp disk, bounded report size and deterministic outputs. |
| Host-pressure fault matrix | Controlled process failures, watchdog timeout/memory termination, disk-full and concurrent-run contention | No published partial dataset/package; structured failure evidence; child cleanup; safe retry; measured overshoot and remaining host resources. Never kill unrelated processes. |
| Data lineage | Resolve the 33-row full Lending Club discrepancy | Reconcile source and derived fingerprints/counts without modifying the source; preserve prior lineage records and explain the difference. |
| M4 (only after that milestone exists) | Out-of-core training on 2M+ rows under bounded memory | Batch/source correctness, bounded RSS and temp disk, one-use lockbox, metric comparison to supported in-memory baseline, package replay. |

### Milestone decision

M2 remains **In progress** in `ROADMAP.md`; the local functional scope is now
verified, while cloud-scale and real-data verification remain pending. No
claim of production-scale reliability is made.

## M2 Part 7.1 cross-process coordination and crash recovery

The coordinator in `src/glassbox/orchestration/coordinator.py` uses a stable
OS-backed exclusive lock per resolved Glassbox home (Windows byte-range lock;
POSIX `flock`). Ownership metadata is atomically replaced and is diagnostic
only. It records PID, operation ID/type, acquisition time, budget, available
memory, thread count, admission decision and measured lock/admission durations.
The owner appends structured JSON events to `.coordination/events.jsonl`.
Contending CLI commands fail immediately with owner diagnostics. The lock
covers ingestion, profile, derive, planning/review mutations, EDA and complete
experiment/search execution. Generated training/search children run under the
parent's ownership and do not reacquire the lock. Standalone generated scripts
remain outside per-home serialization.

Admission rejects configured budgets above 70% physical RAM, thread limits
above logical CPU count, and host availability below a 512 MiB admission floor.
For EDA and training, the largest planner estimate is also compared with
available host memory plus a 256 MiB headroom. In-process EDA subtracts the
current process RSS baseline because that memory is already reflected in host
availability. These snapshots do not reserve memory. The existing planner
eligibility checks and 85% watchdog are unchanged.

Ingest conversion, dataset-store copies and model-package construction now use
`.glassbox-stage-<id>-<kind>-<random>` directories with atomically written
ownership sidecars. Recovery runs under the coordinator lock and scans only
the known `tmp`, `datasets`, and `experiments` locations. It removes an
abandoned stage only after validating its sidecar, operation identity,
destination boundary/absence, and the absence of symlinks or reparse points in
the path and stage tree. Missing/corrupt/active metadata, unknown destinations,
existing destinations, or reparse points are preserved and reported. A
post-rename owner sidecar is removed only after verifying the published
manifest or dataset files. Package manifests are checked before publication.

### Local fault and coordination matrix

| Scenario | Evidence | Outcome |
|---|---|---|
| Two processes contend; process terminated while owning lock | `tests/unit/test_coordinator.py::test_os_lock_serializes_processes_and_releases_on_termination` | Exactly one owner at a time; Windows kernel lock released after forced termination; subsequent process acquired. |
| Simultaneous starts | `test_simultaneous_process_starts_admit_exactly_one` | One `ACQUIRED`, one `BUSY`. |
| Corrupt owner JSON while lock is held; stale diagnostic PID; independent homes | Corresponding coordinator tests | Corrupt/stale metadata does not override kernel ownership; different homes acquire independently. |
| Normal and exception release; structured lifecycle events | `test_normal_and_exception_release_lock` | Subsequent acquisition succeeds; admitted, failed and completed events are persisted. |
| Low host-availability admission | `test_resource_admission_rejects_low_headroom_and_releases_lock` | Work body is not entered; lock releases and retry can acquire. |
| Forced termination during staging write | `test_forced_termination_leaves_recoverable_owned_staging` | Owned partial ingest stage is discovered and removed under a new lock owner. |
| Missing/corrupt/active owner data; destination conflict | `test_staging_recovery_preserves_missing_corrupt_active_and_published` | All ambiguous or active paths remain untouched. |
| Reparse-point stage; repeated recovery; completed package marker | `test_recovery_rejects_reparse_stage_without_following_it`, idempotence and published-package tests | Reparse simulated on Windows is preserved; repeated cleanup is harmless; a verified completed package is retained. |
| Package manifest generation/write failure | `tests/unit/test_experiment_core.py` package fault tests | No incomplete final package is published; manifest must verify before rename. |
| Nested generated training process | `tests/unit/test_cli.py::test_run_cli_executes_generated_dummy` | CLI training completes with the parent owning the lock; child does not reacquire it. |

The post-change clean-tree workflow was measured at commit
`8e35d02b3b150408412927ab57dd5b59adcd80d2` (`dirty=false`). It used the
deterministic 5K fixture at 2 GB / 1 thread on Windows 11 with 8,301,043,712
bytes physical RAM. Lock acquisition was recorded as 0.0 s, resource admission
as 0.014999999999417923 s, abandoned-stage recovery as 0.02430669999739621 s,
and the complete EDA/approved training/replay/search workflow as
37.7149666999976 s. Peak process-tree RSS was 445.0859375 MiB and sampled
temporary disk use was 30,722 bytes. Available RAM was 1,939,906,560 bytes
before and 1,877,725,184 bytes after; swap used was 735,862,784 / 730,357,760
bytes. The standard package was 145,798 bytes; manifest verification passed,
and replay validation metrics, predictions and partition identity matched.
Full stage detail is in [benchmarks](../benchmarks.md#m2-part-71-coordination-and-crash-recovery-workflow).

Windows 11 process locking and process termination were exercised locally.
The POSIX `flock` branch is implemented but was not executed on this Windows
host. The reparse-point test uses a controlled platform-flag simulation rather
than creating an actual junction. SQLite still provides its existing
transaction/isolation behavior; this coordinator does not claim distributed
locking across different homes or network filesystems.

### Final M2 requirement classification

| Requirement group | Implementation / evidence | Classification |
|---|---|---|
| Reusable EDA presets and analyzers | Preset/analyzer modules, small fixtures and prior recorded analyzer benchmarks | Implemented and locally verified |
| Leakage tiers, target-aware temporal/group splits | Leakage and split modules; deterministic small-data and replay tests | Implemented and locally verified; temporal credit-risk evaluation remains deferred |
| Successive halving, RF/HistGradientBoosting, bootstrap | Generated search path, trainer tests, small benchmarks and isolated replay | Implemented and locally verified; large-family memory calibration deferred |
| Generated training/search and lockbox | Existing workflow/replay tests plus coordinator-held CLI run | Implemented and locally verified |
| Offline report and Decision Ledger | Reporting fixtures, escaping/partial-evidence tests, real small package smoke test | Implemented and locally verified |
| Plan approval/overrides | Tamper, stale identity, resource recheck and end-to-end tests | Implemented and locally verified |
| Resource budgets/watchdog | Planner, 70% estimated cap, 85% watchdog, admission tests | Implemented and locally verified locally; host-pressure calibration deferred |
| Cross-process coordination | OS lock, simultaneous subprocess tests, exception and termination release | Implemented and locally verified on Windows; POSIX execution pending CI/cloud |
| Crash-safe staging recovery | Ingest/dataset/package markers, recovery and fault-injection tests | Implemented and locally verified on Windows; ambiguous staging intentionally retained |
| 1M+ scaling and Lending Club H3 | Existing H3 audit and deferred checklist below | Implemented features but cloud verification pending; H3 remains partially verified/resource-blocked |
| Dataset lineage | Existing full-data row-count discrepancy | Incomplete; reconcile the recorded 33-row discrepancy before H3 rerun |

The local M2 functional acceptance is **verified**, but `ROADMAP.md` remains
**In progress** because the status vocabulary has no local-only state and the
H3/scale evidence is unresolved. `STATE.md` records “M2 — Locally verified;
cloud-scale validation pending.”
