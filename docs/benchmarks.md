# Benchmarks

## F1-A bounded prediction export (2026-10-20)

The generated integration built a 1,200,000-row binary classification dataset
with 240,000 held-out rows and a 1,200,016-byte split-assignment artifact. The
export selected exactly 20,000 distinct validation positions and source rows;
the verifier confirmed each source row was assigned to validation. Three
enabled exports had identical SHA-256
`76cc54e6cdc7d1b64be8768491ad94226786e6d2ddcb104043624a88f8a238ba` and were
1,823,529 bytes. The deterministic positions and prediction values matched
the generated full validation output, and all six enabled/disabled model
artifacts had the same SHA-256
`987328a545b15bfd2d51acf47f26cc49e509f79b8aba8f5935f4c4daad859b6d`.

This paired run included the no-plan guard, stable-model serialization fix,
and estimator-class metadata. Current-source generated acceptance passed as
recorded in `docs/testing.md`.

The paired runs used the same dataset, approved plan, split, model parameters,
one training thread, and Windows environment (Python 3.12.10, Intel 12-logical-
CPU host, 8,301,043,712 bytes total memory). Available memory was
2,377,224,192 bytes before this run; the unchanged generated-test threshold is
1,342,177,280 bytes. Three repeats produced these medians:

| Measurement | Evidence enabled | Evidence disabled | Difference |
|---|---:|---:|---:|
| Process wall time | 7.468484 s | 7.776149 s | -0.307665 s; noisy paired observation |
| Generated training time | 3.887667 s | 3.869782 s | +0.017885 s |
| `write_outputs` stage | 0.565368 s | 0.462994 s | +0.102374 s |
| Training process peak RSS | 459,657,216 B maximum | — | Maximum across all six runs |
| Repeated evidence verification | 0.318580 s median | — | 210,202,624 B maximum verifier peak RSS |

The process-wall result does not resolve a measurable total-overhead change
at this scale; `write_outputs` includes more than the evidence write. The
three-run sample is a local Windows measurement and should not be generalized
to other systems. No resource admission setting was changed. A 96-row
generated fixture produced the complete validation partition; separate real
binary, multiclass, and regression generated-training cases are recorded in
[`docs/testing.md`](testing.md).

## F1-B 20,000-row failure analysis (2026-10-20)

The generated integration trained a binary LogisticRegression model on the
1,200,000-row synthetic dataset. Its validation partition contained 240,000
rows; F1-A exported 20,000 deterministic validation rows and the 1,200,016-byte
split-assignment artifact. The prediction export was 1,823,529 bytes with SHA-256
`76cc54e6cdc7d1b64be8768491ad94226786e6d2ddcb104043624a88f8a238ba`. Three
evidence-enabled exports and all six enabled/disabled model artifacts had
identical hashes.

F1-B analyzed the actual 20,000-row package twice. The canonical report hash
matched on both calls:
`1397d1db458e2032c6a880cdcf446073e9646b63d590e94cdba457d9c1ba4941`.
The report reconciled 18,091 correct predictions and 1,909 errors, with 1,104
false positives and 805 false negatives. It considered two eligible and
analyzed features, evaluated 55 single-feature/class/target cohorts and 25
pair intersections, and returned the configured maximum of 20 findings. The
canonical report was 40,114 bytes. A single analysis took 0.619146 seconds;
10 ms sampled process RSS peaked at 325,201,920 bytes. Seven separate package
verifications took a median 0.327808 seconds and peaked at 210,411,520 bytes.

The report bound package manifest `00477ccab889c1d02af5c75e39eef096892b22e2fdf6a9af41709c1820ab70f1`,
evaluation manifest `7f251659e220069b9b5d6053577d8b33afdcd6c53b150eb40cd4d73449c675b2`,
prediction artifact `76cc54e6cdc7d1b64be8768491ad94226786e6d2ddcb104043624a88f8a238ba`,
dataset `28caf23a0c4f2ec0f54770f0e733838a69b8914fe88b6e16cb72ec8185ac9073`,
schema `ee9dd156a4a5d777175a2ccf409883dd7f766c8f37de7b9954724ab529cce7b6`,
approved plan `30670fbbcbe2ce053c6724189cfd9858b9bdd6747b43d7de68c26d56de40877b`
and plan bytes `e57adbbff4bb759aa4a8e50a282cf1cbd96aaaa94c67381b591133a9d3ade836`,
model `987328a545b15bfd2d51acf47f26cc49e509f79b8aba8f5935f4c4daad859b6d`,
generated source `d13622bef631cc76872e5dacd9b69e2155e0608d0fa155ee5a9b979874176bcb`,
split `645dabc08b5f90ffbe200d2b975ceb43bfebc792ddb9371c0f3df473c20dc2f2` and
assignments `a222290183e1cf161a3ec84efc02ace1d2d2dd35f97bd79da5da57f8479a206f`.

The run used Python 3.12.10 on a Windows Intel host with 12 logical CPUs and
8,301,043,712 bytes total memory. Available memory before the run was
2,438,516,736 bytes, above the unchanged 1,342,177,280-byte generated-test
precondition. The memory guard and production resource admission were not
changed.

The paired three-repeat training comparison used the same source data, plan,
split, model parameters, and one-thread environment. All six model hashes
matched at
`987328a545b15bfd2d51acf47f26cc49e509f79b8aba8f5935f4c4daad859b6d`.

| Measurement | Evidence export enabled | Disabled | Enabled minus disabled |
|---|---:|---:|---:|
| Process wall median | 7.596876 s | 7.541284 s | +0.055593 s |
| Generated training median | 3.907808 s | 3.819632 s | +0.088176 s |
| `write_outputs` median | 0.571809 s | 0.455838 s | +0.115971 s |
| Training process peak RSS, maximum | 459,739,136 B | — | — |

The wall-time delta is small relative to run variance and is not a precise
total-overhead estimate. `write_outputs` includes other package work alongside
the evidence export. The 0.619146-second failure-analysis stage is measured
separately; the disabled path has no verified evidence to analyze. These local
measurements are not extrapolated beyond the 20,000-row export.

## F1-C presentation and worker overhead

No F1-C performance benchmark is claimed. The existing F1-B 20,000-row
analysis measurement above covers the analysis engine, not API admission,
queue latency, artifact retrieval, or browser rendering. F1-C uses the existing
durable worker and F1-B engine with fixed server admission bounds. Those
service and UI timings require a live API-linked training job and were not
measured in the local Windows acceptance attempt.

## H3 provenance capture primitives (2026-10-18)

`benchmarks/provenance_capture.py` measures deterministic assignment-code
construction, atomic split-artifact writing, bounded assignment verification,
SHA-256 checksumming, and three execution-event writes. The parent process
measures each child process tree. Dataset/model generation and fitting are not
included, so these results quantify provenance artifact primitives and must
not be interpreted as a total training-runtime overhead comparison.

Command:

```powershell
python -m benchmarks.provenance_capture --rows 100000 1000000 2000000
```

| Rows | Assignment artifact | Event artifact | Code mapping | Atomic write | Verify | Checksums | 3 event writes | Child wall / sampled peak RSS | Temp artifact bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 100,016 B | 2,236 B | 0.0009 s | 0.0094 s | 0.0373 s | 0.0210 s | 0.0035 s | 0.795 s / 46.50 MiB | 102,252 B |
| 1,000,000 | 1,000,016 B | 2,242 B | 0.0124 s | 0.0771 s | 0.0856 s | 0.0124 s | 0.0028 s | 0.920 s / 54.73 MiB | 1,002,258 B |
| 2,000,000 | 2,000,016 B | 2,244 B | 0.0249 s | 0.1409 s | 0.1537 s | 0.0189 s | 0.0019 s | 0.941 s / 63.28 MiB | 2,002,260 B |

Assignments and physical row ordinals are synthetic and generated outside
model training. This microbenchmark does not exercise dataset I/O, partition
generation, model fitting, leakage scanning, or admission; it does not
establish full 2M-row split-bound detector coverage. A paired
training-with/without-provenance comparison remains outstanding. These helper
measurements do not justify raising any production ResourceBudget.

## M2 Part 4 successive-halving search (2026-10-13)

Measured on clean commit `ef5c75f24325357177fd738c750884e51661c2ae`
(`working_tree_dirty=false`) with Python 3.12.10, Windows 11, 8,301,043,712
bytes total RAM, one thread, and the deterministic synthetic classification
dataset. Each size ran at both 2 GB and 3 GB configured budgets. Search used
five candidates (dummy, logistic, LightGBM, Random Forest, HistGradientBoosting),
10% initial fraction, reduction factor 2, 3 rounds, and 100 bootstrap draws.
All six subprocess operations succeeded, with no spill and no watchdog kill.
Available RAM and swap were sampled by the harness immediately before and
after each operation:

| Rows | Budget GB | Available RAM before → after MiB | Swap before → after MiB | Operation s | Harness wall s | Peak tree RSS MiB | RSS/budget | Train rows | Winner | Validation AP | Test AP | Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| 10,000 | 2 | 1,789.0 → 1,847.7 | 550.3 → 549.1 | 70.091 | 74.161 | 504.648 | 0.2464 | 6,000 | Random Forest | 0.295661 | 0.297080 | succeeded |
| 10,000 | 3 | 1,847.7 → 1,833.4 | 549.1 → 549.1 | 68.889 | 72.575 | 508.715 | 0.1656 | 6,000 | Random Forest | 0.295661 | 0.297080 | succeeded |
| 50,000 | 2 | 1,833.4 → 1,836.5 | 549.1 → 549.1 | 82.819 | 86.604 | 612.254 | 0.2990 | 30,000 | Logistic | 0.326378 | 0.303556 | succeeded |
| 50,000 | 3 | 1,836.5 → 1,857.0 | 549.1 → 549.6 | 83.956 | 87.552 | 612.402 | 0.1993 | 30,000 | Logistic | 0.326378 | 0.303556 | succeeded |
| 100,000 | 2 | 1,857.0 → 1,834.8 | 549.6 → 549.6 | 98.795 | 102.643 | 739.668 | 0.3612 | 60,000 | Logistic | 0.333407 | 0.337980 | succeeded |
| 100,000 | 3 | 1,834.8 → 1,872.0 | 549.6 → 549.6 | 99.832 | 103.593 | 739.422 | 0.2407 | 60,000 | Logistic | 0.333407 | 0.337980 | succeeded |

Rows used are 100% of the 60% train partition available to these generated
datasets. Search used nested train prefixes of 10%, 20% and 100% (600/1,200/
6,000; 3,000/6,000/30,000; 6,000/12,000/60,000 by dataset size). The validation
partition was held constant at each size; test metrics are from the selected
model's single final lockbox evaluation. Validation AP by round is the local
learning curve:

| Rows | Train rows | Dummy AP | Logistic AP | LightGBM AP | Random Forest AP | HistGradientBoosting AP |
|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 600 | 0.151500 | 0.211669 | 0.261861 | 0.258558 | 0.232340 |
| 10,000 | 1,200 | 0.151500 | eliminated | 0.260731 | 0.268369 | 0.245924 |
| 10,000 | 6,000 | 0.151500 | eliminated | 0.287863 | 0.295661 | eliminated |
| 50,000 | 3,000 | 0.148800 | 0.285815 | 0.293619 | 0.287842 | 0.280580 |
| 50,000 | 6,000 | 0.148800 | 0.309268 | 0.307670 | 0.295233 | eliminated |
| 50,000 | 30,000 | 0.148800 | 0.326378 | 0.322729 | eliminated | eliminated |
| 100,000 | 6,000 | 0.150500 | 0.308941 | 0.305675 | 0.298824 | 0.314919 |
| 100,000 | 12,000 | 0.150500 | 0.324591 | 0.314907 | eliminated | 0.314938 |
| 100,000 | 60,000 | 0.150500 | 0.333407 | eliminated | eliminated | 0.331575 |

Increasing the generated dataset from 10K to 50K to 100K increased terminal
training rows from 6K to 30K to 60K and selected-model validation AP from
0.295661 to 0.326378 to 0.333407. The 2 GB and 3 GB results were identical at
each size: these synthetic data sizes did not require additional sampling at
3 GB. The 100K selected model's validation AP rose from 0.308941 at 6K rows to
0.333407 at 60K rows; the corresponding 50K Logistic curve rose from 0.285815
at 3K to 0.326378 at 30K. The measurements do not establish behavior above
100K.

The search operation includes setup, repeated candidate/rung generated-script
execution, selection and final package work; overall operation time was
68.889–99.832 s and harness wall time 72.575–103.593 s. Within final candidate
training stages, measured Dummy/selected-model times were 3.6/6.85 s at 10K,
3.98/6.06 s at 50K, and 4.57/8.11 s at 100K; setup/profile plus repeated
search orchestration therefore dominate total operation time. Peak process
tree RSS was 504.648–739.668 MiB (0.1656–0.3612 of configured budget).

The original benchmark calibration did not pass: non-Dummy estimates were in
the 1.0–1.6x envelope, while six Dummy estimates (376,947,260–380,779,660
bytes) exceeded measured candidate-worker peaks (170.445–177.840 MiB). Those
workers recorded `hash_check=skipped_by_runner`, so the compared runs did not
execute the standalone hash phase. An early 3K replay compared two Dummy rungs
using different row counts (188.45 MiB at 900 rows and 171.98 MiB at 1,800
rows); that does not isolate hash-phase memory. The later same-rung comparison
below measured the hash difference with identical 900-row inputs. Even the
hash-verified child peaked far below the 359.16 MiB estimate. The 342 MiB
generic preprocessing baseline for a featureless Dummy candidate is therefore
the larger remaining overestimate; hash reuse is not the sole explanation.
The estimates remain conservative, not safety underestimates. Updated harness
reporting identifies shared-hash phase mismatches instead of treating them as
normal calibration observations; no limits were lowered. Results JSON is ignored at
`benchmarks/results/audit/m2p4_searchmatrix/latest.json`.
No Lending Club model training or 1M+ scale claim is included.

#### Complete generated-search replay and failure recovery (2026-10-13)

The focused 3,000-row replay fixture was measured from base commit
`658e190` with a dirty working tree (`working_tree_dirty=true`, because the
search-coordinator changes and tests were in progress). It used two candidates
(Dummy and Logistic), two nested rounds (900 and 1,800 train rows), fixed
validation/test partitions, and ten bootstrap repetitions. Original experiment
wall time was 19.024 s; standalone package replay took 16.084 s and peaked at
248.473 MiB for the replay process tree. The original generated coordinator's
own process-tree peak was 246.883 MiB. Candidate eligibility, decisions, subset
identities, validation/bootstrap and final test metrics, selected model
(`logistic`), and the 100-row held-out prediction sample were identical. The
original and replay test AP was 0.276030; it was evaluated once in each
independent experiment after candidate selection.

The generated candidate-level estimate was 359.16–363.54 MiB. For the same
900-row Dummy candidate and training subset, the standalone replay that verified
the dataset fingerprint peaked at 188.30 MiB; the original run, whose runner
had already verified the fingerprint and passed the skip flag, peaked at 172.25
MiB. This measures a 16.05 MiB hash-phase difference on equivalent candidate
inputs. The verified worker still peaked 1.91x below its 359.16 MiB estimate,
identifying a conservative featureless preprocessing baseline in addition to
the one-time hash phase. This does not calibrate the estimator for larger row
counts, so the 70% planner and 85% process-tree watchdog limits remain
unchanged.

The harness now records the measured candidate-process-tree boundary and the
generated worker's `hash_check` status separately from
`hash_verified_by_runner`. A Dummy estimate compared with a worker that reports
`skipped_by_runner` is labeled `phase_mismatch_shared_hash`; it does not count
as a normal calibration pass. Direct hash-verified replay measurements remain
subject to the existing 1.0–1.6x calibration envelope. The old 10K/50K/100K
benchmark JSON and table are preserved with their original provenance; this
focused fixture is not a replacement scale benchmark.

## H3 Lending Club model verification (2026-10-13)

The clean-tree H3 verifier measured 16 binary plans on commit `f97abf2`
with the existing 1,345,310-row binary dataset. All plans succeeded and chose
sampled training. At 2 GB, excluded linear and GBDT plans selected 120,486
and 193,506 of 807,186 train rows; at 5 GB they selected 410,998 and
598,748. The uncached plan after a classifier-cache fix peaked at 662.4 MiB;
subsequent isolated cached plans peaked at 448.1–458.5 MiB.

The eight original multi-model H3 runs were checked individually and all
returned `SKIPPED_RESOURCE`. The selected trainer estimate plus one concurrent
CLI allowance and a 256 MiB host margin required 2,439.6 MiB available for
the excluded 2 GB run, 3,156.4 MiB for 3 GB, 3,873.2 MiB for 4 GB, and
4,590.0 MiB for 5 GB. Actual available RAM across those preflights was
1,919.4–2,250.6 MiB. No Logistic or LightGBM model launched.

Two independently safe dummy-only runs did complete on clean commit `a413b43`:

| Configuration | Train rows | Validation AP | Test AP | Wall s | Whole-tree peak MiB | Generated trainer peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Excluded, 2 GB | 807,186 | 0.199626852 | 0.199626852 | 25.219 | 1,261.4 | 464.0 |
| No exclusions, 3 GB | 807,186 | 0.199626852 | 0.199626852 | 26.112 | 1,259.6 | 465.8 |

The frozen dummy trainer estimate was 677,045,835 bytes. Both packages passed
manifest checks, real test-row prediction, and generated-source replays with
exact validation metrics and 1,000-row validation prediction equality. The
full plan grid, preflight evidence, failures, and package checks are in
[the H3 audit](audits/lending-club-model-runs.md#h3-verification-follow-up--2026-10-13).

## Lending Club CSV ingest regression follow-up

Measured with the 1,675,133,810-byte Lending Club CSV. The pre-fix revision
comparison used fresh empty `GLASSBOX_HOME` directories and separate clean
worktrees, each with that worktree's `src` on `PYTHONPATH`. Details, stage
measurements and type-by-type oracle differences are in the
[audit follow-up](audits/lending-club-audit.md#round-3-ingest-regression-and-schema-follow-up).

| Revision | Dirty | Wall s | Peak process-tree RSS MiB | Rows | Exit |
|---|---:|---:|---:|---:|---:|
| `f3981b8` | false | 68.399 | 970.4 | 2,260,699 | 0 |
| `fc42773` | false | 891.068 | 1,920.6 | 2,260,679 | 0 |
| `acdb3ca` | false | 180.037 | 2,014.1 | 2,260,668 | 0 |
| `05f6e79` (pre-fix HEAD) | false | 185.934 | 2,060.0 | 2,260,668 | 0 |

The final code ingest was measured on clean commit `e511569` (dirty=false),
with `GLASSBOX_MEMORY_GB=2`, DuckDB memory fraction `0.6`, and 4 threads. It
completed in 79.073 s at 1,440.2 MiB RSS and emitted 2,260,668 rows. The
source-hash fast path measured on clean commit `f694d6d` in 6.632 s at
211.1 MiB. The direct fresh ingest met the 90 s / 1.5 GB targets. The
standalone harness real-file case on `f694d6d` measured 79.329 s / 1,420.5
MiB and reported 808.5 MiB peak temp storage from DuckDB spill.

The same clean commit measured a 2M-row synthetic CSV ingest at 18.996 s
end-to-end, 592.4 MiB RSS, no spill, and 2,000,000 rows; the worker's ingest
operation time was 14.503 s. The generated CSV was 820,100,680 bytes and
Parquet was 369,983,194 bytes. The harness `ingest_csv_real` case is skipped
with `skipped_missing_input` when the Lending Club source does not exist.

Measured on commit `012ef500dd64e789abcbf1153a41541a58cd089e` at 2026-10-09T12:48:07.715404+00:00.

## Method

Synthetic Parquet datasets are generated in chunks. Each engine scenario runs in its own subprocess; RSS and CPU are sampled across the process tree. The worker samples total bytes in DuckDB's temp directory at the same interval; a peak above 1 MiB marks a spill.

## Environment

| Item | Value |
|---|---|
| CPU / cores | Intel64 Family 6 Model 154 Stepping 4, GenuineIntel / 10 physical / 12 logical |
| RAM | 7.73 GiB |
| Disk total / free | 322.69 / 158.35 GiB |
| OS | Windows-11-10.0.26300-SP0 |
| Python | 3.12.10 |
| DuckDB / PyArrow / LightGBM | 1.5.6 / 25.0.1 / 4.7.0 |
| NumPy / scikit-learn / Glassbox | 2.5.3 / 1.9.1 / 0.0.1 |
| Memory budgets | 3.0, 2.0, 1.0, 0.25, 0.1 GB |
| Git commit | `012ef500dd64e789abcbf1153a41541a58cd089e` |
| Working tree at measurement | working tree: clean |

## Engine scan scenarios

Engine scan results carried forward from commit `828c33b4cc671285531c523e8736b4ea410adac0` measured at 2026-10-08T06:54:24.609685+00:00; hashing diagnostics and memory calibration below are from the current clean run.

### Memory budget: 3.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.128 | 155.3 | 185.7 | 0.00 | 0.051 | 1.34 | 470020.5 | False | succeeded |
| 1000000 | corr_matrix | 5.126 | 166.0 | 174.0 | 0.00 | 0.054 | 2.61 | 195086.8 | False | succeeded |
| 1000000 | exact_distinct_target | 1.689 | 153.5 | 164.3 | 0.00 | 0.050 | 0.87 | 592180.5 | False | succeeded |
| 1000000 | null_minmax_mean | 2.397 | 209.7 | 218.5 | 0.00 | 0.068 | 1.64 | 417236.0 | False | succeeded |
| 1000000 | projection_read | 1.845 | 161.1 | 173.8 | 0.00 | 0.052 | 0.80 | 541930.7 | False | succeeded |
| 1000000 | quantiles | 5.316 | 171.7 | 184.8 | 0.00 | 0.056 | 2.70 | 188127.9 | False | succeeded |
| 1000000 | row_count_schema | 1.670 | 108.4 | 113.9 | 0.00 | 0.035 | 0.75 | 598948.7 | False | succeeded |
| 1000000 | sample_5pct | 2.337 | 225.1 | 227.5 | 0.00 | 0.073 | 0.90 | 427978.1 | False | succeeded |
| 2000000 | approx_distinct | 3.058 | 165.3 | 178.4 | 0.00 | 0.054 | 1.56 | 653960.9 | False | succeeded |
| 2000000 | corr_matrix | 7.703 | 186.1 | 198.8 | 0.00 | 0.061 | 3.09 | 259646.2 | False | succeeded |
| 2000000 | exact_distinct_target | 1.847 | 173.5 | 188.5 | 0.00 | 0.056 | 0.93 | 1083126.5 | False | succeeded |
| 2000000 | null_minmax_mean | 3.041 | 215.1 | 227.5 | 0.00 | 0.070 | 2.03 | 657670.4 | False | succeeded |
| 2000000 | projection_read | 2.313 | 207.6 | 215.7 | 0.00 | 0.068 | 0.80 | 864682.7 | False | succeeded |
| 2000000 | quantiles | 8.120 | 178.1 | 192.1 | 0.00 | 0.058 | 3.22 | 246310.6 | False | succeeded |
| 2000000 | row_count_schema | 1.800 | 110.3 | 112.7 | 0.00 | 0.036 | 0.80 | 1111318.1 | False | succeeded |
| 2000000 | sample_5pct | 3.826 | 245.3 | 256.4 | 0.00 | 0.080 | 0.91 | 522749.4 | False | succeeded |

### Memory budget: 1.0 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1000000 | approx_distinct | 2.228 | 153.6 | 171.6 | 0.00 | 0.150 | 1.37 | 448910.1 | False | succeeded |
| 1000000 | corr_matrix | 5.197 | 173.5 | 187.2 | 0.00 | 0.169 | 2.53 | 192432.7 | False | succeeded |
| 1000000 | exact_distinct_target | 1.804 | 148.6 | 160.3 | 0.00 | 0.145 | 0.82 | 554211.3 | False | succeeded |
| 1000000 | null_minmax_mean | 2.600 | 200.1 | 210.3 | 0.00 | 0.195 | 1.55 | 384577.8 | False | succeeded |
| 1000000 | projection_read | 2.089 | 165.4 | 173.1 | 0.00 | 0.162 | 0.86 | 478648.1 | False | succeeded |
| 1000000 | quantiles | 5.316 | 167.9 | 184.7 | 0.00 | 0.164 | 2.59 | 188124.8 | False | succeeded |
| 1000000 | row_count_schema | 1.947 | 108.0 | 114.8 | 0.00 | 0.106 | 0.75 | 513496.1 | False | succeeded |
| 1000000 | sample_5pct | 2.629 | 217.8 | 226.8 | 0.00 | 0.213 | 0.86 | 380379.3 | False | succeeded |
| 2000000 | approx_distinct | 2.184 | 172.0 | 178.6 | 0.00 | 0.168 | 1.66 | 915853.0 | False | succeeded |
| 2000000 | corr_matrix | 7.701 | 183.9 | 189.7 | 0.00 | 0.180 | 3.09 | 259703.7 | False | succeeded |
| 2000000 | exact_distinct_target | 2.410 | 170.1 | 180.8 | 0.00 | 0.166 | 0.88 | 829761.7 | False | succeeded |
| 2000000 | null_minmax_mean | 3.598 | 216.3 | 219.1 | 0.00 | 0.211 | 2.05 | 555840.8 | False | succeeded |
| 2000000 | projection_read | 2.510 | 209.9 | 216.5 | 0.00 | 0.205 | 0.84 | 796788.9 | False | succeeded |
| 2000000 | quantiles | 7.610 | 175.4 | 183.5 | 0.00 | 0.171 | 3.30 | 262824.5 | False | succeeded |
| 2000000 | row_count_schema | 2.004 | 108.5 | 110.5 | 0.00 | 0.106 | 0.71 | 997915.7 | False | succeeded |
| 2000000 | sample_5pct | 3.468 | 246.3 | 257.4 | 0.00 | 0.241 | 0.94 | 576717.2 | False | succeeded |

### Memory budget: 0.25 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.795 | 189.6 | 194.0 | 0.00 | 0.741 | 3.05 | 256572.9 | False | succeeded |
| 2000000 | exact_distinct_target | 1.800 | 172.8 | 180.9 | 0.00 | 0.675 | 0.91 | 1111272.7 | False | succeeded |
| 2000000 | null_minmax_mean | 2.976 | 217.7 | 222.4 | 0.00 | 0.850 | 2.04 | 671988.8 | False | succeeded |
| 2000000 | projection_read | 2.169 | 209.7 | 219.0 | 0.00 | 0.819 | 0.84 | 921935.3 | False | succeeded |
| 2000000 | quantiles | 7.828 | 178.8 | 193.8 | 0.00 | 0.699 | 3.21 | 255485.9 | False | succeeded |
| 2000000 | sample_5pct | 3.308 | 248.7 | 260.0 | 0.00 | 0.971 | 0.90 | 604540.5 | False | succeeded |

### Memory budget: 0.1 GB

| Rows | Scenario | Wall s (median) | Peak RSS MB | OS peak working set MB | Peak temp dir MB | RSS / budget | CPU util | Rows/s | Spilled? | Status |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2000000 | corr_matrix | 7.797 | 182.2 | 190.9 | 0.00 | 1.779 | 3.07 | 256514.9 | False | succeeded |
| 2000000 | exact_distinct_target | 1.764 | 171.4 | 189.9 | 0.00 | 1.673 | 0.96 | 1133609.2 | False | succeeded |
| 2000000 | null_minmax_mean | 2.945 | 216.4 | 224.7 | 0.00 | 2.113 | 2.09 | 679068.5 | False | succeeded |
| 2000000 | projection_read | 2.087 | 211.8 | 217.9 | 0.00 | 2.069 | 0.90 | 958276.9 | False | succeeded |
| 2000000 | quantiles | 7.124 | 176.5 | 193.3 | 0.00 | 1.723 | 3.19 | 280736.5 | False | succeeded |
| 2000000 | sample_5pct | 3.051 | 253.8 | 260.9 | 0.00 | 2.478 | 0.89 | 655629.7 | False | succeeded |

## Profiling

Measured on commit `df11042c1697cf14e1ed865029d408e423db0fdf` with working tree `clean`.

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Queries | Rows/s | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| 100000 | 2 | 9.389 | 235.9 | 0.06 | 28 | 10650.9 | succeeded |
| 100000 | 3 | 9.496 | 239.6 | 0.06 | 28 | 10530.9 | succeeded |
| 500000 | 2 | 17.334 | 592.6 | 0.06 | 28 | 28845.5 | succeeded |
| 500000 | 3 | 17.694 | 590.1 | 0.06 | 28 | 28258.9 | succeeded |
| 1000000 | 2 | 23.234 | 648.0 | 0.06 | 28 | 43039.9 | succeeded |
| 1000000 | 3 | 23.925 | 664.3 | 0.06 | 28 | 41797.7 | succeeded |
| 2000000 | 2 | 31.872 | 1054.5 | 0.06 | 28 | 62750.2 | succeeded |
| 2000000 | 3 | 34.206 | 1057.1 | 0.06 | 28 | 58469.8 | succeeded |

2M cache-hit profile/classify median: 0.079 s.
2M ground-truth classification: 50 comparisons; 0 disagreements.
2M duplicate summary: 0 full-row duplicates; 9959 excluding identifiers (0.004980).
## Preprocessing

Historical preprocessing runs measured on commit `9e89002d71562cd59f014850269fb71cfd920226`; working tree dirty flag `False`. Training measurements below use the current benchmark commit.

| Rows | GB | Family | Scenario | Wall s | Peak RSS MB | RSS / budget | Estimate MB | Estimate / actual | Mode | Status |
|---:|---:|---|---|---:|---:|---:|---:|---:|---|---|
| 100000 | 2 | gbdt | fit_transform | 3.801 | 374.6 | 0.183 | 381.81 | 1.019 | IN_MEMORY | succeeded |
| 100000 | 3 | gbdt | fit_transform | 3.408 | 374.5 | 0.122 | 381.81 | 1.020 | IN_MEMORY | succeeded |
| 100000 | 2 | gbdt | load_features | 0.488 | 281.0 | 0.137 | 430.97 | 1.534 | n/a | succeeded |
| 100000 | 3 | gbdt | load_features | 0.475 | 281.2 | 0.092 | 430.97 | 1.533 | n/a | succeeded |
| 100000 | 2 | gbdt | plan | 0.002 | 187.9 | 0.092 | 430.97 | 2.294 | n/a | succeeded |
| 100000 | 3 | gbdt | plan | 0.002 | 188.3 | 0.061 | 430.97 | 2.288 | n/a | succeeded |
| 100000 | 2 | gbdt | plan_end_to_end | 0.024 | 190.8 | 0.093 | 430.97 | 2.259 | n/a | succeeded |
| 100000 | 3 | gbdt | plan_end_to_end | 0.058 | 187.7 | 0.061 | 430.97 | 2.295 | n/a | succeeded |
| 100000 | 2 | linear | fit_transform | 5.323 | 526.4 | 0.257 | 396.07 | 0.752 | IN_MEMORY | succeeded |
| 100000 | 3 | linear | fit_transform | 4.576 | 527.1 | 0.172 | 396.07 | 0.751 | IN_MEMORY | succeeded |
| 100000 | 2 | linear | load_features | 0.482 | 278.7 | 0.136 | 454.73 | 1.632 | n/a | succeeded |
| 100000 | 3 | linear | load_features | 0.553 | 278.0 | 0.091 | 454.73 | 1.636 | n/a | succeeded |
| 100000 | 2 | linear | plan | 0.003 | 189.3 | 0.092 | 454.73 | 2.402 | n/a | succeeded |
| 100000 | 3 | linear | plan | 0.002 | 187.6 | 0.061 | 454.73 | 2.424 | n/a | succeeded |
| 100000 | 2 | linear | plan_end_to_end | 0.028 | 186.7 | 0.091 | 454.73 | 2.435 | n/a | succeeded |
| 100000 | 3 | linear | plan_end_to_end | 0.060 | 187.6 | 0.061 | 454.73 | 2.424 | n/a | succeeded |
| 500000 | 2 | gbdt | fit_transform | 13.176 | 972.9 | 0.475 | 782.16 | 0.804 | IN_MEMORY | succeeded |
| 500000 | 3 | gbdt | fit_transform | 6.506 | 976.4 | 0.318 | 782.16 | 0.801 | IN_MEMORY | succeeded |
| 500000 | 2 | gbdt | load_features | 0.931 | 561.2 | 0.274 | 1027.64 | 1.831 | n/a | succeeded |
| 500000 | 3 | gbdt | load_features | 1.764 | 570.6 | 0.186 | 1027.64 | 1.801 | n/a | succeeded |
| 500000 | 2 | gbdt | plan | 0.001 | 187.6 | 0.092 | 1027.64 | 5.477 | n/a | succeeded |
| 500000 | 3 | gbdt | plan | 0.001 | 188.1 | 0.061 | 1027.64 | 5.465 | n/a | succeeded |
| 500000 | 2 | gbdt | plan_end_to_end | 0.077 | 187.5 | 0.092 | 1027.64 | 5.479 | n/a | succeeded |
| 500000 | 3 | gbdt | plan_end_to_end | 0.028 | 191.3 | 0.062 | 1027.64 | 5.372 | n/a | succeeded |
| 500000 | 2 | linear | fit_transform | 10.147 | 1737.0 | 0.848 | 852.97 | 0.491 | IN_MEMORY | succeeded |
| 500000 | 3 | linear | fit_transform | 20.715 | 1728.9 | 0.563 | 852.97 | 0.493 | IN_MEMORY | succeeded |
| 500000 | 2 | linear | load_features | 0.953 | 565.8 | 0.276 | 1145.66 | 2.025 | n/a | succeeded |
| 500000 | 3 | linear | load_features | 2.135 | 564.4 | 0.184 | 1145.66 | 2.030 | n/a | succeeded |
| 500000 | 2 | linear | plan | 0.001 | 188.0 | 0.092 | 1145.66 | 6.093 | n/a | succeeded |
| 500000 | 3 | linear | plan | 0.002 | 656.6 | 0.214 | 1145.66 | 1.745 | n/a | succeeded |
| 500000 | 2 | linear | plan_end_to_end | 0.067 | 187.8 | 0.092 | 1145.66 | 6.101 | n/a | succeeded |
| 500000 | 3 | linear | plan_end_to_end | 0.031 | 187.9 | 0.061 | 1145.66 | 6.096 | n/a | succeeded |
| 1000000 | 2 | gbdt | fit_transform | 20.960 | 1728.3 | 0.844 | 1282.73 | 0.742 | IN_MEMORY | succeeded |
| 1000000 | 3 | gbdt | fit_transform | 21.350 | 1729.3 | 0.563 | 1282.73 | 0.742 | IN_MEMORY | succeeded |
| 1000000 | 2 | gbdt | load_features | 0.078 | 188.0 | 0.092 | 1773.68 | 9.432 | n/a | refused_memory_estimate |
| 1000000 | 3 | gbdt | load_features | 2.838 | 911.4 | 0.297 | 1773.68 | 1.946 | n/a | succeeded |
| 1000000 | 2 | gbdt | plan | 0.002 | 188.8 | 0.092 | 1773.68 | 9.395 | n/a | succeeded |
| 1000000 | 3 | gbdt | plan | 0.003 | 188.3 | 0.061 | 1773.68 | 9.419 | n/a | succeeded |
| 1000000 | 2 | gbdt | plan_end_to_end | 0.066 | 188.1 | 0.092 | 1773.68 | 9.430 | n/a | succeeded |
| 1000000 | 3 | gbdt | plan_end_to_end | 0.066 | 190.3 | 0.062 | 1773.68 | 9.321 | n/a | succeeded |
| 1000000 | 2 | linear | fit_transform | 36.467 | 2686.1 | 1.312 | 1425.29 | 0.531 | IN_MEMORY | succeeded |
| 1000000 | 3 | linear | fit_transform | 36.286 | 3033.8 | 0.988 | 1425.29 | 0.470 | IN_MEMORY | succeeded |
| 1000000 | 2 | linear | load_features | 0.070 | 191.7 | 0.094 | 2011.29 | 10.493 | n/a | refused_memory_estimate |
| 1000000 | 3 | linear | load_features | 3.926 | 929.2 | 0.302 | 2011.29 | 2.164 | n/a | succeeded |
| 1000000 | 2 | linear | plan | 0.002 | 188.6 | 0.092 | 2011.29 | 10.663 | n/a | succeeded |
| 1000000 | 3 | linear | plan | 0.002 | 722.3 | 0.235 | 2011.29 | 2.784 | n/a | succeeded |
| 1000000 | 2 | linear | plan_end_to_end | 0.070 | 191.6 | 0.094 | 2011.29 | 10.495 | n/a | succeeded |
| 1000000 | 3 | linear | plan_end_to_end | 0.067 | 191.7 | 0.062 | 2011.29 | 10.491 | n/a | succeeded |
| 2000000 | 2 | gbdt | fit_transform | 26.881 | 1531.5 | 0.748 | 1433.60 | 0.936 | SAMPLED | succeeded |
| 2000000 | 3 | gbdt | fit_transform | 21.618 | 2942.8 | 0.958 | 2150.40 | 0.731 | SAMPLED | succeeded |
| 2000000 | 2 | gbdt | load_features | 0.037 | 192.7 | 0.094 | 3265.76 | 16.943 | n/a | refused_memory_estimate |
| 2000000 | 3 | gbdt | load_features | 0.083 | 192.0 | 0.063 | 3265.76 | 17.006 | n/a | refused_memory_estimate |
| 2000000 | 2 | gbdt | plan | 0.001 | 192.4 | 0.094 | 3265.76 | 16.970 | n/a | succeeded |
| 2000000 | 3 | gbdt | plan | 0.002 | 193.2 | 0.063 | 3265.76 | 16.899 | n/a | succeeded |
| 2000000 | 2 | gbdt | plan_end_to_end | 0.082 | 193.0 | 0.094 | 3265.76 | 16.917 | n/a | succeeded |
| 2000000 | 3 | gbdt | plan_end_to_end | 0.034 | 193.2 | 0.063 | 3265.76 | 16.906 | n/a | succeeded |
| 2000000 | 2 | linear | fit_transform | 38.264 | 2190.9 | 1.070 | 1433.60 | 0.654 | SAMPLED | succeeded |
| 2000000 | 3 | linear | fit_transform | 61.261 | 3182.7 | 1.036 | 2150.40 | 0.676 | SAMPLED | succeeded |
| 2000000 | 2 | linear | load_features | 0.037 | 189.2 | 0.092 | 3737.83 | 19.756 | n/a | refused_memory_estimate |
| 2000000 | 3 | linear | load_features | 0.086 | 192.0 | 0.062 | 3737.83 | 19.472 | n/a | refused_memory_estimate |
| 2000000 | 2 | linear | plan | 0.001 | 193.3 | 0.094 | 3737.83 | 19.335 | n/a | succeeded |
| 2000000 | 3 | linear | plan | 0.002 | 1125.0 | 0.366 | 3737.83 | 3.323 | n/a | succeeded |
| 2000000 | 2 | linear | plan_end_to_end | 0.080 | 192.0 | 0.094 | 3737.83 | 19.467 | n/a | succeeded |
| 2000000 | 3 | linear | plan_end_to_end | 0.036 | 188.8 | 0.061 | 3737.83 | 19.795 | n/a | succeeded |

Calibration and watchdog flags:

- 100000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.172; estimate calibration=underestimate.
- 100000 rows, 2.0 GB, linear fit_transform: RSS/budget=0.257; estimate calibration=underestimate.
- 500000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.563; estimate calibration=underestimate.
- 500000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.318; estimate calibration=underestimate.
- 500000 rows, 2.0 GB, linear fit_transform: RSS/budget=0.848; estimate calibration=underestimate.
- 500000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.475; estimate calibration=underestimate.
- 1000000 rows, 3.0 GB, linear fit_transform: RSS/budget=0.988; estimate calibration=underestimate.
- 1000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.563; estimate calibration=underestimate.
- 1000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.312; estimate calibration=underestimate.
- 1000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.844; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.036; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.025; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, linear fit_transform: RSS/budget=1.010; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.932; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.952; estimate calibration=underestimate.
- 2000000 rows, 3.0 GB, gbdt fit_transform: RSS/budget=0.958; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.035; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.040; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, linear fit_transform: RSS/budget=1.070; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.746; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.748; estimate calibration=underestimate.
- 2000000 rows, 2.0 GB, gbdt fit_transform: RSS/budget=0.748; estimate calibration=underestimate.

2M fit memory check (2 GB budget):
- gbdt: estimate 1433.60 MiB vs max sampled process RSS 1531.5 MiB; `check_fits` accepted the 1433.6 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.
- linear: estimate 1433.60 MiB vs max sampled process RSS 2190.9 MiB; `check_fits` accepted the 1433.6 MiB estimate threshold. 85% process watchdog threshold: 1740.8 MiB.

2M linear fit stage timeline (first recorded trial):

| Stage | Wall s | Peak RSS MB |
|---|---:|---:|
| profile | 0.022 | 183.1 |
| classification | 0.024 | 183.2 |
| classification_ledger | 0.021 | 183.4 |
| problem_detection | 0.037 | 188.6 |
| plan | 0.003 | 188.8 |
| split | 2.734 | 357.3 |
| engine_read_to_arrow | 5.494 | 854.5 |
| arrow_to_pandas | 0.203 | 757.0 |
| row_selection | 0.067 | 770.1 |
| dtype_casts | 2.467 | 937.7 |
| fit_transform_groups | 41.148 | 1283.8 |
| transform_train | 8.934 | 1171.2 |
| transform_valid | 5.910 | 315.8 |
| transform_test | 5.126 | 423.8 |

## Training

Measured on commit `386a97d801090ffbfbcec0a85852f66d0e4f9fe2`; working tree `clean`.

Preparation (ingest/profile/classify/plan/split) is outside the operation wall timer. Process-tree peak RSS covers the whole worker process, including setup.

| Rows | GB | Model | Wall s (median) | Peak RSS MB | RSS / budget | Mode / train rows | Validation primary metric | Estimate MB / actual MB (ratio) | Status |
|---:|---:|---|---:|---:|---:|---|---:|---:|---|
| 100000 | 2 | dummy | 3.611 | 294.3 | 0.144 | IN_MEMORY / 60000 | 0.15050 (average_precision) | 392.1 / 294.3 (1.332) | succeeded |
| 100000 | 2 | lightgbm | 4.102 | 319.3 | 0.156 | IN_MEMORY / 60000 | 0.32909 (average_precision) | 377.9 / 319.3 (1.184) | succeeded |
| 100000 | 2 | logistic | 5.185 | 317.8 | 0.155 | IN_MEMORY / 60000 | 0.15076 (average_precision) | 392.1 / 317.8 (1.234) | succeeded |
| 100000 | 3 | dummy | 3.754 | 294.8 | 0.096 | IN_MEMORY / 60000 | 0.15050 (average_precision) | 392.1 / 294.8 (1.330) | succeeded |
| 100000 | 3 | lightgbm | 3.791 | 320.5 | 0.104 | IN_MEMORY / 60000 | 0.32909 (average_precision) | 377.9 / 320.5 (1.179) | succeeded |
| 100000 | 3 | logistic | 4.591 | 311.2 | 0.101 | IN_MEMORY / 60000 | 0.15076 (average_precision) | 392.1 / 311.2 (1.260) | succeeded |
| 500000 | 2 | dummy | 8.067 | 557.0 | 0.272 | IN_MEMORY / 300000 | 0.15110 (average_precision) | 833.1 / 557.0 (1.496) | succeeded |
| 500000 | 2 | lightgbm | 10.354 | 631.0 | 0.308 | IN_MEMORY / 300000 | 0.33256 (average_precision) | 762.8 / 631.0 (1.209) | succeeded |
| 500000 | 2 | logistic | 12.751 | 748.8 | 0.366 | IN_MEMORY / 300000 | 0.33336 (average_precision) | 833.1 / 748.8 (1.113) | succeeded |
| 500000 | 3 | dummy | 16.021 | 554.7 | 0.181 | IN_MEMORY / 300000 | 0.15110 (average_precision) | 833.1 / 554.7 (1.502) | succeeded |
| 500000 | 3 | lightgbm | 10.704 | 638.2 | 0.208 | IN_MEMORY / 300000 | 0.33256 (average_precision) | 762.8 / 638.2 (1.195) | succeeded |
| 500000 | 3 | logistic | 20.859 | 710.4 | 0.231 | IN_MEMORY / 300000 | 0.33336 (average_precision) | 833.1 / 710.4 (1.173) | succeeded |
| 1000000 | 2 | dummy | 16.090 | 890.0 | 0.435 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 890.0 (1.557) | succeeded |
| 1000000 | 2 | lightgbm | 18.508 | 885.7 | 0.432 | IN_MEMORY / 600000 | 0.33273 (average_precision) | 1244.0 / 885.7 (1.405) | succeeded |
| 1000000 | 2 | logistic | 21.402 | 1240.3 | 0.606 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 1240.3 (1.117) | succeeded |
| 1000000 | 3 | dummy | 17.092 | 890.2 | 0.290 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 890.2 (1.557) | succeeded |
| 1000000 | 3 | lightgbm | 18.697 | 891.1 | 0.290 | IN_MEMORY / 600000 | 0.33273 (average_precision) | 1244.0 / 891.1 (1.396) | succeeded |
| 1000000 | 3 | logistic | 21.064 | 1221.4 | 0.398 | IN_MEMORY / 600000 | 0.15045 (average_precision) | 1385.6 / 1221.4 (1.134) | succeeded |
| 2000000 | 2 | dummy | 13.901 | 942.6 | 0.460 | SAMPLED / 445565 | 0.15024 (average_precision) | 1433.6 / 942.6 (1.521) | succeeded |
| 2000000 | 2 | lightgbm | 20.585 | 968.7 | 0.473 | SAMPLED / 535401 | 0.33233 (average_precision) | 1433.6 / 968.7 (1.480) | succeeded |
| 2000000 | 2 | logistic | 24.506 | 1122.6 | 0.548 | SAMPLED / 445565 | 0.33444 (average_precision) | 1433.6 / 1122.6 (1.277) | succeeded |
| 2000000 | 3 | dummy | 25.951 | 1312.7 | 0.427 | SAMPLED / 958545 | 0.15024 (average_precision) | 2150.4 / 1312.7 (1.638) | succeeded |
| 2000000 | 3 | lightgbm | 37.870 | 1519.7 | 0.495 | SAMPLED / 1151811 | 0.33301 (average_precision) | 2150.4 / 1519.7 (1.415) | succeeded |
| 2000000 | 3 | logistic | 34.685 | 1929.0 | 0.628 | SAMPLED / 958545 | 0.15023 (average_precision) | 2150.4 / 1929.0 (1.115) | succeeded |

2M training stage breakdown at 3 GB (median wall; maximum in-process stage RSS):

| Model | Stage | Wall s | Peak RSS MB |
|---|---|---:|---:|
| dummy | load_train | 2.226 | 935.9 |
| dummy | fit_preprocessor | 15.725 | 1308.1 |
| dummy | transform_train | 4.433 | 1197.2 |
| dummy | load_valid | 1.211 | 1006.6 |
| dummy | transform_valid | 1.957 | 1156.4 |
| dummy | fit_model | 0.033 | 923.2 |
| dummy | predict_valid | 0.231 | 949.1 |
| lightgbm | load_train | 2.552 | 1080.8 |
| lightgbm | fit_preprocessor | 7.431 | 1515.0 |
| lightgbm | transform_train | 3.357 | 851.4 |
| lightgbm | load_valid | 1.234 | 836.1 |
| lightgbm | transform_valid | 1.228 | 789.7 |
| lightgbm | fit_model | 19.004 | 1381.4 |
| lightgbm | predict_valid | 2.665 | 899.8 |
| logistic | load_train | 2.313 | 935.1 |
| logistic | fit_preprocessor | 15.344 | 1307.6 |
| logistic | transform_train | 4.497 | 1197.8 |
| logistic | load_valid | 1.215 | 1011.3 |
| logistic | transform_valid | 1.997 | 1156.6 |
| logistic | fit_model | 8.235 | 1945.6 |
| logistic | predict_valid | 0.935 | 1139.1 |

## M0 exit criterion

| Rows | Memory GB | Scenario | Wall s median | Peak RSS MB | Peak temp dir MB | Status |
|---:|---:|---|---:|---:|---:|---|
| 2,000,000 | 3 | row_count_schema | 1.800 | 110.3 | 0.00 | succeeded |

## Dataset result validation

| Check | Result | Observed |
|---|---|---|
| null_minmax_mean null fractions | PASS | max_abs_delta=0.000359; columns=50 |
| null_minmax_mean constant and customer_id bounds | PASS | constant_min=1.0; constant_max=1.0; customer_id_min=0; customer_id_max=1999999; rows=2000000 |
| approx_distinct customer_id within 5% | FAIL | observed=1866926; expected=2000000; relative_error=0.066537 |
| approx_distinct constant column | PASS | observed=1; expected=1 |
| approx_distinct high-cardinality columns | PASS | observed={'email_domain_id': 53424, 'merchant_id': 53424}; expected_ranges={'email_domain_id': (45000.0, 55000.00000000001), 'merchant_id': (44999.999999999985, 54999.999999999985)} |
| quantiles monotonic | PASS | columns_checked=34; violations={} |
| corr_matrix values within [-1, 1] | FAIL | pairs=465; undefined_or_out_of_range=37; examples=[('customer_id', 'customer_id'), ('customer_id', 'constant_value'), ('normal_01', 'constant_value')] |
| corr_matrix diagonal equals 1 | FAIL | diagonal_failures={'constant_value': nan} |
| corr_matrix symmetric | FAIL | symmetry_failures=30; examples=[('customer_id', 'constant_value', nan, nan), ('normal_01', 'constant_value', nan, nan), ('normal_02', 'constant_value', nan, nan)] |
| exact_distinct_target | PASS | target=churn; distinct=2 |
| sample_5pct size and determinism | PASS | sample_rows=100247; expected=100000; repeat_equal=True |
| projection_read | PASS | columns=10; rows=2000000; expected_rows=2000000 |

## Low-memory stress outcomes

| Scenario | Memory GB | Repeat | Status | Process killed | Error |
|---|---:|---:|---|---|---|
| null_minmax_mean | 0.25 | 0 | succeeded | False | — |
| null_minmax_mean | 0.25 | 1 | succeeded | False | — |
| null_minmax_mean | 0.25 | 2 | succeeded | False | — |
| quantiles | 0.25 | 0 | succeeded | False | — |
| quantiles | 0.25 | 1 | succeeded | False | — |
| quantiles | 0.25 | 2 | succeeded | False | — |
| corr_matrix | 0.25 | 0 | succeeded | False | — |
| corr_matrix | 0.25 | 1 | succeeded | False | — |
| corr_matrix | 0.25 | 2 | succeeded | False | — |
| exact_distinct_target | 0.25 | 0 | succeeded | False | — |
| exact_distinct_target | 0.25 | 1 | succeeded | False | — |
| exact_distinct_target | 0.25 | 2 | succeeded | False | — |
| projection_read | 0.25 | 0 | succeeded | False | — |
| projection_read | 0.25 | 1 | succeeded | False | — |
| projection_read | 0.25 | 2 | succeeded | False | — |
| sample_5pct | 0.25 | 0 | succeeded | False | — |
| sample_5pct | 0.25 | 1 | succeeded | False | — |
| sample_5pct | 0.25 | 2 | succeeded | False | — |
| null_minmax_mean | 0.1 | 0 | succeeded | False | — |
| null_minmax_mean | 0.1 | 1 | succeeded | False | — |
| null_minmax_mean | 0.1 | 2 | succeeded | False | — |
| quantiles | 0.1 | 0 | succeeded | False | — |
| quantiles | 0.1 | 1 | succeeded | False | — |
| quantiles | 0.1 | 2 | succeeded | False | — |
| corr_matrix | 0.1 | 0 | succeeded | False | — |
| corr_matrix | 0.1 | 1 | succeeded | False | — |
| corr_matrix | 0.1 | 2 | succeeded | False | — |
| exact_distinct_target | 0.1 | 0 | succeeded | False | — |
| exact_distinct_target | 0.1 | 1 | succeeded | False | — |
| exact_distinct_target | 0.1 | 2 | succeeded | False | — |
| projection_read | 0.1 | 0 | succeeded | False | — |
| projection_read | 0.1 | 1 | succeeded | False | — |
| projection_read | 0.1 | 2 | succeeded | False | — |
| sample_5pct | 0.1 | 0 | succeeded | False | — |
| sample_5pct | 0.1 | 1 | succeeded | False | — |
| sample_5pct | 0.1 | 2 | succeeded | False | — |

## Spill detector probe

| Probe | Rows | Memory GB | Result | Peak temp dir MB | Detail |
|---|---:|---:|---|---:|---|
| Unique-key group-by | 100000 | 0.01 | succeeded | 0.00 | returned 100000 rows |
| Unique-key group-by | 2000000 | 0.01 | failed_typed | n/a | DuckDB query failed; DuckDB cause: Out of Memory Error: failed to allocate data of size 4.0 MiB (6.6 MiB/9.5 MiB used) |

## Ingestion

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | CSV size MB | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| not measured | — | — | — | — | — | — | — | missing |

## Dataset hash step

| Rows | Memory GB | Wall s (median) | Peak RSS MB | Peak temp MB | Rows/s | Parquet size MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| not measured | — | — | — | — | — | — | missing |

### Content identity comparison

A 5,000-row generated Parquet dataset and its CSV export produced different schema and dataset hashes because CSV type inference widened generator float32 columns to float64. Re-ingesting the same CSV produced identical hashes. The source hashes differ because the Parquet and CSV input bytes differ.


## Out-of-core vs in-memory (M4)

Not measured yet (milestone M1+).

| Rows | Mode | Peak RSS MB | Train s | Metric | Delta vs in-memory |
|---:|---|---:|---:|---:|---:|
| 2M | | | | | |

## End-to-end

Measured on commit `012ef500dd64e789abcbf1153a41541a58cd089e`; working tree dirty flag `False`.

Each row is one subprocess trial; total wall time includes worker startup and orchestration. The 2M cases have three trials per budget.

| Rows | GB | Trial | Total wall s | Operation s | Whole-run peak MB | RSS / budget | >85%? | Logistic peak MB | Logistic RSS / budget | Watchdog overshoot MB | Mode / rows used | Winner | Validation primary | Test primary | Artifact MB | Status |
|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---|---|---:|---:|---:|---|
| 100000 | 2 | 1 | 29.614 | 25.257 | 684.3 | 0.334 | no | 387.0 | 0.189 | 0.0 | IN_MEMORY / 60000 | logistic | 0.3334072480613405 | 0.33797963655457264 | 2.48 | succeeded |
| 100000 | 3 | 1 | 29.461 | 25.046 | 686.8 | 0.224 | no | 386.3 | 0.126 | 0.0 | IN_MEMORY / 60000 | logistic | 0.3334072480613405 | 0.33797963655457264 | 2.48 | succeeded |
| 500000 | 2 | 1 | 54.095 | 49.658 | 1050.9 | 0.513 | no | 734.1 | 0.358 | 0.0 | IN_MEMORY / 300000 | logistic | 0.33377080511964063 | 0.33202592495527966 | 2.48 | succeeded |
| 500000 | 3 | 1 | 54.443 | 49.929 | 1044.3 | 0.340 | no | 732.3 | 0.238 | 0.0 | IN_MEMORY / 300000 | logistic | 0.33377080511964063 | 0.33202592495527966 | 2.48 | succeeded |
| 1000000 | 2 | 1 | 78.681 | 74.275 | 1374.2 | 0.671 | no | 1072.3 | 0.524 | 0.0 | SAMPLED / 560335 | logistic | 0.33386777053822353 | 0.3318843993170513 | 2.48 | succeeded |
| 1000000 | 3 | 1 | 81.279 | 76.844 | 1413.7 | 0.460 | no | 1111.1 | 0.362 | 0.0 | IN_MEMORY / 600000 | logistic | 0.333924292692501 | 0.33188325250221495 | 2.48 | succeeded |
| 2000000 | 2 | 1 | 109.703 | 105.208 | 1516.7 | 0.741 | no | 1237.4 | 0.604 | 0.0 | SAMPLED / 563508 | logistic | 0.3346773754546706 | 0.33536104861235194 | 2.48 | succeeded |
| 2000000 | 2 | 2 | 109.342 | 104.896 | 1520.5 | 0.742 | no | 1245.6 | 0.608 | 0.0 | SAMPLED / 563508 | logistic | 0.3346773754546706 | 0.33536104861235194 | 2.48 | succeeded |
| 2000000 | 2 | 3 | 109.173 | 104.817 | 1528.1 | 0.746 | no | 1248.3 | 0.610 | 0.0 | SAMPLED / 563508 | logistic | 0.3346773754546706 | 0.33536104861235194 | 2.48 | succeeded |
| 2000000 | 3 | 1 | 130.949 | 126.492 | 1899.7 | 0.618 | no | 1617.8 | 0.527 | 0.0 | SAMPLED / 956569 | logistic | 0.3347284018471916 | 0.3353972576685399 | 2.48 | succeeded |
| 2000000 | 3 | 2 | 129.235 | 124.861 | 1928.2 | 0.628 | no | 1647.3 | 0.536 | 0.0 | SAMPLED / 956569 | logistic | 0.3347284018471916 | 0.3353972576685399 | 2.48 | succeeded |
| 2000000 | 3 | 3 | 129.832 | 125.356 | 1923.0 | 0.626 | no | 1647.7 | 0.536 | 0.0 | SAMPLED / 956569 | logistic | 0.3347284018471916 | 0.3353972576685399 | 2.48 | succeeded |

Per-trainer peak-RSS estimate calibration (all values from generated subprocess runs):

| Rows | GB | Trainer | Estimated peak MB | Measured peak MB | Estimate / actual | Status |
|---:|---:|---|---:|---:|---:|---|
| 100000 | 2 | dummy | 362.9 | 279.0 | 1.301 | within 1.0-1.6x |
| 100000 | 2 | logistic | 497.5 | 387.0 | 1.285 | within 1.0-1.6x |
| 100000 | 2 | lightgbm | 476.4 | 406.9 | 1.171 | within 1.0-1.6x |
| 100000 | 3 | dummy | 362.9 | 278.2 | 1.305 | within 1.0-1.6x |
| 100000 | 3 | logistic | 497.5 | 386.3 | 1.288 | within 1.0-1.6x |
| 100000 | 3 | lightgbm | 476.4 | 408.5 | 1.166 | within 1.0-1.6x |
| 500000 | 2 | dummy | 377.5 | 361.4 | 1.045 | within 1.0-1.6x |
| 500000 | 2 | logistic | 953.1 | 734.1 | 1.298 | within 1.0-1.6x |
| 500000 | 2 | lightgbm | 901.9 | 754.4 | 1.195 | within 1.0-1.6x |
| 500000 | 3 | dummy | 377.5 | 356.0 | 1.061 | within 1.0-1.6x |
| 500000 | 3 | logistic | 953.1 | 732.3 | 1.301 | within 1.0-1.6x |
| 500000 | 3 | lightgbm | 901.9 | 745.4 | 1.210 | within 1.0-1.6x |
| 1000000 | 2 | dummy | 395.4 | 380.6 | 1.039 | within 1.0-1.6x |
| 1000000 | 2 | logistic | 1433.6 | 1072.3 | 1.337 | within 1.0-1.6x |
| 1000000 | 2 | lightgbm | 1354.1 | 1025.1 | 1.321 | within 1.0-1.6x |
| 1000000 | 3 | dummy | 395.6 | 389.5 | 1.016 | within 1.0-1.6x |
| 1000000 | 3 | logistic | 1506.3 | 1111.1 | 1.356 | within 1.0-1.6x |
| 1000000 | 3 | lightgbm | 1423.0 | 1080.5 | 1.317 | within 1.0-1.6x |
| 2000000 | 2 | dummy | 490.7 | 481.3 | 1.020 | within 1.0-1.6x |
| 2000000 | 2 | logistic | 1433.6 | 1237.4 | 1.159 | within 1.0-1.6x |
| 2000000 | 2 | lightgbm | 1359.6 | 1112.9 | 1.222 | within 1.0-1.6x |
| 2000000 | 2 | dummy | 490.7 | 480.2 | 1.022 | within 1.0-1.6x |
| 2000000 | 2 | logistic | 1433.6 | 1245.6 | 1.151 | within 1.0-1.6x |
| 2000000 | 2 | lightgbm | 1359.6 | 1100.6 | 1.235 | within 1.0-1.6x |
| 2000000 | 2 | dummy | 490.7 | 472.0 | 1.040 | within 1.0-1.6x |
| 2000000 | 2 | logistic | 1433.6 | 1248.3 | 1.148 | within 1.0-1.6x |
| 2000000 | 2 | lightgbm | 1359.6 | 1111.8 | 1.223 | within 1.0-1.6x |
| 2000000 | 3 | dummy | 490.7 | 481.2 | 1.020 | within 1.0-1.6x |
| 2000000 | 3 | logistic | 2150.4 | 1617.8 | 1.329 | within 1.0-1.6x |
| 2000000 | 3 | lightgbm | 2042.4 | 1456.8 | 1.402 | within 1.0-1.6x |
| 2000000 | 3 | dummy | 490.7 | 478.0 | 1.027 | within 1.0-1.6x |
| 2000000 | 3 | logistic | 2150.4 | 1647.3 | 1.305 | within 1.0-1.6x |
| 2000000 | 3 | lightgbm | 2042.4 | 1320.8 | 1.546 | within 1.0-1.6x |
| 2000000 | 3 | dummy | 490.7 | 473.2 | 1.037 | within 1.0-1.6x |
| 2000000 | 3 | logistic | 2150.4 | 1647.7 | 1.305 | within 1.0-1.6x |
| 2000000 | 3 | lightgbm | 2042.4 | 1317.1 | 1.551 | within 1.0-1.6x |

Memory estimate validation: PASS (0 estimate(s) outside the 1.0-1.6x measured peak range).

2M Logistic per-transformer wall time and process-tree RSS (rows are per successful trial):

| GB | Trial | Transformer group | Fit s | Transform s | Sampled peak RSS MB |
|---:|---:|---|---:|---:|---:|
| 2 | 1 | boolean | 0.024 | 0.027 | 0.0 |
| 2 | 1 | categorical_high | 0.468 | 0.632 | 721.2 |
| 2 | 1 | categorical_low | 3.732 | 1.518 | 745.6 |
| 2 | 1 | datetime | 0.854 | 0.509 | 724.4 |
| 2 | 1 | missing_indicator | 0.093 | 0.138 | 944.4 |
| 2 | 1 | numeric_quantile | 0.159 | 0.285 | 612.7 |
| 2 | 1 | numeric_standard | 1.726 | 0.209 | 906.8 |
| 2 | 2 | boolean | 0.022 | 0.028 | 771.8 |
| 2 | 2 | categorical_high | 0.471 | 0.646 | 737.4 |
| 2 | 2 | categorical_low | 3.782 | 1.549 | 757.4 |
| 2 | 2 | datetime | 0.861 | 0.505 | 743.0 |
| 2 | 2 | missing_indicator | 0.097 | 0.133 | 1000.1 |
| 2 | 2 | numeric_quantile | 0.161 | 0.282 | 788.6 |
| 2 | 2 | numeric_standard | 1.685 | 0.204 | 1085.5 |
| 2 | 3 | boolean | 0.023 | 0.028 | 0.0 |
| 2 | 3 | categorical_high | 0.461 | 0.640 | 732.7 |
| 2 | 3 | categorical_low | 3.770 | 1.531 | 750.4 |
| 2 | 3 | datetime | 0.897 | 0.508 | 727.8 |
| 2 | 3 | missing_indicator | 0.098 | 0.144 | 995.6 |
| 2 | 3 | numeric_quantile | 0.157 | 0.282 | 779.3 |
| 2 | 3 | numeric_standard | 1.616 | 0.202 | 1069.7 |
| 3 | 1 | boolean | 0.037 | 0.051 | 0.0 |
| 3 | 1 | categorical_high | 0.722 | 1.092 | 988.2 |
| 3 | 1 | categorical_low | 6.409 | 2.570 | 1016.3 |
| 3 | 1 | datetime | 1.525 | 0.850 | 988.0 |
| 3 | 1 | missing_indicator | 0.159 | 0.229 | 1444.8 |
| 3 | 1 | numeric_quantile | 0.275 | 0.500 | 961.5 |
| 3 | 1 | numeric_standard | 3.219 | 0.351 | 1250.8 |
| 3 | 2 | boolean | 0.035 | 0.047 | 0.0 |
| 3 | 2 | categorical_high | 0.721 | 1.067 | 1018.6 |
| 3 | 2 | categorical_low | 6.367 | 2.570 | 1038.1 |
| 3 | 2 | datetime | 1.498 | 0.853 | 1021.4 |
| 3 | 2 | missing_indicator | 0.166 | 0.245 | 1425.8 |
| 3 | 2 | numeric_quantile | 0.249 | 0.487 | 946.8 |
| 3 | 2 | numeric_standard | 2.974 | 0.352 | 1275.2 |
| 3 | 3 | boolean | 0.034 | 0.048 | 721.6 |
| 3 | 3 | categorical_high | 0.712 | 1.092 | 993.8 |
| 3 | 3 | categorical_low | 6.533 | 2.590 | 1036.2 |
| 3 | 3 | datetime | 1.529 | 0.844 | 966.8 |
| 3 | 3 | missing_indicator | 0.167 | 0.236 | 1416.7 |
| 3 | 3 | numeric_quantile | 0.241 | 0.501 | 781.8 |
| 3 | 3 | numeric_standard | 3.094 | 0.358 | 1261.4 |

Per-run stage wall times:

| Rows | GB | Trial | Register | Profile + problem | Plan | Dummy | Logistic | LightGBM | Final test | Package |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100000 | 2 | 1 | 0.278 | 4.112 | 0.017 | 3.599 | 6.265 | 6.176 | 3.907 | 0.549 |
| 100000 | 3 | 1 | 0.260 | 4.141 | 0.016 | 3.492 | 6.060 | 6.063 | 4.008 | 0.575 |
| 500000 | 2 | 1 | 0.992 | 9.138 | 0.016 | 4.318 | 14.564 | 14.052 | 5.649 | 0.554 |
| 500000 | 3 | 1 | 0.969 | 9.126 | 0.019 | 4.523 | 14.470 | 14.164 | 5.656 | 0.583 |
| 1000000 | 2 | 1 | 1.859 | 13.799 | 0.019 | 5.239 | 23.271 | 21.429 | 7.688 | 0.573 |
| 1000000 | 3 | 1 | 1.848 | 13.267 | 0.018 | 5.237 | 24.704 | 23.081 | 7.694 | 0.597 |
| 2000000 | 2 | 1 | 3.563 | 22.721 | 0.019 | 7.172 | 29.126 | 29.493 | 12.194 | 0.560 |
| 2000000 | 2 | 2 | 3.749 | 22.718 | 0.018 | 7.282 | 28.879 | 29.309 | 11.986 | 0.585 |
| 2000000 | 2 | 3 | 3.591 | 22.632 | 0.018 | 7.282 | 28.892 | 29.418 | 11.988 | 0.613 |
| 2000000 | 3 | 1 | 3.605 | 22.907 | 0.017 | 7.283 | 39.290 | 40.316 | 12.101 | 0.585 |
| 2000000 | 3 | 2 | 3.603 | 23.244 | 0.019 | 7.275 | 38.653 | 38.945 | 12.192 | 0.552 |
| 2000000 | 3 | 3 | 3.646 | 22.725 | 0.033 | 7.183 | 39.479 | 39.301 | 12.089 | 0.546 |

Per-model validation results and generated training stage times:

| Rows | GB | Trial | Dummy AP | Logistic AP | Logistic n_iter | Logistic converged | LightGBM AP | Dummy train s | Logistic train s | LightGBM train s | Winner | Test AP |
|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---:|
| 100000 | 2 | 1 | 0.150500 | 0.333407 | 29 | true | 0.329196 | 3.599 | 6.265 | 6.176 | logistic | 0.337980 |
| 100000 | 3 | 1 | 0.150500 | 0.333407 | 29 | true | 0.329196 | 3.492 | 6.060 | 6.063 | logistic | 0.337980 |
| 500000 | 2 | 1 | 0.151100 | 0.333771 | 28 | true | 0.332565 | 4.318 | 14.564 | 14.052 | logistic | 0.332026 |
| 500000 | 3 | 1 | 0.151100 | 0.333771 | 28 | true | 0.332565 | 4.523 | 14.470 | 14.164 | logistic | 0.332026 |
| 1000000 | 2 | 1 | 0.150450 | 0.333868 | 28 | true | 0.333006 | 5.239 | 23.271 | 21.429 | logistic | 0.331884 |
| 1000000 | 3 | 1 | 0.150450 | 0.333924 | 27 | true | 0.332728 | 5.237 | 24.704 | 23.081 | logistic | 0.331883 |
| 2000000 | 2 | 1 | 0.150245 | 0.334677 | 27 | true | 0.332254 | 7.172 | 29.126 | 29.493 | logistic | 0.335361 |
| 2000000 | 2 | 2 | 0.150245 | 0.334677 | 27 | true | 0.332254 | 7.282 | 28.879 | 29.309 | logistic | 0.335361 |
| 2000000 | 2 | 3 | 0.150245 | 0.334677 | 27 | true | 0.332254 | 7.282 | 28.892 | 29.418 | logistic | 0.335361 |
| 2000000 | 3 | 1 | 0.150245 | 0.334728 | 28 | true | 0.332606 | 7.283 | 39.290 | 40.316 | logistic | 0.335397 |
| 2000000 | 3 | 2 | 0.150245 | 0.334728 | 28 | true | 0.332606 | 7.275 | 38.653 | 38.945 | logistic | 0.335397 |
| 2000000 | 3 | 3 | 0.150245 | 0.334728 | 28 | true | 0.332606 | 7.183 | 39.479 | 39.301 | logistic | 0.335397 |

2M package-source round trip: logistic, 36.624 s; validation metrics exact=True, prediction sample exact=unknown (0 rows), measured on `6088b3dd479bcd8bf4aa549e33085b6c04059c86` with dirty flag `False`.
## EDA

Measured on commit `012ef500dd64e789abcbf1153a41541a58cd089e`; working tree dirty flag `False`.

Profile, classification and dataset identity preparation use warm caches outside the reported analyzer operation timer. Process-tree RSS still includes Python imports and cached setup.

| Rows | GB | Analyzer | Mode | Wall s (median) | Peak RSS MB | RSS / budget | Queries | Columns | Rows/s | Status |
|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| 100000 | 2 | categorical | EXACT | 0.158 | 238.5 | 0.116 | 14 | 14 | 633430.4 | succeeded |
| 100000 | 2 | numerical | STREAMING | 0.896 | 238.5 | 0.116 | 8 | 29 | 111655.7 | succeeded |
| 100000 | 3 | categorical | EXACT | 0.161 | 233.1 | 0.076 | 14 | 14 | 622042.4 | succeeded |
| 100000 | 3 | numerical | STREAMING | 0.908 | 233.2 | 0.076 | 8 | 29 | 110101.8 | succeeded |
| 500000 | 2 | categorical | EXACT | 0.243 | 272.2 | 0.133 | 14 | 14 | 2055075.2 | succeeded |
| 500000 | 2 | numerical | STREAMING | 1.837 | 272.2 | 0.133 | 8 | 29 | 272175.0 | succeeded |
| 500000 | 3 | categorical | EXACT | 0.241 | 265.6 | 0.086 | 14 | 14 | 2072176.0 | succeeded |
| 500000 | 3 | numerical | STREAMING | 1.804 | 265.6 | 0.086 | 8 | 29 | 277146.2 | succeeded |
| 1000000 | 2 | categorical | EXACT | 0.322 | 295.4 | 0.144 | 14 | 14 | 3109233.3 | succeeded |
| 1000000 | 2 | numerical | STREAMING | 3.023 | 295.4 | 0.144 | 8 | 29 | 330783.7 | succeeded |
| 1000000 | 3 | categorical | EXACT | 0.314 | 293.5 | 0.096 | 14 | 14 | 3188270.7 | succeeded |
| 1000000 | 3 | numerical | STREAMING | 2.981 | 293.5 | 0.096 | 8 | 29 | 335415.4 | succeeded |
| 2000000 | 2 | categorical | EXACT | 0.481 | 346.3 | 0.169 | 14 | 14 | 4153886.1 | succeeded |
| 2000000 | 2 | numerical | STREAMING | 5.246 | 346.3 | 0.169 | 8 | 29 | 381265.7 | succeeded |
| 2000000 | 3 | categorical | EXACT | 0.481 | 342.8 | 0.112 | 14 | 14 | 4161806.5 | succeeded |
| 2000000 | 3 | numerical | STREAMING | 5.234 | 342.8 | 0.112 | 8 | 29 | 382104.7 | succeeded |

### Cost-model time validation

| Rows | GB | Analyzer | Estimated s | Measured s (median) | Estimate / measured | Check |
|---:|---:|---|---:|---:|---:|---|
| 100000 | 2 | categorical | 0.173 | 0.158 | 1.096 | PASS |
| 100000 | 2 | numerical | 0.997 | 0.896 | 1.114 | PASS |
| 100000 | 3 | categorical | 0.173 | 0.161 | 1.076 | PASS |
| 100000 | 3 | numerical | 0.997 | 0.908 | 1.098 | PASS |
| 500000 | 2 | categorical | 0.425 | 0.243 | 1.747 | PASS |
| 500000 | 2 | numerical | 2.587 | 1.837 | 1.408 | PASS |
| 500000 | 3 | categorical | 0.425 | 0.241 | 1.761 | PASS |
| 500000 | 3 | numerical | 2.587 | 1.804 | 1.434 | PASS |
| 1000000 | 2 | categorical | 0.740 | 0.322 | 2.301 | PASS |
| 1000000 | 2 | numerical | 4.573 | 3.023 | 1.513 | PASS |
| 1000000 | 3 | categorical | 0.740 | 0.314 | 2.359 | PASS |
| 1000000 | 3 | numerical | 4.573 | 2.981 | 1.534 | PASS |
| 2000000 | 2 | categorical | 1.370 | 0.481 | 2.845 | PASS |
| 2000000 | 2 | numerical | 8.546 | 5.246 | 1.629 | PASS |
| 2000000 | 3 | categorical | 1.370 | 0.481 | 2.851 | PASS |
| 2000000 | 3 | numerical | 8.546 | 5.234 | 1.633 | PASS |

2M sampled-versus-exact summary: maximum absolute error 0.13690269809162636; median absolute error 0.00014666647211244478.

No EDA run exceeded 85% of its memory budget or spilled. The 2M-row `eda_all` median was 5.755 s at 2 GB and 5.710 s at 3 GB, both below the 60 s flag threshold; maximum measured RSS/budget was 0.169.

## M2 Part 2 advanced EDA matrix (2026-10-13)

Measured on commit `208d47bb27c7a76be179e5e9a8acab7d25860684` with `working_tree_dirty=false`. Host: Windows-11-10.0.26300-SP0; 3.12.10; total RAM 7.731 GiB. The deterministic Parquet generator produced 50-column datasets with 100,000, 1,000,000, and 2,000,000 rows. Each of five scenarios ran at 2 GB and 3 GB, with two invocations per point; repeat zero is a cold analyzer result and repeat one is a cache hit. All 60 invocations succeeded.

Cold measurements are process-tree wall time and peak RSS; `analysis s` is the reported analyzer operation time (profile/classifier setup is outside this timer). Estimates are the sum of planned analyzer seconds and the maximum per-analyzer estimated peak, because the scheduler executes analyzers sequentially. `temp MB` is measured peak DuckDB temporary-directory usage. Warm wall and RSS are recorded independently.

| Rows | Columns | Budget GB | Scenario | Mode(s) | Sample rows / pairs | Est s / peak MB | Analysis s | Cold wall s | Cold peak RSS MB | Temp MB | Findings | Warm wall s / RSS MB | Status |
|---:|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 100,000 | 50 | 2 | eda_datetime | EXACT | 100000 | 0.65 / 397.7 | 2.628 | 5.961 | 236.5 | 0.00 | 0 | 3.333 / 217.1 | succeeded / warm cache hit |
| 100,000 | 50 | 2 | eda_target | STREAMING | — | 0.55 / 384.0 | 0.004 | 3.364 | 220.0 | 0.00 | 0 | 3.321 / 220.1 | succeeded / warm cache hit |
| 100,000 | 50 | 2 | eda_quality | SAMPLED | 20065 | 1.30 / 408.4 | 0.417 | 3.768 | 264.3 | 0.00 | 5 | 3.552 / 217.4 | succeeded / warm cache hit |
| 100,000 | 50 | 2 | eda_correlation | SAMPLED | 20065 / 100 | 4.50 / 402.3 | 1.106 | 4.459 | 252.0 | 0.00 | 1 | 3.303 / 217.1 | succeeded / warm cache hit |
| 100,000 | 50 | 2 | eda_advanced | EXACT+STREAMING+SAMPLED | 20065,100000 / 100 | 7.00 / 408.4 | 4.212 | 7.517 | 265.3 | 0.00 | 6 | 3.417 / 220.0 | succeeded / warm cache hit |
| 100,000 | 50 | 3 | eda_datetime | EXACT | 100000 | 0.65 / 397.7 | 2.629 | 6.017 | 237.1 | 0.00 | 0 | 3.360 / 217.0 | succeeded / warm cache hit |
| 100,000 | 50 | 3 | eda_target | STREAMING | — | 0.55 / 384.0 | 0.004 | 3.343 | 218.9 | 0.00 | 0 | 3.405 / 219.6 | succeeded / warm cache hit |
| 100,000 | 50 | 3 | eda_quality | SAMPLED | 20065 | 1.30 / 408.4 | 0.443 | 3.783 | 264.0 | 0.00 | 5 | 3.340 / 216.7 | succeeded / warm cache hit |
| 100,000 | 50 | 3 | eda_correlation | SAMPLED | 20065 / 100 | 4.50 / 402.3 | 1.238 | 4.552 | 250.5 | 0.00 | 1 | 3.322 / 216.7 | succeeded / warm cache hit |
| 100,000 | 50 | 3 | eda_advanced | EXACT+STREAMING+SAMPLED | 20065,100000 / 100 | 7.00 / 408.4 | 4.234 | 7.603 | 265.0 | 0.00 | 6 | 3.368 / 220.1 | succeeded / warm cache hit |
| 1,000,000 | 50 | 2 | eda_datetime | SAMPLED | 199998 | 0.80 / 411.5 | 5.313 | 8.846 | 254.1 | 0.00 | 0 | 3.443 / 217.2 | succeeded / warm cache hit |
| 1,000,000 | 50 | 2 | eda_target | STREAMING | — | 1.00 / 384.0 | 0.009 | 3.584 | 220.8 | 0.00 | 0 | 3.915 / 217.4 | succeeded / warm cache hit |
| 1,000,000 | 50 | 2 | eda_quality | SAMPLED | 20058 | 1.30 / 408.4 | 0.846 | 4.448 | 322.6 | 0.00 | 5 | 3.543 / 217.0 | succeeded / warm cache hit |
| 1,000,000 | 50 | 2 | eda_correlation | SAMPLED | 20058 / 100 | 4.50 / 402.3 | 1.469 | 5.058 | 301.2 | 0.00 | 1 | 4.523 / 217.2 | succeeded / warm cache hit |
| 1,000,000 | 50 | 2 | eda_advanced | SAMPLED+STREAMING | 20058,199998 / 100 | 7.60 / 411.5 | 7.931 | 11.610 | 322.1 | 0.00 | 6 | 3.720 / 220.9 | succeeded / warm cache hit |
| 1,000,000 | 50 | 3 | eda_datetime | SAMPLED | 199998 | 0.80 / 411.5 | 5.333 | 8.940 | 255.8 | 0.00 | 0 | 3.653 / 217.7 | succeeded / warm cache hit |
| 1,000,000 | 50 | 3 | eda_target | STREAMING | — | 1.00 / 384.0 | 0.008 | 3.686 | 219.3 | 0.00 | 0 | 3.661 / 216.1 | succeeded / warm cache hit |
| 1,000,000 | 50 | 3 | eda_quality | SAMPLED | 20058 | 1.30 / 408.4 | 0.853 | 4.490 | 322.3 | 0.00 | 5 | 3.658 / 217.6 | succeeded / warm cache hit |
| 1,000,000 | 50 | 3 | eda_correlation | SAMPLED | 20058 / 100 | 4.50 / 402.3 | 1.482 | 5.073 | 304.1 | 0.00 | 1 | 3.644 / 217.5 | succeeded / warm cache hit |
| 1,000,000 | 50 | 3 | eda_advanced | SAMPLED+STREAMING | 20058,199998 / 100 | 7.60 / 411.5 | 7.772 | 11.405 | 324.9 | 0.00 | 6 | 3.726 / 220.7 | succeeded / warm cache hit |
| 2,000,000 | 50 | 2 | eda_datetime | SAMPLED | 199922 | 0.80 / 411.5 | 5.301 | 9.183 | 258.3 | 0.00 | 0 | 3.862 / 216.9 | succeeded / warm cache hit |
| 2,000,000 | 50 | 2 | eda_target | STREAMING | — | 1.50 / 384.0 | 0.013 | 3.890 | 222.1 | 0.00 | 0 | 3.878 / 222.0 | succeeded / warm cache hit |
| 2,000,000 | 50 | 2 | eda_quality | SAMPLED | 19810 | 1.30 / 408.4 | 1.261 | 5.087 | 347.6 | 0.00 | 5 | 4.253 / 217.0 | succeeded / warm cache hit |
| 2,000,000 | 50 | 2 | eda_correlation | SAMPLED | 19810 / 100 | 4.50 / 402.3 | 1.623 | 5.444 | 336.7 | 0.00 | 1 | 3.889 / 216.4 | succeeded / warm cache hit |
| 2,000,000 | 50 | 2 | eda_advanced | SAMPLED+STREAMING | 19810,199922 / 100 | 8.10 / 411.5 | 8.465 | 12.390 | 359.4 | 0.00 | 6 | 3.952 / 221.8 | succeeded / warm cache hit |
| 2,000,000 | 50 | 3 | eda_datetime | SAMPLED | 199922 | 0.80 / 411.5 | 5.478 | 9.333 | 255.7 | 0.00 | 0 | 3.891 / 217.3 | succeeded / warm cache hit |
| 2,000,000 | 50 | 3 | eda_target | STREAMING | — | 1.50 / 384.0 | 0.013 | 3.911 | 217.7 | 0.00 | 0 | 3.869 / 222.5 | succeeded / warm cache hit |
| 2,000,000 | 50 | 3 | eda_quality | SAMPLED | 19810 | 1.30 / 408.4 | 1.283 | 5.101 | 342.6 | 0.00 | 5 | 3.839 / 217.3 | succeeded / warm cache hit |
| 2,000,000 | 50 | 3 | eda_correlation | SAMPLED | 19810 / 100 | 4.50 / 402.3 | 1.702 | 5.616 | 327.1 | 0.00 | 1 | 3.932 / 217.7 | succeeded / warm cache hit |
| 2,000,000 | 50 | 3 | eda_advanced | SAMPLED+STREAMING | 19810,199922 / 100 | 8.10 / 411.5 | 8.312 | 12.120 | 362.6 | 0.00 | 6 | 4.105 / 222.0 | succeeded / warm cache hit |

The 2 GB and 3 GB configurations chose the same modes and samples at every size. Datetime was exact on 100K and sampled at 1M/2M (199,998 and 199,922 rows). Target counts used streaming aggregation. Quality sampled about 20K rows and 40 columns. Correlation sampled about 20K rows, selected 30 columns, and evaluated 100 pairs. The combined scenario executed datetime, target, quality, and correlation in that order. No model training was run.

Datetime planner calibration follow-up: the recorded datetime analyzer wall times
were 2.628s at 100K rows, 5.313s at 1M, and 5.301s at 2M, while the 2M
estimate was only 0.80s. The old formula priced sampled row-column work but
omitted the nearly fixed sample-read and Python aggregation overhead. The
calibrated conservative estimate is `2.5 + 2.9 * min(rows, 1M) / 1M` seconds
(with the old per-cell estimate as a lower bound), yielding 2.79s at 100K and
5.40s at 1M/2M. This changes only planner time estimates; no 2M benchmark was
rerun.

The deterministic 2M generator has an effective width of 50 columns (including target and designated special columns). Correlation’s measured cost estimate was conservative: independent 2M measurements estimated 4.50 s and 402.3 MiB, while analyzer wall time was 1.62–1.70 s. Datetime estimated 0.80 s / 411.5 MiB for the 2M sample; observed operation time was about 5.3–5.5 s, so its time coefficient needs calibration. Quality estimated 1.30 s / 408.4 MiB and observed 1.26–1.30 s at 2M. The 2 GB vs 3 GB difference did not change planner modes or samples; the measured cold 2M combined run took 12.390 s / 359.4 MiB at 2 GB and 12.120 s / 362.6 MiB at 3 GB. The repeated combined cache hit took 3.952 s / 221.8 MiB at 2 GB and 4.105 s / 222.0 MiB at 3 GB.

The harness initially surfaced a negative pair count from cached results produced before the counter fix. The bounded-pair regression test reproduced the arithmetic error; the analyzer now reports the number actually processed, increments its version to invalidate old cached outputs, and the corrected clean-commit matrix reports exactly 100 evaluated pairs for each correlation scenario. The first diagnostic matrix is not used as final evidence.

### Lending Club bounded validation

Read-only analysis used the already-derived binary dataset in `data/lending-club-audit-home`, dataset identity `477e1eca…`, with 1,345,310 rows and 151 columns. The full-data profile and classifier sampling caches were reused; analyzers then produced version-2 outputs. The measured warm replay at a 2 GB budget completed in 3.679 s at 218.4 MiB process-tree peak RSS (OS peak working set 222.8 MiB). It returned cache hits for datetime, target, quality, and correlation; quality with a different sentinel configuration was separately recomputed in 4.445 s at 306.5 MiB peak RSS. No training or model inference occurred.

Target counts were 1,076,751 `Fully Paid` (80.0374%) and 268,559 `Charged Off` (19.9626%), with zero missing targets in the 1,345,310-row binary subset. `issue_d` recorded `%b-%Y` evidence and the bounded result parsed 198,969 sampled values successfully. Quality analyzed 40 columns; the configured string sentinel `dti="999"` had zero occurrences in its 19,512-row sample. An independent exact projected DuckDB query (512 MB DuckDB memory limit, one thread) measured zero `dti="999"` occurrences among 1,345,310 rows in 0.917 s at 100.9 MiB process-tree RSS. Structural missingness reported sampled associations among `desc`, `member_id`, and `mths_since_last_record`; correlation selected 30 of 122 eligible columns and evaluated 100 pairs over 19,512 rows. Identifier evidence marked `id` and `url` as identifier-like. These are random row-order samples, not temporal validation.

The complete rows, planner estimates, stage timings, sample sizes, analyzer outputs, and host metadata are retained in the ignored machine-readable artifact `benchmarks/results/audit/m2_part2/latest.json`; the Lending Club result payload is in `benchmarks/results/audit/m2_part2/lending-club-binary-eda.json`. No data or results JSON are committed.

## M2 Part 3 leakage and split measurements (2026-10-13)

These lightweight local measurements were run on clean commit
`cef661c71fc24435e503a2b51af74fd49483284` (`working_tree_dirty=false`), Windows
11, Python 3.12.10, DuckDB 1.5.6, scikit-learn 1.9.1, 10 physical / 12 logical
cores, and 7.731 GiB host RAM. The generated Parquet workloads had 50 columns.
Each analyzer/row-count/budget point ran twice in separate worker processes.
First leakage invocations were cold, the second were cache hits. Split
invocations are uncached deterministic helpers. All 36 operations succeeded.
The final result is `benchmarks/results/audit/m2p3_lightweight_verified/latest.json`
(ignored); it contains host details, full per-repeat process RSS, analyzer
results, estimates, sampling fractions, cache state, and split partition counts.

`worker s` is the analyzer/split operation timing; `process s` includes Python
startup and worker setup. `RSS MB` is maximum process-tree RSS over both repeats.
Leakage screening uses at most 20,000 rows, 30 features, and 20 probes. Planner
estimates were 2.2 s / 390.9 MiB at 10K and 3.4 s / 397.7 MiB at 50K/100K.
Actual cold analyzer operation was 0.778–0.797 s at 10K, 1.445–1.451 s at
50K, and 1.465–1.511 s at 100K; warm cache operations were 0.019–0.029 s.
Across cold runs, Tier 2 took 0.683–1.332 s and dominated; Tier 3 took
0.053–0.082 s; Tier 1 took 0.0004–0.0005 s. Every leakage point screened 30
features and executed 17 probes. At 10K the full dataset was sampled; at 50K
and 100K the sample fractions were 0.3968 and 0.1989.

| Rows | Scenario | Mode | Sample / retained rows | Worker s, 2 GB cold/warm | Worker s, 3 GB cold/warm | Process s, cold/warm range | Max RSS MB | Planner estimate s / MiB | Cache cold/warm |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| 10,000 | leakage | SAMPLED | 10,000 / 10,000 | 0.797 / 0.019 | 0.778 / 0.021 | 6.977–7.828 | 245.0 | 2.2 / 390.9 | miss / hit |
| 50,000 | leakage | SAMPLED | 19,840 / 50,000 | 1.445 / 0.026 | 1.451 / 0.029 | 3.362–4.874 | 239.2 | 3.4 / 397.7 | miss / hit |
| 100,000 | leakage | SAMPLED | 19,890 / 100,000 | 1.465 / 0.019 | 1.511 / 0.020 | 3.343–4.870 | 240.2 | 3.4 / 397.7 | miss / hit |
| 10,000 | temporal split | exact helper | 8,547 / 10,000 | 0.003 / 0.004 | 0.004 / 0.003 | 3.388–3.400 | 227.5 | not applicable | uncached |
| 50,000 | temporal split | exact helper | 42,437 / 50,000 | 0.015 / 0.015 | 0.016 / 0.015 | 3.280–3.556 | 231.3 | not applicable | uncached |
| 100,000 | temporal split | exact helper | 85,060 / 100,000 | 0.031 / 0.030 | 0.031 / 0.031 | 3.288–3.348 | 234.6 | not applicable | uncached |
| 10,000 | group split | exact helper | 10,000 / 10,000 | 0.009 / 0.008 | 0.009 / 0.009 | 3.390–3.470 | 228.1 | not applicable | uncached |
| 50,000 | group split | exact helper | 50,000 / 50,000 | 0.046 / 0.049 | 0.046 / 0.044 | 3.351–4.228 | 235.9 | not applicable | uncached |
| 100,000 | group split | exact helper | 100,000 / 100,000 | 0.093 / 0.092 | 0.092 / 0.090 | 3.406–3.432 | 243.6 | not applicable | uncached |

The temporal scenario omitted rows with missing synthetic timestamps before
calling the strict splitter: 1,453 at 10K, 7,563 at 50K, and 14,940 at 100K.
It retained full partitions of 5,129/1,709/1,709; 25,462/8,493/8,482; and
51,047/17,002/17,011 for train/validation/test. Group scenarios assigned
deterministic synthetic entities with no cross-partition overlap and produced
the requested 60/20/20 row counts. Both budgets chose identical splits and
sampling behavior. Peak RSS ranged from 227.3 to 245.0 MiB at 2 GB and 227.5 to
245.5 MiB at 3 GB (at most 0.120 and 0.080 of configured budgets respectively).
Direct split helpers are not planner-managed analyzer work, so they have no
planner time or memory estimate; the harness records measured operation and
process-tree RSS instead.

### Bounded Lending Club leakage validation

The existing registered binary derivative was read on clean commit
`2795084e68a6a42bea1ab41a6ebd0a93e2ceb38d` (`working_tree_dirty=false`) from
`data/lending-club-audit-home`, identity
`477e1eca3bee5552c9a4c9dfac8af4c81ffe2e9bc0b8acdba78d31543d051b01`, with
1,345,310 rows × 151 columns. The full registered dataset has 2,260,701 rows,
33 more than the H4 ingest measurement of 2,260,668; this lineage difference
remains unresolved. The measured EDA run used a 2 GB budget, 1 thread, and a
10-minute time budget. Available RAM was 2,444,570,624 bytes before and
2,448,269,312 bytes after; swap use was 815,255,552 bytes at both checks.
It completed in 0.997 analyzer seconds at 20,220 sampled rows, screened 30
features, ran 14 single-feature probes, and returned review warnings without
excluding features. The configured pattern-priority screen selected
`hardship_*`, `settlement_*`, `out_prncp`, `total_pymnt*`, `recoveries`,
`collection_recovery_fee`, `last_pymnt*`, `next_pymnt*`, `id`, and `issue_d`.
`id` was marked identifier-like; `issue_d` had DATETIME classifier evidence and
the cached profiler evidence recorded `%b-%Y` coverage of 1.0 over a
10,000-value sample. No model training, test evaluation, or predictive leakage
comparison was run.

The first CLI profile attempt did not yield captured JSON: while it was running,
the output file remained 0 bytes and available RAM moved from 2,485,198,848 to
1,907,687,424 bytes; swap use moved from 821,768,192 to 819,449,856 bytes. The
process was no longer present at the next check, and its exit status was not
captured. The bounded leakage run itself completed successfully. A 1 GB EDA
invocation was rejected before dataset access with the exact validation error:
`ValidationError: 1 validation error for ResourceBudget; memory_gb Input should
be greater than or equal to 2`.

The saved real-data analyzer payload is the ignored
`benchmarks/results/audit/lending_club_leakage_prioritized.json`. The run does
not establish that a time-ordered Lending Club model is leakage-free; `issue_d`
requires domain review of which predictors would be available at loan issue.

| ID | Severity | Category | Evidence | Suspected cause | Proposed follow-up | Milestone |
|---|---|---|---|---|---|---|
| M2P3-01 | Medium | Resource verification | The standalone full `glassbox profile` invocation did not yield captured JSON while available RAM moved below 2 GiB; the cached evidence and bounded leakage analyzer were available and the latter completed at 2 GB. | Full profile work and process setup compete with the host's limited free RAM; this attempt did not return a terminal result for inspection. | Retry standalone profile and model evaluation with monitored headroom on a stable cloud host. | H3 / M2 reliability |
| M2P3-02 | Medium | Statistical coverage | The real-data analyzer screened the configured 27 matching names plus three metadata-priority columns within the 30-feature cap; statistical results are still sampled and advisory. | Deliberate fixed feature/sample/probe caps trade exhaustive coverage for bounded work. | Use narrower, explicitly reviewed patterns or raise caps only with planner and cloud measurements. | M2 Part 3 follow-up |
| M2P3-03 | Low | Benchmark calibration | Direct split helper scenarios report measured operation/RSS but no planner estimate. | The split helper is a deterministic function, not a separately scheduled analyzer. | If split construction becomes planner-managed, add a measured row-scale cost estimate then. | M2 Part 4 integration |

#### Leakage probe split-identity follow-up

The analyzer output change that added explicit deterministic screening-partition
digests was measured on clean commit
`57195ac4e13d515f45541fb38262bea784986ebc` (`working_tree_dirty=false`). The
version-2 analyzer was re-run twice at each 10K/50K/100K size and 2 GB/3 GB
budget (12 successful operations). At 2 GB, cold/warm analyzer operation times
were 0.810/0.016 s, 1.464/0.022 s, and 1.479/0.026 s. At 3 GB they were
0.785/0.024 s, 1.637/0.024 s, and 1.501/0.022 s. Peak process-tree RSS ranged
from 239.1 to 245.0 MiB. Every completed probe contains a 64-character
`split_identity` digest covering dataset identity, target, seed, sample size,
and sampled train/validation positions. First runs were cache misses and second
runs cache hits; the estimate remained 2.2 s / 390.9 MiB at 10K and 3.4 s /
397.7 MiB at 50K/100K.

The version-2 Lending Club result was captured on the same clean commit with
the existing binary dataset. At a 2 GB budget, host available RAM was
2,383,581,184 bytes before and 2,557,022,208 after; swap usage was
788,254,719 bytes at both checks. Analyzer wall time was 1.188 s over 20,220
sampled rows; 30 features were screened, 14 probes ran, and 30 advisory
findings were returned. Ten high-cardinality columns were skipped by the
bounded statistical/probe encoder: `settlement_amount`,
`collection_recovery_fee`, `last_pymnt_amnt`, `recoveries`, `total_pymnt`,
`total_pymnt_inv`, `last_pymnt_d`, `id`, `issue_d`, and
`sec_app_earliest_cr_line`. Their Tier 1 name/identifier/timestamp evidence is
still advisory. No feature was automatically excluded. The probe
partition digest was
`b17f5335145a5652175cce196dd40c4ae6380f0064a7a4e7d9498eb087539c68`.
The ignored version-2 payload is
`benchmarks/results/audit/lending_club_leakage_v2.json`. Lending Club model
training and test evaluation remain unrun.

### Deferred cloud verification

Do not extrapolate these workloads beyond 100K rows. Cloud measurements remain
for 1M, 2M, 5M, and optionally 10M rows at 2/4/8/16 GB where applicable,
Lending Club leakage screening, temporal/group split scaling, the resource-safe
H3 Logistic/LightGBM matrix, and repeated full generated-artifact validation.
H3 remains partially verified and resource-blocked; M2 remains in progress.

### M2 Part 5 offline report rendering

The deterministic synthetic evidence benchmark ran on Windows 11 / Python
3.12.10 with 7.731 GiB total physical RAM. Base commit was
`e9e4879609d42387fefd9f5857cf7a6f51cac65a`; `working_tree_dirty=true` because
the report implementation was being measured before its documentation commit.
The benchmark used 100,000 declared rows, one quality result, and exactly one
finding and Ledger entry per reported feature; evidence was generated outside
the load/render timers. Process-tree wall time includes interpreter startup and
evidence fixture creation. The ignored raw result is
`benchmarks/results/audit/m2p5_reporting/latest.json`.

| Columns | Findings | Ledger decisions | SVG chart elements | Load + validate (s) | Render (s) | Process-tree wall (s) | Peak process-tree RSS (MiB) | HTML bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | 50 | 50 | 20 | 0.01917 | 0.04816 | 0.76243 | 60.852 | 126,774 |
| 150 | 150 | 150 | 20 | 0.02967 | 0.05893 | 0.74346 | 62.277 | 347,228 |
| 500 | 500 | 500 | 20 | 0.04069 | 0.11109 | 0.82066 | 66.992 | 1,117,418 |

The 500-column/500-finding artifact was about 1.07 MiB. The configured 20 MiB
input and 40 MiB rendered-output limits are rejection bounds, not truncation
thresholds; report evidence is never silently discarded. This bounded evidence
matrix provides a size target rather than a scale guarantee for arbitrarily
large Ledgers or high-cardinality analyzer payloads.

An existing generated package at `data/m1-roundtrip-package` was rendered with
no dataset access or model execution. The report output was 383,432 bytes,
contained the recorded validation AP `0.3329271797495422` and test AP
`0.3341729422250374`, and its manifest verification returned no errors. The
report output SHA-256 was
`83d4ae145b67fbd6df3cf04a430b5e4689bda8b8024b30c5e36073991b538a26` and the
canonical source-evidence SHA-256 was
`525cb15e742c4ddfd8bf00e6518b0f0cd4f995588bf17274c3246c82e3e3f363`. The HTML
contained no external URL assets. The package's recorded 2M dataset row count is
metadata only; report generation did not open that dataset.

### M2 Part 6 reviewable plan and approval gate

The reproducible `benchmarks/plan_gate.py` run used a temporary isolated
`GLASSBOX_HOME` and a deterministic 5,000-row, 3-column synthetic Parquet file.
It exported and validated a plan, approved it, ran Dummy and Logistic through
`run --plan`, verified the generated package manifest, then replayed the
packaged winner's generated `training.py` in a separate output directory. The
measurement was taken on commit `7abcbaeed1cbea66aa50d2bbd411a122db667ec5` with
`dirty=true`; the only tracked modifications at measurement time were pending
documentation updates. These historical values are preserved here; the newer
Part 7 runner writes to a separate JSON path.

| Measurement | Result |
|---|---:|
| Rows × columns | 5,000 × 3 |
| Plan generation | 0.484793 s |
| Plan validation | 0.103037 s |
| Approval and Ledger write | 0.124890 s |
| Canonicalization | 0.000383 s |
| Approved training run | 9.178773 s |
| Isolated generated-script replay | 2.695668 s |
| Whole benchmark wall time | 16.660677 s |
| Peak process-tree RSS, whole workflow | 413.695 MiB |
| Peak process-tree RSS, replay subprocess | 172.992 MiB |

The executed and approved plan identities matched at
`87389bd159fdcedbffc3aaf9e7818104ba91d59c311bc10eb822c865724a7def`. Manifest
verification passed. Replay validation metrics, the saved validation
prediction sample, and partition identity were identical to the original
winner's recorded output. The experiment report rendered the recorded approval
and override evidence. This is a small functional check, not a memory-estimator
calibration or a large-data performance guarantee.

### M2 Part 7 reliability workflow and presets

The updated `benchmarks/plan_gate.py` run used a clean tree at commit
`76e677f931dde3ed84a764ad8ca1fb447fd54271` (`dirty=false`), Python 3.12.10 on
Windows 11 (`Windows-11-10.0.26300-SP0`), Intel64 Family 6 Model 154 Stepping 4,
12 logical CPUs and 8,301,043,712 bytes total physical RAM. The deterministic
5,000-row × 3-column fixture (seed 407) used 2 GB, 1-thread, 15-minute settings
for EDA, training and search. The sequential workflow ran preset EDA with
target/quality/leakage, saved and rendered EDA evidence, exported/validated/
approved a plan, executed standard generated training, checked the manifest,
replayed the winning `training.py` in isolation, and ran a separate two-model,
two-round successive-halving experiment. The full raw JSON is ignored at
`benchmarks/results/audit/m2-reliability.json`.

| Stage / measurement | Result |
|---|---:|
| Ingest | 0.1714470 s |
| EDA: target, quality, leakage | 0.4707769 s |
| EDA report | 0.0531714 s; 39,145 bytes |
| Plan generation | 0.3438701 s |
| Validation / approval | 0.0920791 / 0.1207949 s |
| Canonicalization | 0.0002703 s |
| Approval-gated standard run | 8.9995086 s |
| Isolated generated-script replay | 3.0640285 s; 173.109375 MiB peak process-tree RSS |
| Separate successive-halving run | 16.8135500 s; completed |
| Whole workflow wall time | 33.8483411 s |
| Whole workflow peak process-tree RSS | 445.21484375 MiB |
| Sampled peak Glassbox temporary-directory use | 30,441 bytes |
| Standard package size | 145,799 bytes |

The approved/executed plan identities matched at
`106239792bb54aa880422b69d8fdd55e192a0aba51b892f73e3a0d015d922071`.
Manifest verification passed;
replay validation metrics, the stored validation prediction sample, and
partition identity were identical. Temp-directory use was sampled every 50 ms;
shorter-lived files between samples may not be observed. This
5K fixture does not calibrate scale resource use. See the [M2 reliability
audit](audits/m2-reliability-audit.md) for coverage, failure boundaries and the
deferred cloud checklist.

### M2 Part 7.1 coordination and crash-recovery workflow

Measured from a clean tree at commit `8e35d02b3b150408412927ab57dd5b59adcd80d2`
(`dirty=false`) using the updated `benchmarks/plan_gate.py`. Environment was
Windows 11 (`Windows-11-10.0.26300-SP0`), Python 3.12.10, 12 logical CPUs,
8,301,043,712 bytes total RAM. The fixture was 5,000 rows × 3 columns, seed
407, with 2 GB / 1 thread / 15-minute settings. It exercised an abandoned
staging recovery, preset EDA, report, approved plan, generated training,
manifest verification, isolated replay, and a separate two-model,
two-round successive-halving run. No external dataset or Lending Club training
was involved.

| Measurement | Recorded result |
|---|---:|
| Available RAM before / after | 1,939,906,560 / 1,877,725,184 bytes |
| Swap used before / after | 735,862,784 / 730,357,760 bytes |
| Lock acquisition duration | 0.0 s, as recorded by the lock timer |
| Resource admission duration | 0.014999999999417923 s |
| Abandoned-stage recovery duration | 0.02430669999739621 s; owned stage removed |
| Ingest / EDA / EDA report | 0.35335249999479856 / 1.0233197000052314 / 0.10371990000567166 s |
| Plan generation / validation / approval | 0.7667699000012362 / 0.2201241000002483 / 0.2602292000010493 s |
| Approved generated training | 9.748913999996148 s |
| Isolated generated `training.py` replay | 2.805311199997959 s; 172.63671875 MiB peak RSS |
| Separate successive-halving run | 18.119403900003817 s; completed |
| Whole workflow wall time / process-tree peak RSS | 37.7149666999976 s / 445.0859375 MiB |
| Sampled peak temporary disk / standard package size | 30,722 / 145,798 bytes |
| EDA report size | 39,136 bytes |
| Plan identity / manifest / replay | identities matched; manifest passed; validation metrics, partition identity and validation predictions identical |

Available RAM and swap values are reported as the measured before/after
snapshots above; this run recorded no swap growth. Temporary disk was sampled
by the existing harness at 50 ms intervals. The measurement is a
functional resource snapshot on one Windows host, not a host-pressure or scale
guarantee. Raw JSON is ignored at `benchmarks/results/audit/m2-reliability.json`.

### M3 Part 1 feature discovery

Measured with `python -m benchmarks.feature_discovery` on Windows 11 / Python
3.12.10, commit `db7a1679db23d00b4094e7ca15e084ad88deeda7`, clean tree
(`dirty=false`). Each
operation used a 2 GB configured budget and one thread. Fixtures contain
10,000 rows of deterministic saved synthetic EDA evidence (seed 274); they do
not run analyzers or train models. Process-tree RSS and outer wall time are
measured by `benchmarks.harness.measure_subprocess`. Discovery time is the
in-worker timer. The same persisted evidence shape is consumed directly; there
is no separate feature-discovery cache.

| Evidence columns | Rows | Retained / rejected candidates | Estimated proposed output width | Discovery seconds | Process wall seconds | Peak process-tree RSS MiB | Artifact bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | 10,000 | 100 / 300 | 100 | 0.03170759999920847 | 0.8330268999998225 | 62.265625 | 402,290 |
| 150 | 10,000 | 100 / 1,100 | 100 | 0.11448830000153976 | 0.8380204999994021 | 77.18359375 | 1,216,791 |
| 500 | 10,000 | 100 / 3,900 | 100 | 0.35946830000466434 | 1.1759118000045419 | 88.7265625 | 4,141,041 |

All three worker exit codes were zero. The retained-width figure is a planning
estimate only; no transformed matrix was allocated. Analyzer reruns and model
training were both false in the recorded worker results. Full raw results are
ignored at `benchmarks/results/audit/m3-feature-discovery.json`. These synthetic
evidence measurements do not establish recommendation quality or 1M+ scale
performance.

### M3 Part 2 train-fitted transformation pipeline

`python scripts/benchmark_feature_transform.py` measured the explicit
transformation pipeline on Windows 11 / Python 3.12.10 at clean commit
`8d3a090d214a6146cbcc297e8082d09844fe72c1` (`dirty=false`). The
deterministic seed was 321; 7,500 rows were split by fixed row ranges into
5,250 train, 1,125 validation, and 1,125 test rows. Budget: 2 GB, one thread.
The fixture included skewed/missing numerics, low-cardinality one-hot, a
1,200-level hashing column, and UTC datetime parts. Validation also included
a validation-only category and numeric outlier. These are measurements of the
feature API; this was not model training or the full registered-data flow.

| Fit seconds | Transform train+validation+test seconds | Restore+validation replay seconds | Peak process RSS bytes | Estimated pipeline peak bytes | Output width | Sparse | State bytes | Replay |
|---:|---:|---:|---:|---:|---:|---|---:|---|
| 0.0180050 | 0.0357916 | 0.0070746 | 104,493,056 | 1,556,208 | 138 | yes | 60,394 | equal including NaNs |

The recorded harness samples process-tree RSS every 20 ms; the runner had no
subprocess child during this measurement, so the RSS is the benchmark process.
The estimated pipeline peak is not a host RSS guarantee and excludes memory
already used by an input DataFrame. Raw JSON is ignored at
`benchmarks/results/audit/m3-feature-transform.json`.

### M3 Part 3 feature selection

Measured with `python scripts/benchmark_feature_selection.py` on clean commit
`73189efefd0ebe10c14f8cafec14daeacfe0f6ee` (`dirty=false`), Windows 11,
Python 3.12.10. The deterministic synthetic data contained 7,500 rows and 9
raw predictor columns (seed 913); the fixed partition was 5,250 train, 1,125
validation and 1,125 test. Budget was 2 GB and one thread. The existing
FeaturePipeline was fit on train and transformed all three partitions, then
only the transformed training matrix and training labels were passed into
selection. Validation and test were not passed to the selection call. The
benchmark ran no model and no permutation diagnostic.

| Transform train/validation/test (s) | Selection (s) | Repeat selection (s) | Process-tree peak RSS (bytes) | Increment over baseline (bytes) | Estimated selection peak (bytes) | Output width | Pairs evaluated / capped | Redundancy groups | Retain / review-or-remove | Artifact bytes | Restore valid / repeat identity |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0.0635688 | 0.6817304 | 0.6422415 | 184,131,584 | 9,183,232 | 3,026,096 | 47 | 1,000 / 1,000 | 1 | 43 / 4 | 60,199 | yes / equal |

The cap intentionally evaluated 1,000 of the 1,081 possible pairs and records
that truncation. The 1,125-row test split was formed for provenance but never
read or transformed by the selection benchmark. The estimated peak was about
3.0 MB for this matrix; measured incremental process-tree RSS was 8.8 MiB,
while absolute process RSS includes the Python/scientific-stack baseline.
Selection is a bounded local fixture
measurement, not a 1M+ scaling or RSS guarantee. The output JSON is ignored at
`benchmarks/results/audit/m3-feature-selection.json`.
# M3 Part 4 — Approved feature integration

The approved synthetic workflow was measured on Windows 11 with 2 GB
configured memory and one thread. Code commit at measurement was
`79447e0fe1ad5740053c42d2b7145b034b5d9516`; the working tree was **dirty**
because this integration change was under development. This is local fixture
evidence, not clean-tree or large-data calibration.

| Measurement | Recorded result |
|---|---:|
| Dataset rows | 5,000 |
| End-to-end test workflow time | 37.0472061 s |
| Full measured pytest process-tree wall time | 41.8441922 s |
| Peak process-tree RSS | 465.5546875 MiB |
| Final Logistic candidate process-tree peak RSS | 179.265625 MiB |
| Approved Part 2 feature fit time (terminal rung) | 0.0262068 s |
| Transform time (terminal rung) | 0.0080525 s |
| Terminal-rung Logistic training wall time | 3.0469999999986612 s |
| Terminal-rung training rows | 3,000 of 3,000 planned train rows |
| Search rungs / training rows | 2 / 1,500 then 3,000 |
| Generated / selected feature width | 3 / 1 |
| Fitted feature-state JSON | 3,920 bytes |
| Published package | 754,233 bytes |
| Experiment workspace | 1,358,567 bytes |
| Isolated generated training replay | 2.9210706 s |
| Isolated generated search replay | 14.2104499 s |
| Search winner | Logistic |
| Validation AP, round 1 / round 2 | 0.8654772430028587 / 0.8654772430028587 |
| Manifest / training metrics replay / search selection | passed / identical / identical |

The two candidate rounds had different training-subset identities and different
fitted-state identities for the fitted standard scaler. Raw-input package
prediction returned all requested rows. Package and workspace byte counts are
the observed directory sizes after completion, not peak temporary-disk usage.
The test used a 5K synthetic plan fixture and included EDA, plan approval,
two-round search, package prediction, generated `training.py` replay, generated
`search.py` replay, and HTML report rendering. It did not train on Lending Club
or validate scale beyond this fixture.

## M3 Part 5 — Cleaning, export, and utility

The lifecycle fixture was run with a clean tracked tree at commit
`db9ae466bbe3c52df36326cb5839200792b8c5b0` (`dirty=false`) on Windows 11
build `10.0.26300`, Python `3.12.10`, with seed `407`, a 2 GB configured
budget, and one thread. The synthetic registered dataset had 5,000 rows. The
approved experiment used the fixed 3,000-row training and 1,000-row validation
partition; the test lockbox was not opened by the utility comparison. The
measurement ran the integration test under an external process-tree RSS sampler.
The ignored raw result is `benchmarks/results/audit/m3-part5-lifecycle.json`.

| Measurement | Result |
|---|---:|
| Lifecycle test wall time | 44.9999061 s |
| Single lifecycle-test command process-tree wall time | 50.3975157 s |
| Single lifecycle-test command process-tree peak RSS | 488,996,864 bytes |
| Full pytest suite duration (pytest summary) | 543.42 s |
| Terminal candidate peak RSS | 178.88671875 MiB |
| Terminal rung cleaning fit / train transform | 0.0016554 / 0.0009655 s |
| Training feature fit / transform | 0.0352734 / 0.0080913 s |
| Terminal Logistic model training | 3.0160000 s |
| Two-round generated search | 2 rounds; Logistic winner |
| Generated training / search replay | 2.9067120 / 14.3413240 s |
| Package / fitted-state size | 803,655 / 5,635 bytes |
| Export runtime / output | 0.2053333 s / 58,426 bytes |
| Attached offline report size | 293,631 bytes |
| Generated / selected feature width | 3 / 1 |
| Manifest / exact replay metric check | valid / passed |

**Timing correction:** `50.3975157 s` and `488,996,864 bytes` came from an
external process-tree sampler around
`pytest -s -q tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration`.
They describe that one integration test, including its nested CLI and replay
processes, not the complete test suite. The separately recorded full-suite
pytest summary was `437 passed, 2 skipped in 543.42 s`; no process-tree RSS for
that full-suite invocation was captured. The lifecycle test itself reported
`44.9999061 s` in its JSON measurement. The earlier table heading incorrectly
called the outer single-test sample “Full pytest”; this correction preserves
the observed measurements and separates their scopes.

The same approved Logistic model was executed twice through generated
`training.py`, with only cleaning and feature engineering removed for the
baseline arm. Both arms recorded partition identity
`2cd667d9e4ba02fffd356f4433bb4dff0828cec70d41723d837a674e2cab249a`, 3,000
training rows, and 1,000 validation rows.

| Validation metric | Baseline | Engineered | Engineered minus baseline |
|---|---:|---:|---:|
| ROC-AUC (primary) | 0.8632310763187475 | 0.8632310763187475 | 0.0 |
| Average precision | 0.8654772430028587 | 0.8654772430028587 | 0.0 |
| Log loss | 0.45796123147010803 | 0.45789557695388794 | -0.00006565451622009 |
| F1 | 0.7914818101153505 | 0.7914818101153505 | 0.0 |

| Arm | Generated run wall | Model fit | Validation prediction | Peak process-tree RSS | Features | Package bytes |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2.7896538 s | 0.0043170 s | 0.0152892 s | 172.59375 MiB | 3 | 120,607 |
| Engineered | 3.0321982 s | 0.0034615 s | 0.0189646 s | 179.01171875 MiB | 1 | 203,757 |

The primary validation ROC-AUC difference was zero on this fixture. The small
log-loss difference is a measured point difference, not a significance result.
No test metrics were evaluated. This 5K functional benchmark does not exercise
high-cardinality expansion, sparse export pressure, duplicate contamination,
all cleaning policies, or large-scale behavior. The sparse export path
assembles a capped CSR matrix in memory; it is not a streaming benchmark.

#### M3 Part 5.1 clean-tree lifecycle rerun (2026-10-14)

After committing the Part 5.1 source/tests/docs, the established lifecycle
pytest case was rerun on clean commit
`82e995f6d4db24bbccfa03831b80a85ce216c6a5` (`dirty=false`). Environment:
Windows 11 build `10.0.26300`, Python `3.12.10`, total RAM 8,301,043,712 B,
one thread, 2 GB configured budget. The existing deterministic fixture had
5,000 rows. Available RAM immediately before the test was 2,104,483,840 B;
swap used was 762,249,216 B before and 759,672,832 B after.

| Measurement | Result |
|---|---:|
| Command | `pytest -s -q tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration` |
| Pytest result | 1 passed in 48.02 s |
| Test-reported workflow wall time | 43.4287458 s |
| Outer process-tree wall time | 49.6563369 s |
| Outer process-tree peak RSS | 489,984,000 B |
| Cleaning/feature fit time | included in generated test; feature fit 0.0359631 s |
| Feature transform time | 0.0073762 s |
| Training / isolated training replay | 2.9210000 / 2.7613600 s |
| Isolated search replay | 13.5140436 s; 2 rounds; Logistic winner |
| Export time / bytes | 0.2240209 s / 58,426 B |
| Package bytes / report bytes | 803,680 / 293,689 B |
| Feature width / selected width | 3 / 1 |
| Manifest / metric replay | valid / identical |

The ignored measurement is `benchmarks/results/audit/m3-part5.1-lifecycle.json`.
It samples the lifecycle pytest command's descendant process RSS every 0.1 s;
it is not the full-suite RSS. The command does not incorporate the new
contamination CLI into the 5K lifecycle; contamination and export fault paths
are independently tested in focused fixtures. This measurement is a clean
functional smoke run, not an end-to-end adversarial or scale benchmark.

The final full test suite was run after the final source change (before the
documentation-only benchmark record): `453 passed, 2 skipped, 1 warning in
521.96 s`. No full-suite process-tree RSS was captured. The warning is the
existing sklearn single-label confusion-matrix warning described above.

### M3 Part 5.2 adversarial lifecycle (2026-10-14)

This is a clean-tree functional measurement, not a scale claim. It ran on
commit `26b44e698fdd3075b018b2d6327427c0081c38d4` with `dirty=false` before and
after. Environment: Windows 11 Home build `10.0.26300`, Python `3.12.10`,
8,301,043,712 bytes physical RAM, 2 GB configured Glassbox budget, one thread.
The 5,000-row fixture used seed 512, dataset fingerprint
`6f38aef9b80ce343f41842b7eaa77ddff28faf8699480eb4cd30c652c85c746f`, and
partition identity
`4f6aaf1bacbbdde3678eb72a025900d6666964a97c726dae25d1a98e0805837d`.
Available RAM was 1,764,864,000 bytes before and 1,761,902,592 bytes after;
pagefile use was 643 MB before and 642 MB after. These are point samples, not
peak swap measurements.

The exact lifecycle command was
`pytest -s -q tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration`.
It runs the public CLI through registration, EDA, discovery, approval, generated
training/search, package verification, raw prediction, sparse export, partition
audit, utility comparison, reports and isolated replay. Dense Parquet export is
verified in the generated feature-engineering package integration test, as the
package representation is fixed by the approved configuration.

| Measurement | Result |
|---|---:|
| Test result / pytest-reported test duration | 1 passed / 63.23 s |
| Test-internal complete workflow duration | 59.86 s |
| Outer process-tree wall time / peak RSS | 64.97 s / 535.41 MiB |
| Full pytest result / pytest duration | 454 passed, 2 skipped / 558.79 s |
| Full-suite outer process-tree wall / peak RSS | 560.60 s / 1,213.53 MiB |
| Generated training / training replay / search replay | 3.27 / 3.14 / 14.82 s |
| Utility comparison / export | 7.11 / 4.38 s |
| Cleaning fit / train transform | 0.0051 / 0.0222 s |
| Feature fit / transform | 0.0887 / 0.0420 s |
| Package / experiment workspace / export / report | 1,063,025 / 1,895,085 / 92,629 / 575,938 bytes |
| Fitted state / output width / selected width | 34,248 bytes / 18 / 13 |
| Contamination cross-partition duplicate groups | 3 |
| Validation ROC-AUC, baseline / engineered / delta | 0.865471 / 0.866055 / +0.000584 |
| Replay metric identity / manifest verification | identical / passed |

The validation metric difference is one measured point comparison, not a
significance result. Workflow and full-suite process-tree measurements are
reported separately. Peak temporary disk usage was not measured. Forced
termination was tested at the sparse staging-write barrier; disk-full, every
possible publish instruction boundary, Linux, and cloud-scale behavior remain
unverified. Dense and sparse exports are both value/schema checked, but sparse
output is capped assembled CSR, not streaming. This 5K run makes no 1M+ row
performance or production reliability claim.

## M4 Part 1 bounded shards and BatchSource

The clean-tree shard benchmark ran on commit
`c7e39992ba3e7c6e2e1c6265c1f779bfb47adbd2` (`dirty=false`), Windows 11 build
`10.0.26300`, Python `3.12.10`, with a 2 GB configured budget, one thread, and
seed 512. It created a deterministic 10,000-row, six-column Parquet fixture
(dataset fingerprint `e783d107ab8d65207a8783bea353e35e8275eff6847807e7532479cbaf9662da`)
and measured shard writing plus full, projected, repeated and different-sized
scans. Exact command: `.venv\Scripts\python.exe -m
benchmarks.out_of_core_shards --rows 10000`.

| Measurement | Result |
|---|---:|
| Outer process-tree wall / peak RSS | 1.4284 s / 104.09 MiB |
| Shard write / input throughput | 0.1623 s / 0.81 MiB/s |
| Output Parquet bytes / shard count | 163,440 / 5 |
| Manifest bytes | 2,483 |
| Full scan / output throughput | 0.0150 s / 10.42 MiB/s |
| Projected scan (`row_id`, `target`) | 0.0091 s |
| Repeat full scan | 0.0169 s |
| Batch size 16 / 512 full scans | 0.0440 / 0.0119 s |
| Configured row / byte cap | 512 rows / 4 MiB |
| Full/projected/repeated rows observed | 10,000 / 10,000 / 10,000 |

The benchmark script is `benchmarks/out_of_core_shards.py`. It measures a
synthetic Parquet source directly; registration and public CLI behavior are
covered by `tests/unit/test_batch_source.py::test_cli_shard_and_verify_registered_dataset`.
The benchmark reports shard-output throughput, not end-to-end registration
throughput. The configured byte cap is checked after Arrow decodes a batch, so
a very large single variable-width cell can transiently exceed the cap before
the writer rejects it. No 2M-row workload was run; this measurement does not
establish out-of-core training, bounded total RSS, or the M4 exit criterion.

## M4 Part 2 incremental SGD

Clean-tree benchmark provenance: commit
`ea48864cede2a0cec696a9f68cd385e4f8384d03`, `dirty=false`, Windows 11
build `10.0.26300`, Python `3.12.10`, seed 512, 2 GB configured budget, one
thread. Exact command: `.venv\Scripts\python.exe -m
benchmarks.out_of_core_sgd --rows 10000`. The public workflow registered each
synthetic dataset, approved and ran an explicit single-SGD plan, verified
manifests, predicted from raw input, and replayed generated training in
isolation. A bounded reference used the same ordered preprocessing/batch
boundaries and `partial_fit` schedule, materializing the 6,000 training and
2,000 validation rows (not test rows). This checks implementation equivalence
to the declared schedule, not equivalence to sklearn `.fit()` or a model-quality
improvement. The explicit OOC plan excludes the in-memory Dummy baseline;
comparison metadata says only the approved candidate was ranked.

| Measurement | Binary classification | Regression |
|---|---:|---:|
| Dataset / train / validation rows | 10,000 / 6,000 / 2,000 | 10,000 / 6,000 / 2,000 |
| Dataset fingerprint | `aa8693840eaf0451af84f6ac70a95cd1e1e254a355a7f0e7e36e5fad353ec12c` | `e00f60250090c183935fb62107399892e63020e090313f25498802fee5a15038` |
| Split identity | `7528f7d470a91ad78bd5cf6b2b7fe38a0ca3f5da3c63e58ae22e0bf2734b4908` | `0c925ef13b1ff006ced90b8cc143c1897dd04c81aa792373cad87b05e8692641` |
| Batch size / epochs / updates | 4,096 / 10 / 20 | 4,096 / 10 / 20 |
| Preprocessing fit / model fit | 0.0102 s / 0.1219 s | 0.0100 s / 0.0676 s |
| Effective processed train rows per fit-second | 492,340 | 887,750 |
| Generated CLI training | 7.0116 s | 6.9975 s |
| Raw package prediction (10K rows) | 2.6611 s | 2.6783 s |
| Isolated generated replay | 2.7293 s | 2.6710 s |
| Package bytes | 326,638 | 324,231 |
| Validation metrics | ROC-AUC 1.0; AP 1.0; log loss 0.06755; accuracy 1.0 | RMSE 0.15343; MAE 0.12151; R² 0.99203 |
| Reference coefficient difference / predictions / metrics | 0 / equal / all differences 0 | 0 / equal / all differences 0 |
| Manifest / fitted-state replay | verified / equal | verified / equal |

The two-task worker workflow took 27.6931 s; outer process-tree wall time was
30.1157 s and peak process-tree RSS was 428.31 MiB. Temporary workspace bytes
were 3,841,386. Classification validation retains score/label vectors within
the preflight estimate for exact threshold tuning and global ROC-AUC/AP;
regression metrics use mergeable accumulators and retain a 1,000-row prediction
sample. Bootstrap intervals are rejected in this mode. These results establish
behavior on the 10K fixture only, not larger-scale capacity, a hard RSS bound,
or the M4 2M-row exit criterion.

## M4 Part 3 LightGBM Sequence (2026-10-14)

Clean-tree provenance: commit
`90fa9b55df1a31fc30defaff4fe3745122df5e98`, `dirty=false`, Windows 11 build
`10.0.26300`, Python `3.12.10`, LightGBM `4.7.0`, seed 512, configured 2 GB,
one thread. Exact command: `.venv\Scripts\python.exe -m
benchmarks.out_of_core_lightgbm --rows 10000`. It ran the public registration,
approved-plan, generated training, package verification, raw package prediction,
isolated generated replay, and in-memory LightGBM reference for separate
binary-classification and regression datasets. Each used 10,000 registered
rows, 6,000 training rows and 2,000 validation rows; test labels were not used.
The in-memory reference was limited to these small partitions and used the
same frozen training-only preprocessor, ordered rows, features, parameters,
seed, and LightGBM Dataset construction settings. The predeclared prediction
tolerance was `rtol=1e-8`, `atol=1e-8`.

| Measurement | Binary classification | Regression |
|---|---:|---:|
| Dataset fingerprint | `afd7dffbed26ecec834f55992d810dc14345cb6a82d115c35857cdb1c1984755` | `ea4567f45901dc099d520843559f5f057e6860d66358dd150079bae36fff5217` |
| Split identity | `cae56e3704606103a1cca3317bb7051d4da5577ae9ea0ca0d4ae6a7919d361ae` | `e8c102ec43baa23f9172f5b57c1a942a64cf4ea22947a5d80914f43a4cb5befb` |
| Shard row-group index initialization | 0.00102 s | 0.00106 s |
| Native Dataset construction | 0.04067 s | 0.04199 s |
| Preprocessing fit / model fit | 0.00724 / 0.06642 s | 0.00596 / 0.06432 s |
| Batched validation prediction | 0.00593 s | 0.01193 s |
| CLI `run` time (includes sharding and publication) | 7.37504 s | 7.48088 s |
| Raw-input package prediction | 2.66510 s | 2.70388 s |
| Isolated generated replay | 2.86001 s | 2.91807 s |
| Validation metrics | ROC-AUC 0.999634; AP 0.999627; log loss 0.027772; accuracy 0.991 | RMSE 0.212670; MAE 0.169781; R² 0.980234 |
| In-memory max prediction absolute difference | 0.0 | 0.0 |
| Combined train + validation Sequence cache peak | 128,000 bytes | 128,000 bytes |
| Package bytes | 713,291 | 657,866 |
| Manifest / replay fitted-state identity | verified / equal | verified / equal |

The combined worker completed in 29.06444 s; outer process-tree wall time was
31.54577 s. Sampled Python process-tree peak RSS was 441.00 MiB. The old
1,720.82 MiB working-set field was a sum of per-process lifetime peaks, not a
concurrent process-tree measurement; corrected measurements are recorded in
the M4 Part 5 section below. Temporary
workspace use was 5,749,499 bytes. Dataset construction and CLI run timings
include LightGBM native allocations; the harness does not separately isolate
manifest verification or package publication from the encompassing `run`
command. Predictions matched the in-memory Dataset path exactly on this
fixture; this is numerical implementation evidence, not statistical
equivalence or a quality claim. The Sequence bounds Python-side shard reads,
not LightGBM's native binned Dataset/histogram memory. The cache column reports
the combined cache peak across the simultaneously live train and validation
Sequence readers. These 10K measurements
do not establish a 2M-row memory cap or the M4 exit criterion.

## M4 Part 4 XGBoost external memory

Clean-tree provenance: commit
`c385f0e5953fca0e74491b47bf04d8dd7aa45d5a`, `dirty=false`, Windows 11 build
`10.0.26300`, Python `3.12.10`, XGBoost `3.1.1`, seed 512, configured 2 GB,
one thread. Exact command:

```text
.venv\Scripts\python.exe -m benchmarks.out_of_core_xgboost --rows 10000
```

It covers separate binary-classification and regression datasets, explicit
approved plans, verified shard construction, generated external-memory
training, package manifest checks, raw-input inference, isolated replay, and a
small ordinary in-memory XGBoost reference using the same training-fitted
preprocessor and ordered rows. Prediction tolerance was fixed before
comparison at `rtol=0.02`, `atol=0.06`, to allow quantile-page construction
differences. Predictions were exactly equal on these fixtures.

| Measurement | Binary classification | Regression |
|---|---:|---:|
| Dataset fingerprint | `f4edb25dea4b6e59687f774ef693bb6704c45bc6a1921e13071b9e83e55a2fe7` | `d8b43387e9f1058cbc18f31dbf48c817c81d8a3bba48be0fbe97c5c65d3d06c8` |
| Split identity | `03744300207283b1865a607c72e77e8da2187c9bc9022ddfcb89612244eb1626` | `f58c53baaed249bad32cca8c39644e5ebb0e6f0ca8d55488f3f66789e7ff5d25` |
| Rows (total / train / validation) | 10,000 / 6,000 / 2,000 | 10,000 / 6,000 / 2,000 |
| Features / boosting rounds | 2 / 100 | 2 / 100 |
| Preprocessing fit / Dataset construction / model fit | 0.01020 / 0.03222 / 0.34404 s | 0.00840 / 0.02236 / 0.35299 s |
| Batched validation prediction | 0.00760 s | 0.00705 s |
| CLI run (includes shard generation and publication) | 7.81465 s | 7.50872 s |
| Raw-input prediction / isolated replay | 2.69036 / 3.17613 s | 2.63375 / 3.07687 s |
| Validation metrics | ROC-AUC 0.999550; AP 0.999551; log loss 0.028563; accuracy 0.988 | RMSE 0.072154; MAE 0.051836; R² 0.995968 |
| Estimated peak memory / observed cache bytes | 537,563,136 / 81,904 | 537,585,152 / 81,888 |
| Estimated cache bytes / cleanup | 168,000 / passed | 168,000 / passed |
| Package bytes / manifest / replay state | 624,394 / verified / equal | 782,082 / verified / equal |
| In-memory reference max prediction difference | 0.0 | 0.0 |

The two-task worker took 30.03714 s; outer process-tree wall time was 32.68727
s. Sampled process-tree peak RSS was 448.67 MiB. The old 1,738.61 MiB
working-set field was a sum of per-process lifetime peaks, not a concurrent
process-tree measurement; corrected measurements are recorded in the M4 Part 5
section below. Temporary workspace
use peaked at 5,762,324 bytes before cleanup. The estimates cover model/native
workspace and validation buffers but are not hard RSS guarantees. Cache
observations cover the run-scoped XGBoost external-memory cache, not total
experiment scratch. This is a 10K implementation check, not a model-quality,
large-scale, or 2M-row capacity claim.

The final full pytest run was **490 passed, 2 skipped, 2 failed in 860.72 s**.
Both failures were the existing LightGBM generated-workflow cases: the host
reported 1.12–1.13 GiB available where their admission estimate plus headroom
required 1.19 GiB. The two tests passed when rerun alone after host memory
recovered. All three XGBoost-specific tests passed in the full run. Ruff check,
format check, and strict mypy on 13 affected source modules passed.

## M4 Part 5: Memory accounting and lifecycle admission

The prior `peak_rss_mb_os` value was computed by taking each observed PID's
Windows `peak_wset` (its lifetime peak working set) and summing those maxima
after the measured command tree ended. The benchmark worker launches multiple
CLI, replay, and prediction processes sequentially, so those per-process peaks
did not occur at one time. The reported 1,720.82 MiB (LightGBM) and 1,738.61
MiB (XGBoost) values were therefore **not** concurrent aggregate working sets
and are withdrawn as such. The old 448.67 MiB RSS sample remains a valid
sampled concurrent process-tree RSS observation for its own XGBoost run.

The revised harness reports distinct values:

- `peak_rss_mb`: largest sampled sum of live root/descendant RSS at one sample.
- `sampled_peak_process_tree_working_set_mb`: largest sampled sum of live
  Windows working sets at one sample. It is `null` where psutil/OS does not
  expose a complete sample (including POSIX).
- `last_observed_process_tree_rss_mb` and
  `last_observed_process_tree_working_set_mb`: the last complete active-tree
  sample before all observed processes exited; these are not post-exit current
  memory readings.
- `per_process_peak_working_sets` and
  `sum_individual_peak_working_sets_mb`: observed process lifetime peaks and
  their sum, explicitly not a simultaneous footprint.
- `host_available_before_bytes`, `minimum_host_available_bytes`, and
  `host_available_after_bytes`: host-wide available RAM at start, lowest
  sampler observation, and end. They include unrelated host processes and are
  not reserved for Glassbox.
- Estimated operation memory is planner/admission evidence, not measured RSS.
  XGBoost worker results record `resource_estimate_bytes`; the existing
  estimated-headroom check adds 256 MiB (unless a same-process baseline is
  explicitly supplied). The LightGBM estimate uses its recorded
  Sequence/Dataset settings and existing admission formula.

Both process-tree RSS and a concurrent sum of process working sets may count
shared resident pages once per process. Sampling can miss short peaks and does
not observe native allocations between samples. On Windows, psutil's `rss` and
`wset` mapped to the same working-set values in the corrected runs; they are
still named separately because the exposed fields and portability differ.
POSIX does not expose `wset`/`peak_wset` through psutil, so those fields are
intentionally unavailable there. Native GBDT allocations remain subject to the
watchdog and observed process-tree sampler; admission estimates are not hard
memory limits.

### Corrected clean-tree backend measurements

Both commands ran with a clean tracked tree at commit
`77ec0a5a279786ce7e3b8cc19ddf0d697bc5ec2b` (`dirty=false`), Windows 11 build
`10.0.26300`, Python `3.12.10`, seed 512, a configured 2 GiB budget, and one
thread. They used the same 10K classification/regression fixtures and
workflows described in Parts 3 and 4.

| Backend | Outer / worker wall | Estimated peak / required host available | Last active-tree RSS | Peak sampled tree RSS / working set | Sum of individual lifetime working-set peaks | Host available before / minimum / after | Reference prediction difference |
|---|---:|---:|---:|---:|---:|---:|---:|
| LightGBM 4.7.0 Sequence | 39.94 / 36.97 s | 1,006,936,960 / 1,275,372,416 bytes | 220.67 MiB | 441.94 / 441.94 MiB | 1,712.24 MiB | 1,679,921,152 / 1,273,511,936 / 1,641,254,912 bytes | 0.0 |
| XGBoost 3.1.1 external memory | 41.06 / 38.16 s | 537,563,136–537,585,152 / 805,998,592–806,020,608 bytes | 231.05 MiB | 445.41 / 445.41 MiB | 1,739.12 MiB | 1,694,908,416 / 1,283,964,928 / 1,768,988,672 bytes | 0.0 |

The close match between the sampled concurrent field and the old sum in the
XGBoost run is coincidental: the corrected LightGBM run reports a 1.71 GiB
individual-peak sum alongside a 442 MiB concurrent peak. A controlled harness
test also ran two 64 MiB child allocations sequentially: measured concurrent
tree working set was 96.98 MiB while the sum of individual peaks was 177.32
MiB. This directly demonstrates why the prior aggregation was mislabeled.
The corrected benchmark values are for the full nested process lifecycle, not
the training worker alone. The runs' minimum available RAM was sampled while
other host processes were active; it is not the workload's memory use.

The lifecycle preflight failures are resource rejections, not evidence of a
backend regression. In one focused XGBoost run the host had 0.52 GiB available
against approximately 0.75 GiB estimated requirement including the existing
headroom. Earlier LightGBM suite failures similarly observed 1.12–1.13 GiB
against 1.19 GiB required. The LightGBM and XGBoost generated-lifecycle tests
now require planner estimate + the existing 256 MiB admission headroom + a
fixed 256 MiB test-only reserve before starting expensive native work; they do
not change the 2 GiB plan budget, production admission, or watchdog. Real
rejection behavior remains covered independently. The later full suite passed
after host availability recovered.

Full-suite verification after the source change: **495 passed, 2 skipped in
672.52 s**, with two existing sklearn warnings. Focused LightGBM and XGBoost
tests passed, including a separate successful LightGBM generated CLI lifecycle
run after host availability recovered. Ruff check/format and strict mypy on
`src/glassbox/orchestration/runner.py` and `benchmarks/harness.py` passed.

Linux runtime verification was unavailable: this Windows host has only the
stopped `docker-desktop` WSL distribution, and WSL reports that its optional
component is not enabled. Static portability checks keep working-set fields
optional, use `tempfile`, `Path`, `psutil`, and subprocess APIs with POSIX-safe
paths, and avoid Windows-only production branches in the new sampler. The
Ubuntu GitHub Actions workflow exists, but was not run for this task. Linux /
POSIX runtime behavior remains unverified.

## M4 Part 6: resource-aware mode planning

### Planning snapshots

On clean commit `ad5ab3f8b200b8a12b30a0f4480896d027c74046` (`dirty=false`),
Windows 11 build `10.0.26300`, Python `3.12.10`, a deterministic 5,000-row
binary fixture (seed 512, two numeric features), a 2 GiB budget, and one
thread, public `plan --training-mode auto` produced:

| Fixed model | Request / resolution | Estimated peak bytes | Planning host available bytes | Plan command wall | Decision |
|---|---|---:|---:|---:|---|
| Logistic | auto / IN_MEMORY | 376,700,354 | 2,123,804,672 | 0.272 s | in-memory only registered route |
| SGDClassifier | auto / OUT_OF_CORE | 335,715,392 | 2,116,214,784 | 0.231 s | selected trainer only registers OOC |

Both choices include a stable decision identity. The same 5K source fingerprint
was `962bee101e9b9dd838e22225f435e63d47b87a12f825972acf4350ac55775205`.
The host availability values are volatile planning snapshots, not reservations.
This measurement demonstrates the registered capability preference and
single-mode case; deterministic constrained-resource auto resolution is
covered with injected unit snapshots rather than host memory pressure.

### Generated auto-mode lifecycle

The clean-tree command
`python -m pytest tests/integration/test_training_mode_cli.py tests/integration/test_out_of_core_sgd_cli.py -q`
completed **4 passed in 36.54 s**. The outer process-tree measurement was
38.20 s and sampled peak RSS/Windows working set was 428.70 MiB. Host available
RAM was 2,291,429,376 bytes before, 1,973,321,728 minimum sampled, and
2,389,467,136 after. The tests planned, approved, and executed automatic
in-memory Logistic and LightGBM choices and an automatic out-of-core SGD
choice, then checked generated package/config identities and manifest status;
the fourth test rejects conflicting legacy/new flags. This is an integration
test measurement, not a standalone model-quality benchmark.

### Generated out-of-core package/replay lifecycle

The existing clean-tree 10K SGD benchmark was rerun on the same commit with
seed 512, 2 GiB, one thread, classification and regression. The public plan
path resolves the SGD-only backend to OOC; the Part 6 CLI integration above
separately verifies the `auto` request. The benchmark's two-task outer wall was
35.14 s, worker wall 32.24 s, and sampled concurrent process-tree RSS was
425.63 MiB (Windows working-set sample also 425.63 MiB). It verified package
manifests, raw prediction, isolated generated replay, and an ordered
`partial_fit` reference. Prediction, coefficient, and validation metric
differences were zero. Each task used 6,000 training and 2,000 validation rows
from a 10,000-row fixture; each used 4,096-row batches and 10 epochs/20
updates. Package sizes were 390,652 bytes (classification) and 388,211 bytes
(regression). The classification validation ROC-AUC/AP were 1.0/1.0 and
log-loss 0.06755; regression RMSE was 0.15343 and R² 0.99203. These are fixture
results, not generalization claims.

Planning-time estimates and observed RSS are different quantities. The mode
planner compares existing backend estimates with the configured 70% budget
limit and planning-time host/scratch snapshots; runtime admission checks again
without changing the approved mode. LightGBM/XGBoost native allocations are
not hard-bounded by these estimates. This work does not establish the M4
2-million-row exit criterion, Linux/POSIX behavior, or out-of-core search.

The full suite after the final source change passed **508 tests, 2 skipped, 2
existing warnings in 734.74 s**. Repository Ruff check/format and strict mypy
on 14 affected source modules passed. The initial direct `pytest.exe -q`
entry-point invocation failed collection because the repository root was not
on `sys.path`; the authoritative full run used
`.venv\Scripts\python.exe -m pytest -q` and passed.

### M4 Part 7 — clean-tree out-of-core search (2026-10-15)

Measured on Windows 11, Python 3.12.10, commit
`866fe8da152c68cc88761e745bb6675d80375729` (`dirty=false`). Each backend used
the public approved CLI workflow on the deterministic seed-512 5K-row binary
fixture, 2 GiB configured memory, one thread, 10-minute wall cap, two fixed
candidates, and two successive-halving rungs. The split supplied 3,000 train,
1,000 validation, and 1,000 test rows. There were three search model fits per
backend: two candidates at rung 0 and one promoted candidate at rung 1.
Promotions retrained from scratch. Rung budgets were SGD 1/10 epochs and
LightGBM/XGBoost 5/100 boosting rounds. Each measured lifecycle included
registration, plan/validation/approval, generated search, final packaging,
raw-input prediction, isolated replay, and sequential generated-reference
fits. Replay and reference checks passed; trial failures were zero.

| Backend | Lifecycle wall (s) | Search wall (s) | Peak sampled concurrent process-tree RSS (MiB) | Winner | Validation ROC-AUC | Package bytes | Scratch/cache peak bytes |
|---|---:|---:|---:|---|---:|---:|---:|
| SGD classifier | 48.17 | 11.80 | 456.09 | `t01` | 0.952863 | 940,669 | 0 (no native disk cache) |
| LightGBM | 48.27 | 11.27 | 459.34 | `t02` | 0.946199 | 1,293,453 | 32,000 (Sequence in-memory cache) |
| XGBoost | 47.87 | 11.22 | 466.81 | `t02` | 0.948723 | 1,147,186 | 32,568 (external-memory cache) |

The RSS column is the sampled process-tree peak for the entire public test
lifecycle (including the sequential reference and replay runs), not a sum of
individual process lifetime maxima. XGBoost's per-trial cache was observed and
cleaned; LightGBM's figure is its bounded Sequence cache, not native Dataset
storage. Native LightGBM/XGBoost memory remains an estimate guarded by the
watchdog, not a hard cap. These 5K measurements do not establish Linux/POSIX
behavior or the M4 2M-row exit criterion.

The full repository suite for this commit passed **525 tests, 2 skipped,
2 existing warnings in 979.42 s**. Ruff check/format and strict mypy on eight
affected modules passed. The three backend/task-independent candidate flows
are supplemented by six public CLI integration cases covering both binary
classification and regression for SGD, LightGBM, and XGBoost.

### M4 Part 8 — final acceptance (2026-10-15)

The frozen benchmark contract is
[`m4-acceptance-v1.json`](../benchmarks/specs/m4-acceptance-v1.json). The
acceptance entry point is explicitly opted in with `--confirm-2m`; it rejects
any row count, seed, memory budget, or thread count that differs from v1. The
Windows command was:

```powershell
python benchmarks/m4_acceptance.py --rows 2000000 --memory-gb 2 --threads 1 `
  --seed 512 --output-dir C:\benchmark-output `
  --scratch-dir C:\benchmark-scratch --confirm-2m
```

Use fresh output and scratch directories outside the repository. To resume a
previously generated source, pass `--resume`; the harness verifies its exact
row count, seed metadata, and SHA-256 before reuse.

The Windows 11/Python 3.12.10 run used clean benchmark commit
`29d9fe173b2df473177df47da9c8b86d9d7a913a` and a deterministic seed-512
2,000,000-row Parquet dataset.

The six columns were `row_id:int64`, three nullable `float32` numerical
signals, `member_flag:bool`, and `target:int8`. The generator wrote bounded
50,000-row Arrow batches with Zstandard compression. It completed in 1.846 s
(2.455 s outer measured process operation), produced 36,894,596 bytes, and had
108.82 MiB sampled process-tree RSS. SHA-256 was
`c9c85c4d23f9983e50222734f0c10c7ceb129d1520b3a48fef7022c60792ecd1`; registered
dataset identity was
`1c388c109780e9ec5b1dbe0a248e8eb84e3c91e753ce0256920b3e8433629b12`.
The positive target count was 1,058,083. Missing counts were 200,006,
298,901, and 159,827. The source and metadata remain outside Git.

The public `ingest` → explicit OOC `plan` → `plan-validate` → `plan-approve` →
`run --plan` lifecycle executed the generated package `training.py`. The
approved binary `SGDClassifier(loss="log_loss")` used seed 512, 10 ordered
epochs, 4,096-row batches, one thread, no shuffle, alpha 0.0001, and L2
penalty. Glassbox formed 1.2M/400K/400K train/validation/test partitions.
Training-only preprocessing fitted means/scales and three missingness
indicators, then remained frozen for validation. Partition manifests and
identities were verified; row IDs covered the source exactly once and target
alignment was checked. Test labels were not used for model or metric selection.

| Measurement | Result |
|---|---:|
| Configured memory / threads | 2 GiB / 1 |
| Planning OOC estimate | 352,003,072 bytes (estimate, not observed peak) |
| Planning available RAM / scratch | 1,573,392,384 / 99,500,158,976 bytes |
| Generated training command | 37.274 s |
| Actual model fit / preprocessing / validation | 18.251 / 0.662 / 1.144 s |
| Full lifecycle wall | 88.619 s |
| Peak sampled concurrent process-tree RSS | 536.30 MiB (562,356,224 bytes) |
| Peak sampled concurrent Windows working set | 536.30 MiB |
| Sum of process lifetime working-set peaks | 1,419.79 MiB (diagnostic; not concurrent) |
| Minimum available host RAM during lifecycle | 1,417,461,760 bytes |
| Sampled scratch peak, 250 ms interval | 161,447,740 bytes |
| Verified shard count / bytes | 20 / 35,276,821 |
| Package bytes | 300,388 |

The 88.619 s lifecycle starts with a previously generated source. The source
generation stage was measured separately at 2.455 s outer wall (1.846 s
generator worker time), then reused only after row-count and SHA-256 checks.
No single uninterrupted generation-through-replay wall time was observed, so
these stage measurements are reported separately rather than summed as an
observed total.

The existing 85% process-tree watchdog threshold for 2 GiB is 1,825,361,100
bytes. The observed concurrent RSS was below it, and no watchdog termination
occurred. The watchdog is not an OS-enforced memory cap; the measurement is
observed acceptance evidence, not a hard memory guarantee.

Validation ROC-AUC was 0.7881286698484499, average precision 0.7659846033456795,
and log loss 0.5528912010995628. Raw-input prediction emitted 2,000,000 rows;
manifest verification and isolated replay passed, with replay metrics equal to
the package metrics.

The in-memory reference materialized the exact 1.2M training and 400K
validation rows. It used the same frozen training preprocessor, feature order,
per-shard batch boundaries, order, sklearn SGD implementation, seed, and
`partial_fit` update schedule. Available memory before materialization was
1,702,789,120 bytes (above the predeclared 1 GiB reference floor). Maximum
coefficient, intercept, prediction, and probability differences were all
zero. ROC-AUC, AP, and other validation metric differences were zero; log-loss
differed by `2.220446049250313e-16`. Predeclared tolerances were `1e-10`
absolute for model values/predictions and `1e-12` absolute plus `1e-10`
relative for metrics. No tolerance was changed after results were observed.

The original 2M-row M4 exit criterion is passed for the documented Windows
SGD configuration. This result does not establish 2M-row capacity for
LightGBM/XGBoost. The user reports that the focused Ubuntu/Python 3.12 job
passed (run `38716262384`, job `116359572214`); the job's run-specific commit,
Ubuntu image, and test count could not be independently retrieved. The
[acceptance audit](audits/m4-final-acceptance.md) records its verified scope,
evidence provenance, plan and partition identities, metric differences, and
limitations. M4 is Done for the documented scope; no general 2M guarantee is
claimed for LightGBM/XGBoost.

## F1-C local workflow measurements (2026-10-20)

The acceptance workflow used Windows build 26300, CPython 3.12.10, SQLite,
one worker thread, and the unchanged 2 GiB configured budget. The three
task-smoke datasets each had 80 source rows and 16 held-out rows. The separate
underperforming binary dataset had 4,000 source rows and 800 held-out rows.
These fixtures exercise API, worker, artifact, and UI integration; they are
not representative-scale service benchmarks.

| Task | Training wall | Training sampled peak RSS | F1-B wall | F1-B sampled peak RSS | Persisted report bytes |
|---|---:|---:|---:|---:|---:|
| Binary | 17.194 s | 415.1 MiB | 4.021 s | 185.9 MiB | 9,471 |
| Multiclass | 17.143 s | 415.1 MiB | 4.212 s | 185.1 MiB | 5,425 |
| Regression | 17.001 s | 414.4 MiB | 4.371 s | 185.3 MiB | 12,861 |
| Underperforming binary | 18.279 s | 418.2 MiB | 4.213 s | 186.8 MiB | 13,423 bytes |

The underperforming package's complete 800-row prediction Parquet was 73,937
bytes. Its independently measured held-out signal band `40 ≤ signal < 50` had
47 errors in 86 rows (54.65%); the 714-row complement had zero errors. The
verified report's adjacent quantile band had 43/80 errors (53.75%) versus
4/720 (0.56%), with interval `[0.4290, 0.6425]`. It remains labeled
`exploratory_low_expected_count` because of the multiple-comparison expected
count guard.

Cold report GETs from the live HTTP/browser acceptance were 106.3 ms (binary),
108.8 ms (multiclass), 114.8 ms (regression), and 103.1 ms (underperforming).
Report reads did not enqueue analyses or change training jobs. The four-view
responsive browser run passed at 375, 768, 1280, and 1536 px per scenario.
Browser first-render time, plan/EDA substage durations, report publication time
separate from worker duration, cached-read latency, and concurrent API request
timing were not separately measured. Exact job and artifact identities are in
[testing.md](testing.md).

No 20,000-row F1-C API/worker benchmark was run. The existing 20K F1-B analysis
benchmark above is an engine measurement and does not establish service
throughput, browser latency, PostgreSQL performance, or concurrent-job safety.
Docker/WSL/PostgreSQL 16 and hosted workflow access were unavailable. These
measurements support local functional acceptance only.

## F1-D paired comparison baseline (2026-10-21)

The only real paired comparison run so far used two approved generated
LogisticRegression jobs with 800 exactly aligned validation rows. Both models
and prediction artifacts were byte-identical, so this is a deterministic
zero-delta control, not a model-improvement benchmark.

| Measurement | Result |
|---|---:|
| SQLite comparison worker wall time | 3.836 s |
| Worker sampled peak RSS | 192.836 MiB |
| Aligned held-out rows | 800 |
| Canonical comparison report | 113,205 bytes |
| Paired row index | 662,143 bytes |
| Report endpoint response | 113,892 bytes; 5-read median 588.48 ms |
| 25-row endpoint response | 20,736 bytes; 5-read median 601.46 ms |
| Segment endpoint response | 1,419 bytes; 5-read median 577.32 ms |

The worker time includes evidence verification, bounded row alignment, paired
analysis, F1-B segment membership, and atomic publication; it is not a
comparison-kernel-only measurement. The API read samples include repeated
integrity/provenance checks and local HTTP overhead. No 20K paired workload or
1M comparison was measured, and the 20K F1-A export/F1-B analysis result above
does not imply pair-comparison capacity. The two model and prediction hashes
were identical; both accuracy values were 0.94125 with zero delta and zero
discordant correctness transitions. This establishes stable identity and
replay for one binary pair only. Real generated multiclass and regression
pairs, meaningful changed predictions, concurrent API read latency, and
PostgreSQL performance remain unmeasured. See the exact evidence identities and
browser screenshots in [`testing.md`](testing.md#f1-d-verified-model-comparison-2026-10-21).

### F1-D current-source API and browser follow-up (2026-10-21)

The revised global run-list API and per-run evidence resolution were exercised
through local SQLite Uvicorn, Vite, and system Chrome. Durable worker job
`7dc0f44d071644ad820a91f76a527ca9` compared the same 800-row binary pair as the
baseline above, but did not attach optional F1-B segment reports. The resulting
report hash therefore differs from the segment-enabled comparison; no new
training was run.

| Measurement | Result |
|---|---:|
| Worker wall time | 4.718 s |
| Worker sampled peak RSS | 190.266 MiB |
| Aligned held-out rows | 800 |
| Canonical report hash | `2be18f70a73a2fded89ee8e53820adf6a5d4519b63df6e8dc73dd43f28cf26e6` |
| Report file | 108,873 bytes; SHA-256 `22727304bbe31406d0008e9107338db683f4e2d42b46e543c2c9e1de95e1b07c` |
| Paired row index | 656,863 bytes; SHA-256 `9f2b86d429a16db50f12b46518c0fa34e3bb95e3e7a3099c4d6f2b46336f8add` |
| Five direct API GETs | 0.950 s combined in the browser harness |
| Page selection, report rendering, and four screenshots | 7.225 s |
| Row page | 25 rows |

The API interval includes the global run list, two evidence-option calls,
comparison history, and report retrieval. It is an end-to-end local harness
measurement, not per-route latency. The browser interval starts after those
API reads and covers page navigation, run selection, report rendering, and
four screenshots; it is not a browser first-paint measurement. Chrome rendered
the verified report at 375/768/1280/1536 px after responsive transitions
settled, with no document or body overflow and no console, page, or unexpected
request errors. This remains an 800-row identity-control result, not a
performance claim: no distinct cross-experiment pair, changed-model pattern,
20K comparison, or million-row comparison was measured.

The subsequent current-source UI submission flow reused a stable idempotency
key and produced durable job `88e6597d244a4aa78826cf3bf4f90e16`:

| Measurement | Result |
|---|---:|
| Worker wall time | 4.752 s |
| Worker sampled peak RSS | 192.637 MiB |
| Report file | 113,205 bytes; SHA-256 `e331dce03a9506650edcf1b4b0bd86b57b5e9e7f98f0144c945914bd8421dcee` |
| Paired row index | 662,143 bytes; SHA-256 `c9f7eaa039deac33d1eb507b0e73011d1478f0427b5f6b769dfd56ee0c14eab5` |
| Canonical report hash | `72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090` |
| Aligned rows / displayed segment rows | 800 / 25 |
| Browser viewports | 375, 768, 1280, and 1536 px; no horizontal overflow |

The UI request returned 202, the worker reached `SUCCEEDED`, and report
retrieval and segment-filtered row retrieval completed. The browser refreshed
the page without resubmitting a comparison and confirmed the training-job count
remained two. These are local SQLite/small-fixture observations, not scale
guarantees. Screenshots and machine-readable browser results are recorded in
[`testing.md`](testing.md#f1-d-verified-model-comparison-2026-10-21).

### F1-D7 resource preflight (2026-10-21)

Before creating additional generated-training runs, the host reported
674,070,528 bytes available of 8,301,043,712 total (91.9% used). This is below
the existing 1,342,177,280-byte generated-training test precondition and the
2 GiB configured resource budget. Training was not started and the admission
guard was not modified. There is no new distinct-model or paired-20K timing,
RSS, artifact-size, or hash measurement. This preflight is a blocker record,
not a benchmark result; see [`testing.md`](testing.md#f1-d-verified-model-comparison-2026-10-21).

### F1-D generated varied-model comparison (2026-10-21)

On the Linux cloud environment, the comparison engine consumed real verified
F1-A evidence from separate generated LogisticRegression and RandomForest
experiments. The 20,000-row binary pair had distinct model and prediction
digests and used exact held-out row-ID alignment. End-to-end engine analysis
including evidence verification and row-index publication took 2.951 s at a
sampled process peak of 398.266 MiB; the row index was 15,888,225 bytes.
Canonical report SHA-256:
`424eb0ec891854e233e14f4692cc8fb201a8ab78faf2dfc92b2013bef57efd27`;
serialized report file SHA-256:
`55198a918d5229fd1a50770e514e55eafe87a772fc21e3963a94c80087ffc482`;
alignment SHA-256:
`f4c11997ba3abccbd0482e8b3ab59a5bb6b29041127382814f17c3e97f0381ff`.

| Task | Aligned rows | Engine wall time | Sampled peak RSS | Canonical report SHA-256 |
|---|---:|---:|---:|---|
| Binary classification | 20,000 | 2.951 s | 398.266 MiB | `424eb0ec891854e233e14f4692cc8fb201a8ab78faf2dfc92b2013bef57efd27` |
| Multiclass classification | 96 | 0.066 s | 294.250 MiB | `b4d4ba3f0203225d127bc331df850ced51bc7bea6912e45ab59a5d355799149a` |
| Regression | 96 | 0.176 s | 296.531 MiB | `762146db5fd86ffa5eb58eb968298ec6d7286bf4eb22d21cebdab18649e612d7` |

This measures the direct comparison engine, not durable job/API or browser
latency. The process-RSS value includes its resident Python and ML stack; it is
not incremental analysis memory. The 20K result does not establish 1M-row
capacity, service throughput, concurrent-load behavior, or PostgreSQL
performance. There is no 1M-row run. Exact model, prediction, report, and
segment evidence is listed in [`testing.md`](testing.md#f1-d-generated-varied-model-follow-up-2026-10-21).

### F1-D8 durable API and browser varied-model acceptance (2026-10-21)

Three SQLite durable worker comparisons consumed real generated Logistic and
RandomForest model packages. The binary pair aligned 20,000 rows; multiclass
and regression each aligned 96. API output matched an independent engine run
on the same API-owned F1-A packages and manifests. See `docs/testing.md` for
training/comparison job IDs, report/alignment hashes, model/evidence digests,
transition counts, and persisted report/index file checksums. The 20K binary
accuracy delta reconciles from paired correctness transitions:
`(6,177 - 767) / 20,000 = +0.2705`.

Browser acceptance loaded all three persisted reports from Chrome through
Vite and Uvicorn. It verified their metric values, row filters, provenance, and
refresh without resubmission; binary also opened an F1-B-discovered segment
with 4,000 matching aligned rows. No report-read latency or comparison-worker
wall/RSS was collected in this acceptance harness, so the direct-engine
measurements above remain the only performance measurements for the 20K
comparison. The 15,888,225-byte binary row index and serialized report/index
hashes are evidence sizes, not throughput claims. The binary page had no
horizontal overflow at 375/768/1280/1536 px. Multiclass/regression segment data
was unsupported in those reports because no F1-B discovery report was
attached. No 1M-row capability, PostgreSQL performance, or hosted CI result is
claimed.

### F1-E SQLite API/worker and 20K report read (2026-10-21)

The advisor consumed the real varied-model F1-D binary report aligned to
20,000 rows, its verified F1-A packages, and F1-B failure report. No model
training ran as part of advice generation. The current-code durable worker
completed in 14.795 seconds with 250.59 MiB sampled peak process RSS, produced
nine recommendations, and atomically published a 38,427-byte report. Five
cached API reads measured 632–794 ms (699 ms median) and returned 38,900 bytes
including the API result envelope. Canonical advice SHA-256 is
`29d9c7e2ce4fb00438e6ac010b84c6e0fc333c7619aba058dba2df428ba3e397`; published
file SHA-256 is
`3456ba87231c733a2ffd3650b2997f6ee7581f80f61da3061b8439a171c28419`.

| Task | Advice worker time | Sampled peak RSS | Recommendations | Report bytes | Cached API read median |
|---|---:|---:|---:|---:|---:|
| Binary, 20,000 aligned rows | 14.795 s | 250.59 MiB | 9 | 38,427 | 699 ms |
| Multiclass, 96 aligned rows | 4.494 s | 223.12 MiB | 2 | 8,763 | 310 ms |
| Regression, 96 aligned rows | 3.667 s | 223.45 MiB | 0 | 2,703 | 306 ms |

A second regression configuration lowered advisor support to 10 while the
verified F1-B cohorts remained explicitly `insufficient_support`; the advisor
correctly returned zero recommendations. Its worker took 3.101 s at 223.15
MiB sampled RSS and published another 2,703-byte report. The source findings
had only 19–20 rows each. This case is an admission check, not evidence of a
supported regression-cohort improvement hypothesis.

Five API reads were collected per task. One browser run measured 3.280 s from
selecting the Improve tab until the first persisted recommendation row
rendered. This includes client query/fetch and browser scheduling, not an
isolated React render duration. These service measurements include the
resident application/ML process and do not establish incremental memory,
production throughput, 1M-row capacity, concurrent-load performance, or
PostgreSQL behavior. The binary concurrent same-key request returned one
logical durable job. See exact evidence and browser records in
[`testing.md`](testing.md#f1-e-evidence-grounded-model-improvement-advisor-2026-10-21).

### F1-E2 supported regression-advice path (2026-10-21)

This is a separate deterministic 8,000-row generated-training case, not an
extrapolation from the 20K binary advisor benchmark.

| Stage | Rows | Findings/cohorts | Time | Sampled peak RSS | Artifact size |
|---|---:|---:|---:|---:|---:|
| Generated Ridge training | 8,000 total / 1,600 validation | — | 16.454 s | 519.36 MiB | package is hash-bound; size not separately recorded |
| F1-B regression analysis | 1,600 validation | 4 findings; 2 eligible-signal findings statistically supported | 4.668 s | 232.83 MiB | 18,878-byte report |
| F1-E worker | 1,600 validation | 4 recommendations | 4.728 s | 235.22 MiB | 17,615-byte report |
| F1-E rule generation, direct repeat | 1,600 validation | 4 recommendations | 4.0–5.1 ms each | incremental peak not isolated | same canonical hash |
| Cached API report reads | 1,600 validation | 4 recommendations | 203.2 ms median of 5 (392.2 ms first) | service process not isolated | 18,088-byte response |

The eligible upper-signal cohort had 320 rows (MAE 10.3445, residual
`predicted - actual` mean -9.5044) against 1,280 complement rows (MAE 5.3601,
residual mean +2.7386). Its F1-B MAE difference was 4.9844 with 95% interval
[4.7316, 5.2372]. The UI loaded this persisted report in Chromium without
resubmission and rendered at 375/768/1280/1536 px with no overflow. Exact
artifact digests and browser evidence are listed in `docs/testing.md`.
No 20K or million-row capability, PostgreSQL latency, or production throughput
is inferred from this fixture.

### F1-R broad validation and PostgreSQL 16 (2026-10-21)

These are validation runtimes, not model-comparison throughput benchmarks.
Resource-heavy generated-training tests ran serially under `docker-init -s`.

| Measurement | Result |
|---|---:|
| Broad Python unit suite | 1,268.51 s; 816 passed, 2 skipped, 1 failed |
| Broad Python integration suite | 1,647.10 s; 40 passed, 0 failed |
| PostgreSQL job/metadata/leakage tests (included in integration total) | 52.71 s; 13 passed, 0 failed |
| Positive regression advice API/worker with PostgreSQL metadata and queue | 168.96 s; 1 passed |
| PostgreSQL isolated test-container RSS/artifact size | Not measured |

The sole broad-suite failure was the existing 20K EDA golden fixture's
serialized Parquet dataset hash. Under PyArrow 26.0.0, the observed hash was
`c78c78ad24c908afa4a38104d695f71715e5d665db1695feff25914a4ee86ffb`; the
fixture stores `7171a25eda47c956a336f4bab8b246297cde675275254cb0eb948ee149dd7d46`.
The analysis values matched. The exact golden test passed under the repository's
CI-pinned PyArrow 25.0.1 (21.07 s); the full unit suite under that version was
interrupted and is unverified. No fixture was changed. No new F1-D comparison
throughput, memory, or PostgreSQL row-query benchmark was measured. The full
PostgreSQL release gate remains incomplete because a real F1-D comparison job
was not exercised on PostgreSQL.

## Real-world ML v1.0 benchmark (2026-10-22)

The UCI Adult Income, Bike Sharing, Bank Marketing, and Covertype datasets were
run through one Glassbox approved LogisticRegression candidate (Ridge for
regression), a constant `Dummy` baseline, and a standard scikit-learn pipeline
using identical recorded train/validation/test row assignments. The report
includes test metrics, wall time, sampled process-tree RSS, leakage-screening
results, target timing/exclusions, and stage failures. Bank `duration` and Bike
Sharing target-derived `casual`/`registered` counts are excluded; Bike splits
are temporal. All four recorded runs passed. This is single-run, one-host
evidence up to 581,012 rows; it does not establish 1M/2M real-data performance
or sustained throughput. See the [report](audits/real-world-ml-benchmarks-v1.0.md)
and adjacent raw [JSON record](audits/real-world-ml-benchmarks-v1.0.json).
