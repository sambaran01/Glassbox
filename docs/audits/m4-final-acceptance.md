# M4 final acceptance audit

**Audit date:** 2026-10-15  
**Acceptance specification:** [`benchmarks/specs/m4-acceptance-v1.json`](../../benchmarks/specs/m4-acceptance-v1.json) (`glassbox.m4_acceptance.v1`, revision 1)  
**Benchmark code commit:** `29d9fe173b2df473177df47da9c8b86d9d7a913a` (clean tree)  
**Benchmark evidence clarification commit:** `0bbc6968a65cb9708b4f26f17caf8365e13639dd` (documents separately measured source generation and workflow timing)
**Dataset generator commit:** `289d0af126f465f680d140e1b05f1480f62749e0` (clean tree)  
The audit and documentation changes are committed after the measured benchmark commit; see the final Git log for the report commit.

## Verdict

| Area | Result | Evidence |
|---|---|---|
| Acceptance harness | Implemented | Explicit `--confirm-2m`, fixed 2M/seed/budget contract, output/scratch separation, and hash-verified resume in `benchmarks/m4_acceptance.py`. |
| Local acceptance | Passed | Windows 11 / Python 3.12.10 generated, registered, approved, trained, predicted, and replayed the exact 2M-row dataset. |
| Scale criterion | Passed on this measured configuration | 2M OOC SGD completed under the predeclared sampled RSS threshold; the actually in-memory reference matched within frozen tolerances. This is observed watchdog evidence, not an OS-enforced cap. |
| Linux/POSIX runtime | Passed (user-reported Actions result; metadata not independently verified) | Run `38716262384`, job `116359572214`, reported successful in about four minutes. Run URL: [Linux POSIX and out-of-core integration](https://github.com/sambaran01/Glassbox/actions/runs/38716262384/job/116359572214). The current workflow definition covers the POSIX and out-of-core cases listed below; GitHub run metadata was inaccessible from this environment. |
| LightGBM/XGBoost at 2M | Not attempted | M4's large-scale acceptance backend is SGD; these backends remain small-fixture verified only. |
| M4 status | Done | The 2M Windows SGD/reference criterion passed, and the user reports the required Ubuntu/POSIX integration job passed. Run-specific commit, Ubuntu image version, and JUnit count remain independently unverified. |

## Environment

- OS: Windows 11 Home, build `10.0.26300`.
- Python: `3.12.10` (64-bit CPython, AMD64).
- Physical memory: `8,301,043,712` bytes (about 7.73 GiB).
- Available RAM at acceptance lifecycle start: `1,914,277,888` bytes; minimum sampled during that lifecycle: `1,417,461,760` bytes; after: `1,956,175,872` bytes.
- Available scratch disk at the first source-generation preflight: `100,471,881,728` bytes. The acceptance preflight required at least 1 GiB.
- During source generation, host-available RAM was `1,543,892,992` bytes before, `1,469,374,464` bytes minimum sampled, and `1,541,525,504` bytes after.
- Key dependency versions: NumPy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1, PyArrow 25.0.1, LightGBM 4.7.0. SGD was the only acceptance backend.
- Benchmark process ran on clean commit `29d9fe1`; the data was generated on clean commit `289d0af`. Generator semantics and specification were unchanged between those commits. The final run reused the source only after rechecking its exact row count and SHA-256.
- Source generation and the final approved workflow were measured separately: the successful generated lifecycle used `--resume` on the already hash-verified source. Therefore 88.619 s is the workflow wall time after source verification, not a single uninterrupted generation-plus-training measurement. Generation's separate outer process measurement was 2.455 s.
- No WSL2, Docker Desktop, Linux distribution, or operating system was installed.

## Frozen dataset and split

The v1 generator uses `numpy.random.default_rng(SeedSequence([seed, chunk_index]))`, seed `512`, and writes ordered Parquet/Zstandard chunks of 50,000 rows. It draws three standard-normal `float32` features, a Bernoulli(0.3) boolean, independent missing masks, then binary labels from a Bernoulli draw with probability `sigmoid(1.1*a - 0.75*b + 0.45*c + 0.55*member_flag + 0.7*missing_a - 0.5*missing_b)`. Generation retains at most one chunk of latent features at a time.

The six fields are `row_id:int64`, three nullable `float32` signals, `member_flag:bool`, and `target:int8`. The file contained exactly 2,000,000 rows, 1,058,083 positive labels, and missing-value counts of 200,006 / 298,901 / 159,827 (observed shares 10.0003%, 14.9451%, and 7.9914%).

- Source Parquet size: 36,894,596 bytes.
- Source SHA-256: `c9c85c4d23f9983e50222734f0c10c7ceb129d1520b3a48fef7022c60792ecd1`.
- Registered dataset identity: `1c388c109780e9ec5b1dbe0a248e8eb84e3c91e753ce0256920b3e8433629b12`.
- Split: Glassbox registered stratified split, seed `512`, 60/20/20; counts were train 1,200,000, validation 400,000, test 400,000.
- Split identity: `328573b7fba236d982f30785a93dbcdf6c37a385f700797eca142da1f9b2a4fd`.
- Partition identities: train `23c7edd3898e8cfcc6ef97e1932d43aef1da4e48e61be2f7bab934b471be7274`; validation `f1702d14000459cd90e2e5196bb001cd65bdf5be2adfcc65aea7cbbc8846a889`; test `9699d3c3fa50360bdc7ab754d16c046ef0665b0a63e8e2871f66b4817815bf9b`.
- The harness verified contiguous source row IDs, all partition row IDs, disjointness, exhaustive coverage, manifest identities, and target-to-row alignment. Test labels were checked only for integrity alignment and were not used in fitting, model selection, or metric selection.
- Generated shard output contained 20 Parquet files (12 train, 4 validation, 4 test), totaling 35,276,821 bytes.

## Approved execution

The public CLI lifecycle was `glassbox ingest` → `glassbox plan --training-mode out_of_core --model sgd_classifier` → `glassbox plan-validate` → `glassbox plan-approve` → `glassbox run --plan ...`. Glassbox executed the packaged generated `training.py`; the benchmark did not train through a separate handwritten trainer.

- Plan approval identity: `11534e8b018be01e5093d878b0bc5ea3adb0d55296fd1b495bac08bf3f2a6616`.
- Executable plan identity: `c780db6f806f4818f73bc44de6229984865915c35dbe230dbfdb97de274933dd`.
- Generated `training.py` SHA-256: `ba24138fa5fb139c24812c238f80585e99bff37907cd482da69d2c3743916cac`.
- Resolved mode: `OUT_OF_CORE`; model: binary `SGDClassifier(loss="log_loss")`; seed 512; one thread; 10 epochs; 4,096-row source batches; shuffle disabled; 3,000 `partial_fit` updates.
- Learned preprocessing state: fitted only on the 1.2M training rows, mean-imputed and standard-scaled numeric signals, with missing indicators for all three signals. It was frozen before validation transformations.
- Planner estimate: 352,003,072 bytes (planning snapshot: 1,573,392,384 bytes available RAM; 99,500,158,976 bytes scratch available). The backend's planned scratch requirement was 0 bytes; this does not include general experiment/package workspace. The estimate is not a measured peak or a hard memory guarantee.
- The Decision Ledger/mode decision recorded the explicit `out_of_core` request, resolved `OUT_OF_CORE`, estimator identity, estimate, host/disk snapshots, and rejected in-memory alternative.
- The CLI does not expose partition sharding as a separate timer; it is included in the generated run-command wall time. Package publication time is likewise not separately exposed and is included in that command duration.
- Fit timings from generated `run_info.json`: preprocessing fit 0.662 s, model fit 18.251 s, validation 1.144 s, training total 20.961 s. Model fit throughput was about 65,748 training rows/s. Public generated run command wall time was 37.274 s.
- Validation metrics: ROC-AUC 0.7881286698484499; average precision 0.7659846033456795; log loss 0.5528912010995628; accuracy 0.69339; F1 0.7160781917011603.

## Resource measurements

The existing sampler used a 50 ms interval. The measured lifecycle included plan, approval, generated execution, package verification, raw prediction, isolated replay, and reference comparison.

| Measurement | Observed |
|---|---:|
| Configured Glassbox memory budget / time cap | 2 GiB (2,147,483,648 bytes) / 120 minutes |
| Existing SGD admission estimate | 352,003,072 bytes |
| Existing watchdog threshold | 85% of configured budget = 1,825,361,100 bytes |
| Peak sampled concurrent process-tree RSS | 536.30 MiB (562,356,224 bytes) |
| Peak sampled concurrent Windows working set | 536.30 MiB |
| Sum of individual process lifetime working-set peaks | 1,419.79 MiB; diagnostic only, not concurrent memory |
| Minimum host-available RAM during lifecycle | 1,417,461,760 bytes |
| Sampled scratch-tree peak | 161,447,740 bytes, 250 ms sampling interval |
| Dataset generation | 1.846 s; 36,894,596 bytes; 108.82 MiB sampled RSS |
| Whole lifecycle | 88.619 s |
| Package size | 300,388 bytes |

The watchdog is process-tree monitoring and termination, not an OS-enforced memory limit. The measured RSS was below the predeclared threshold, and the generated training child was not killed. This result supports the configured watchdog acceptance condition; it does not establish a hard process memory cap. The individual-lifetime sum must not be compared to the concurrent peak as if they were the same quantity.

Stage wall times: registration 0.626 s; plan 8.284 s; validation 0.138 s; approval 0.167 s; generated training command 37.274 s; raw prediction 6.316 s; isolated replay 25.364 s; in-memory reference 4.949 s. The 250 ms scratch sampler observed a maximum of 161,447,740 bytes.

## Reference comparison

The reference ran on the same 1.2M train and 400K validation shard rows, materialized in memory. It used the package's frozen training-only preprocessing state, exact shard batch boundaries, same sklearn SGD implementation/configuration, same row order, seed, ten epochs, and ordered `partial_fit` updates. It did not read the test partition for fitting or selection. Available host memory immediately before materialization was 1,702,789,120 bytes; the predeclared safety floor was 1 GiB. This was an actual full-scale in-memory reference, not a second shard-streaming run.

Predeclared tolerances: coefficients/intercept absolute `1e-10`; predictions/probabilities absolute `1e-10`; metrics absolute `1e-12` plus relative `1e-10`.

| Comparison | Maximum absolute difference | Result |
|---|---:|---|
| Coefficients | 0 | Pass |
| Intercept | 0 | Pass |
| Validation predictions | 0 | Pass |
| Validation positive probabilities | 0 | Pass |
| ROC-AUC | 0 | Pass |
| Average precision | 0 | Pass |
| Log loss | `2.220446049250313e-16` | Pass |
| Other reported validation metrics | 0 | Pass |

The log-loss implementation used Glassbox's clipped-probability definition. No tolerance was adjusted after observing results.

## Package, inference, replay

The published package passed `verify_manifest`. The manifest file SHA-256 was `439fddbaae9dd9eaf1a41bf9e2fa33644db093c6bc862d5f6c1a39c7fc8866c9`. The generated prediction script produced exactly 2,000,000 rows from raw source input. The isolated replay ran packaged `training.py` against copied verified train/validation shards with `GLASSBOX_HOME` removed; replay metrics exactly matched the package metrics. The replay used the ordinary inherited Windows system environment and did not depend on the coordinator's home. Package size was 300,388 bytes.

## Linux CI

- Workflow/job: `.github/workflows/ci.yml`, `linux-ooc` (“Linux POSIX and out-of-core integration”), `ubuntu-latest`; the workflow pins Python 3.12 and installs `requirements-extras.txt`.
- User-reported result: successful, approximately four minutes; run ID `38716262384`, job ID `116359572214`; [job URL](https://github.com/sambaran01/Glassbox/actions/runs/38716262384/job/116359572214).
- Independently inspected workflow scope: coordinator locking/startup/ownership/recovery (`test_coordinator.py`); process timeout, memory watchdog, and descendant termination (`test_artifacts_runner.py`); verified shard and BatchSource behavior; generated SGD training; LightGBM Sequence, generated training/prediction and Dataset cleanup; XGBoost external-memory/cache lifecycle; and public generated SGD and search CLI integrations, including packaged prediction/replay assertions.
- GitHub run pages/API returned 404 from this environment. The run's commit SHA, resolved Ubuntu image version, JUnit/test count, and raw logs could not be independently verified; none are inferred here. The benchmark code commit remains `29d9fe173b2df473177df47da9c8b86d9d7a913a`; the Actions run's SHA is unknown, so same-commit equivalence is not claimed.

## Verification and remaining status

- Full local suite after the final Python source changes: **527 passed, 2 skipped, 2 existing warnings in 987.85 s**.
- `ruff check .`: passed. `ruff format --check .`: passed (271 files).
- Strict mypy on `src/glassbox/core`, `src/glassbox/engine`, `benchmarks/m4_acceptance.py`, and `benchmarks/out_of_core_sgd.py`: passed (17 source files).
- Focused acceptance-generator tests: 2 passed. The exact focused Ubuntu CI selection passed locally on Windows: 57 passed in 384.89 s; that is not Linux verification. Relative Markdown targets were checked: 212 paths across 53 files resolved.
- Existing full-suite fault coverage includes low-memory/scratch admission, ingest disk-space preflight, watchdog timeout and descendant termination, forced coordinator termination/staging recovery, corrupt shard manifests, and package integrity corruption. This benchmark did not deliberately exhaust host RAM or physical disk. The acceptance generator removes its owned temporary Parquet file on a caught exception; a forced process kill during generation was not separately injected.
- No 2M LightGBM or XGBoost experiment was attempted; the local acceptance spec selects SGD only.
- Full 2M scale criterion: **passed** for the declared Windows/SGD configuration, including full-scale in-memory equivalence, integrity, package, raw-input prediction, and isolated replay.
- M4 milestone: **Done** for the roadmap's documented 2M-row SGD/reference criterion, with Linux/POSIX integration success recorded as user-reported Actions evidence. Broader backend scale behavior remains unverified; no general 2M guarantee is claimed for LightGBM or XGBoost. The watchdog is not an OS-enforced hard cap, and sampled RSS may miss short-lived peaks.
