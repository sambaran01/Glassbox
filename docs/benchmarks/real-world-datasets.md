# Real-world dataset validation

Validation date: 2026-10-16. Environment: Windows 11, Python 3.12, 8 GiB
host, Docker Desktop, PostgreSQL 16, one Glassbox API and one worker, shared
Compose `glassbox-home` volume. The data directory was read-only during this
campaign. No M4 2-million-row benchmark was run.

The service stack exercised the real upload, PostgreSQL queue, worker, existing
Glassbox ingestion/EDA/planning/generated-training/package/prediction paths.
Training was performed only for approved plans. Package checks used the
integrity tier; no integrity check is described as a reproducibility replay.
All timings and process-tree RSS below are measurements returned by worker
results. They are sampled process-tree diagnostics, not OS-enforced limits.
Where an exact measurement was not retained, the table says so.

## Inventory and disposition

There were 12 tabular inputs: nine `.csv`, two Adult files (`.data`, `.test`),
and one CoverType `.data`. No ZIP or Parquet inputs were present. The
`bank-additional` archive folder also contained `.DS_Store`, `.Rhistory`, and
macOS `._*` metadata; these were not dataset inputs. Original source files
were not modified. The three non-CSV data extensions were first uploaded
unchanged and correctly rejected by the supported CSV/Parquet upload contract;
temporary CSV copies were then used for functional tests:

- Adult train: source-schema header added, whitespace trimmed, `?` values
  converted to empty fields.
- Adult test: leading UCI cross-validation comment removed, source-schema
  header added, whitespace trimmed, `?` values converted to empty fields,
  and the UCI trailing `.` removed from income labels.
- CoverType: source column names added to the headerless comma-delimited file.

Bank and Wine CSV inputs were tested in their original semicolon-delimited
form. Glassbox detected those delimiters and ingested them without manual
normalization. Duplicate counts are exact full-row equality counts from the
independent inventory. “Missing” treats Adult `?` markers as missing; Bank's
literal `unknown` category is not missing.

| Source file | Bytes | Rows × columns | Column types | Missing | Duplicate rows | Target and distribution | Disposition |
|---|---:|---:|---|---:|---:|---|---|
| `adult/adult.data` | 3,974,305 | 32,561 × 15 | 6 numeric, 9 categorical | 4,262 cells (0.87%); workclass 1,836, occupation 1,843, native-country 583 | 24 | `income`: 24,720 `<=50K`, 7,841 `>50K` | PASS after documented temporary CSV normalization; trained, integrity checked, and predicted Adult test rows |
| `adult/adult.test` | 2,003,153 | 16,281 × 15 | 6 numeric, 9 categorical | 2,203 cells (0.90%) | 5 | `income`: 12,435 `<=50K`, 3,846 `>50K` | PASS after documented normalization; used as held-out raw prediction input, not training data |
| `bank/bank-full.csv` | 4,610,348 | 45,211 × 17 | 7 numeric, 10 categorical | 0 | 0 | `y`: 39,922 `no`, 5,289 `yes` | PASS; original semicolon CSV, trained, integrity checked, predicted |
| `bank/bank.csv` | 461,474 | 4,521 × 17 | 7 numeric, 10 categorical | 0 | 0 | `y`: 4,000 `no`, 521 `yes` | PASS; original semicolon CSV, trained, integrity checked, predicted |
| `bank-additional/bank-additional/bank-additional-full.csv` | 5,834,924 | 41,188 × 21 | 10 numeric, 11 categorical | 0 | 12 | `y`: 36,548 `no`, 4,640 `yes` | PASS; original semicolon CSV, trained, integrity checked, predicted |
| `bank-additional/bank-additional/bank-additional.csv` | 583,898 | 4,119 × 21 | 10 numeric, 11 categorical | 0 | 0 | `y`: 3,668 `no`, 451 `yes` | PASS; original semicolon CSV, trained, integrity checked, predicted |
| `bike/day.csv` | 57,569 | 731 × 16 | date, 12 numeric, 3 integer-coded categorical | 0 | 0 | `cnt`: regression | PASS; temporal split, trained, integrity checked, predicted |
| `bike/hour.csv` | 1,156,736 | 17,379 × 17 | date, 13 numeric, 3 integer-coded categorical | 0 | 0 | `cnt`: regression | PASS; temporal split, trained, integrity checked, predicted |
| `covtype/covtype.data` | 75,169,317 | 581,012 × 55 | 54 numeric (10 continuous, 44 indicator), 1 integer target | 0 | 0 | `Cover_Type`: 7 classes — 211,840 / 283,301 / 35,754 / 2,747 / 9,493 / 17,367 / 20,510 | PASS on full normalized file; trained in-memory, integrity checked, predicted |
| `iris/iris.csv` | 4,328 | 150 × 6 | 4 numeric, 1 integer, 1 categorical | 0 | 1 | `species`: 3 classes, 50 each; numeric `target` duplicates the label | PASS; numeric duplicate target excluded, trained, integrity checked, predicted |
| `wine/winequality-red.csv` | 84,199 | 1,599 × 12 | 11 numeric, 1 integer target | 0 | 240 | `quality`: 3:10, 4:53, 5:681, 6:638, 7:199, 8:18 | PASS; original quoted-header semicolon CSV, trained, integrity checked, predicted through browser |
| `wine/winequality-white.csv` | 264,426 | 4,898 × 12 | 11 numeric, 1 integer target | 0 | 937 | `quality`: 3:20, 4:163, 5:1,457, 6:2,198, 7:880, 8:175, 9:5 | PASS ingestion/EDA; UNSUPPORTED for current supervised plan because class 9 has only 5 rows (minimum 10). No rows were removed. |

### Source columns

- Adult: `age, workclass, fnlwgt, education, education_num, marital_status,
  occupation, relationship, race, sex, capital_gain, capital_loss,
  hours_per_week, native_country, income`.
- Bank: `age, job, marital, education, default, balance, housing, loan,
  contact, day, month, duration, campaign, pdays, previous, poutcome, y`.
- Bank Additional: `age, job, marital, education, default, housing, loan,
  contact, month, day_of_week, duration, campaign, pdays, previous,
  poutcome, emp.var.rate, cons.price.idx, cons.conf.idx, euribor3m,
  nr.employed, y`.
- Bike day: `instant, dteday, season, yr, mnth, holiday, weekday, workingday,
  weathersit, temp, atemp, hum, windspeed, casual, registered, cnt`.
- Bike hour: the day fields plus `hr` between `mnth` and `holiday`.
- CoverType: `Elevation, Aspect, Slope, Horizontal_Distance_To_Hydrology,
  Vertical_Distance_To_Hydrology, Horizontal_Distance_To_Roadways,
  Hillshade_9am, Hillshade_Noon, Hillshade_3pm,
  Horizontal_Distance_To_Fire_Points`, `Wilderness_Area1`–`4`,
  `Soil_Type1`–`40`, and `Cover_Type`.
- Iris: `sepal_length, sepal_width, petal_length, petal_width, target, species`.
- Wine: `fixed acidity, volatile acidity, citric acid, residual sugar,
  chlorides, free sulfur dioxide, total sulfur dioxide, density, pH,
  sulphates, alcohol, quality`.

## End-to-end results

“Training” reports the generated-script worker run. Integrity verification
checked each package manifest and required artifact hashes. Prediction used
target-free raw rows and the same published package. API/worker tests covered
all records. Wine Red, Bike day, and Bank full were also submitted and
inspected through Chromium and the React UI. API/worker campaign plans selected
the compatible Logistic trainer in in-memory mode, with a 2 GiB configured memory budget,
one thread, and approval-bound time limits of 5–30 minutes. The older
per-dataset plan files did not
persist a separate working-set estimate, so that configured cap is not
presented as an estimate. CoverType is the exception: its approval-bound mode
decision recorded an 810,796,037-byte in-memory peak estimate. Measured RSS is
reported separately below.

For every ingested source, registered row/column counts and inferred schema
were compared with the independent inventory above; target EDA class counts
were checked against the independently counted source distributions. EDA
wall-time and sampled worker process-tree RSS are shown in the EDA column;
training wall-time and sampled RSS are in the final measurement columns.
Upload-to-ingestion wall-time was not retained as a per-dataset field in the
reported records. The `PASS` values describe workflow correctness and package
integrity, not production model quality.

| Dataset | Rows | Columns | Task | Ingestion | EDA | Training | Verification | Prediction | Training time | Peak RSS | Status |
|---|---:|---:|---|---|---|---|---|---|---:|---:|---|
| Adult train → Adult test | 32,561 + 16,281 | 15 | Binary | both registered | train EDA passed; 5.14 s / 357.0 MiB | Logistic; test accuracy 0.8305, AP 0.7427, AUC 0.8982, F1 0.6741 | integrity passed | 100 Adult test rows; labels valid | 11.69 s | 560.6 MiB | PASS |
| Bank full | 45,211 | 17 | Binary | passed | target/leakage EDA passed; 5.13 s / 335.3 MiB | Logistic, in-memory; AP 0.3956, AUC 0.7628, accuracy 0.8582 | integrity passed | 20 rows | 15.06 s | 553.3 MiB | PASS |
| Bank small | 4,521 | 17 | Binary | passed | EDA passed; 4.64 s / 329.1 MiB | Logistic, in-memory; AP 0.3331, accuracy 0.8762 | integrity passed | 10 rows | 10.38 s | 521.4 MiB | PASS |
| Bank Additional full | 41,188 | 21 | Binary | passed | target/leakage EDA passed; 5.33 s / 345.4 MiB | Logistic, in-memory; AP 0.4528, AUC 0.8039, accuracy 0.8571 | integrity passed | 20 rows | 11.90 s | 579.7 MiB | PASS |
| Bank Additional small | 4,119 | 21 | Binary | passed | EDA passed; 5.13 s / 326.2 MiB | Logistic, in-memory; AP 0.3768, accuracy 0.8374 | integrity passed | 10 rows | 10.08 s | 520.2 MiB | PASS |
| Bike day | 731 | 16 | Regression | passed | target/leakage EDA passed; 3.22 s / 307.4 MiB | Ridge via the `logistic` trainer family, in-memory; RMSE 1,306.40, MAE 1,084.76, R² 0.5159 | integrity passed | 10 rows | 10.28 s | 508.7 MiB | PASS |
| Bike hour | 17,379 | 17 | Regression | passed | target/leakage EDA passed; 5.44 s / 325.3 MiB | Ridge via the `logistic` trainer family, in-memory; RMSE 186.95, MAE 139.25, R² 0.2796 | integrity passed | 20 rows | 13.25 s | 524.3 MiB | PASS |
| CoverType | 581,012 | 55 | 7-class | normalized copy passed | target, class balance, and leakage analyzers passed; 7.86 s / 329.5 MiB | Logistic; accuracy 0.7235, macro-F1 0.5309, weighted-F1 0.7136, OVR AUC 0.9362 | integrity passed | 20 rows | 54.16 s | 1,285.4 MiB | PASS |
| Iris | 150 | 6 | 3-class | passed | EDA passed; 3.73 s / 305.4 MiB | Logistic; accuracy 0.9667, macro-F1 0.9666, OVR AUC 0.9967 | integrity passed | 5 rows | 10.08 s | 498.1 MiB | PASS |
| Wine Red | 1,599 | 12 | 6-class | passed | target EDA passed; 3.42 s / 302.0 MiB | Logistic, in-memory; accuracy 0.6063, macro-F1 0.2788, weighted-F1 0.5796, OVR AUC 0.8222 | integrity passed | 20 API rows; 3 browser rows with valid labels/probabilities | 10.29 s API run; 13.84 s browser run | 514.9 MiB API run; 506.1 MiB browser run | PASS |
| Wine White | 4,898 | 12 | 7-class target, one rare class | passed | EDA passed; 3.52 s / 308.5 MiB; class 9 count 5 flagged | no plan/training accepted by minimum-class rule | not applicable | not applicable | — | — | PASS ingestion/EDA; UNSUPPORTED supervised |

For Bank and Bank Additional, `duration` is post-contact information and was
explicitly excluded from approved training plans. EDA also raised leakage or
time-related cautions on fields such as `pdays`, `day`, `nr.employed`, and
`day_of_week`; these were reviewed rather than silently removed. Adult EDA
flagged proxy/relationship columns but did not auto-drop them. Bike models
used temporal splits and excluded the direct `casual`/`registered` target
components, `instant`, and date fields where configured. CoverType has a
roughly 103:1 largest-to-smallest class ratio; its accuracy is therefore read
alongside macro-F1, not as a standalone quality claim. Bank accuracy is below
the majority-class baseline despite nontrivial AP/AUC, so those runs validate
execution and require better threshold/imbalance treatment before operational
use. Wine Red macro-F1 is low under the observed imbalance; no quality claim is
made from the run.

The CoverType planner selected in-memory execution: its recorded training
estimate was about 810,796,037 bytes under a configured 2 GiB budget. The full
581,012-row job completed and sampled 1,285.4 MiB process-tree RSS. This is a
single local measurement, not a scale guarantee for other backends or hosts.
No full-dataset out-of-core run was forced; the current out-of-core
multiclass LightGBM trainer rejected CoverType because it supports only
binary/regression. Logistic was selected from the compatible in-memory
candidate set instead.

## Bugs found and fixed

| Bug | Dataset/stage | Root cause | Fix | Regression test | Retest |
|---|---|---|---|---|---|
| Semicolon CSV ingestion failed with `',' expected after '"'` | Bank full ingestion | Reader assumed comma delimiter before parsing quoted fields | Sample up to 256 logical records to select a consistent supported delimiter; normalize staging data for the existing reader; record delimiter evidence in the Decision Ledger and cache identity | `tests/unit/test_ingest.py` semicolon/quoted-delimiter case | Original semicolon Bank and Bank Additional variants ingested and completed workflows |
| Numeric/multiclass target EDA failed serializing Ledger evidence | CoverType and Wine Red EDA | Integer label keys were passed into JSON-object evidence fields | Stringify label keys only in Ledger evidence; keep result labels and distributions typed | `tests/unit/test_eda_advanced.py` numeric target class case | Full CoverType and Wine Red target EDA succeeded |
| Multiclass generated logistic candidate reported an index failure and could lose to Dummy | Iris training | Flattened multiclass coefficients were aligned to feature names as one binary row | Map flattened coefficient indices to feature and class; omit meaningless binary positive-rate diagnostic for multiclass | `tests/unit/test_class_label_encoding.py` generated multiclass diagnostics | Actual approved Iris retrain selected Logistic and reached 0.9667 test accuracy |
| Semicolon raw prediction failed schema matching (`age` missing) | Bank full prediction | Generated package prediction parser hard-coded comma | Share bounded dialect detection with ingestion and embed the helper in generated standalone prediction source | `tests/unit/test_class_label_encoding.py` generated prediction on semicolon CSV | Retrained Bank package predicted 20 real rows; all Bank/Wine semicolon raw prediction workflows passed |
| Web UI returned 502 after API container replacement | Real Compose UI startup/recreation | Nginx resolved `api` once at configuration load and retained the old container IP | Configure Docker DNS resolver with a short TTL and proxy through a variable upstream for both API and SSE locations | `tests/unit/test_deployment_config.py`; M6 Playwright acceptance now force-recreates API during training | Before fix, Nginx logged connection refused to stale `172.18.0.3`; after rebuilt web image, UI/API readiness returned 200 after API recreation |
| Browser plan workflow allowed planning after targetless EDA and omitted domain exclusions | Bike day and Bank full browser runs | The dataset screen left plan generation enabled after numerical/quality-only EDA; it did not collect target-specific leakage evidence or pass a user exclusion list. Bike `cnt` is the sum of `casual` and `registered`; Bank `duration` is observed after contact. | Require completed EDA for the selected target, show review-worthy leakage evidence and acknowledgement, accept explicit schema-validated exclusions, and pass them through the API/worker to the existing `glassbox plan --exclude` path. No feature is automatically removed. | `frontend/src/app/App.test.tsx` target-aware review test; `tests/unit/test_api.py` plan exclusion validation; real browser retests below | Corrected Bike and Bank plans contain the explicit exclusions; approved generated runs complete, and Bike test R² falls from the invalid 0.99998486 to 0.8096564 |

## Browser and persistence evidence

- An initial Bike day browser run (plan `2a7a7670c17f08dbaf3ec6a3ed7302a4a7124d3f0d320337dc6437567e646a0c`, job `b7998fa04f16473ea480e3e10d83ce1e`) was reclassified as a defect reproduction, not an accepted model result. It used targetless EDA, included the direct target components `casual` and `registered`, and produced test R² 0.99998486 / RMSE 7.79. This package is not used as an accepted model and was not deleted from the persistent test home. Bank's earlier browser plan (`a8af891df05045094ff9352ad34e95fbc3f379da5c1ec4d08706415911a2591b`, job `b20137fdcb11442582bd88b817849da4`) also omitted the domain exclusion for post-contact `duration`.
- After the UI/API fix, the real browser workflow was independently rerun on the original Bike day CSV and Bank full semicolon CSV. Bike completed target-aware EDA job `010889597b0e49d290e9624fab0b9987`, reviewed its Decision Ledger, explicitly excluded `casual`, `registered`, and `dteday`, then generated plan `4e270e90c4a5dcd39e16bfb67acd60f966feec3436a2b00e274dd4330a88c6ce` and completed training job `da7a516ccb5c4abc99effe01bac653df`. Its test RMSE was 872.54, MAE 700.16, and R² 0.8096564; train-to-terminal worker time was 21.69 seconds. The planner independently excluded identifier `instant`.
- Bank full completed target-aware EDA job `2665c5261d4b4efd8812755f1176eb78`; the user explicitly excluded domain-known post-contact `duration`. Plan `7713570c2a024c8115f5f6aec29516df68d6ee77cbbb8ec9a888bdd8b85f2870` records that exclusion as `Excluded by user`; generated training job `968c3e658437421ea720e9f9acd85763` succeeded in 15.56 seconds. Test AP was 0.4416, ROC AUC 0.7777, accuracy 0.8704, precision 0.4488, recall 0.4726, and F1 0.4604. Those values do not establish deployment quality.
- No comparable peak-RSS samples were retained for these two corrected browser training jobs; the report leaves browser-run RSS unreported rather than inferring it from container statistics.
- The Wine Red browser flow passed through the actual UI: original quoted
  semicolon CSV upload and SHA-256 response, ingestion, EDA tied to the
  registered dataset hash, plan/Decision Ledger inspection, validation,
  approval bound to the exact frozen plan identity, generated training,
  integrity verification, and target-free semicolon raw prediction. Three
  prediction rows and six finite probability values per row were returned.
- The existing independent M6 Playwright acceptance passed against Chromium,
  React, FastAPI, PostgreSQL 16, a separate worker, and the core. It covered
  durable SSE reconnect, invalid prediction failure, queued cancellation,
  package identity/integrity, and volume-preserving API/worker/PostgreSQL/web
  recreation. The fixture is the existing seeded 256-row acceptance fixture,
  not a replacement for the real-data campaign.
- The M6 Phase 4 Playwright smoke passed. PostgreSQL integration passed 9/9
  tests against the local PostgreSQL 16 Compose service. API readiness and
  completed records remained available after container recreation. Hosted
  PostgreSQL and browser workflows remain unverified because the commits are
  local and were not pushed.
- A negative raw-input prediction request against the real Wine Red package
  omitted a required column. Ingestion succeeded; the prediction job ended
  `FAILED` with `TRAINER_ERROR`, no successful result was recorded, and the
  browser-facing job representation contained no stack trace. The request was
  not misreported as a prediction success.

## Resource and environment caveats

With all Compose services active, a focused CLI ingestion test failed closed
because local resource admission observed 0.40 GiB available against its
0.50 GiB minimum. Docker Desktop reported about 430 MiB across API, worker,
PostgreSQL, and web at the time; Windows reported 1.13 GiB free, but Glassbox's
admission check is performed in the executing process environment. No
admission limit was changed. The full Python suite was rerun after stopping
Compose without removing its volumes; the exact outcome is recorded below.

No claim is made that these files represent all real-world schemas, that the
observed score is production-ready, that resource monitoring is a hard OS cap,
or that the local single-host artifact volume is safe across multiple hosts.

## Python suite and host-resource follow-up

The latest full local run after stopping Compose completed in 1,192.92 seconds:
**594 passed, 12 skipped, 1 failed**. The failure was
`test_approved_ooc_search_runs_generated_trials_and_replays[lightgbm-binary_classification]`.
Planning observed 1,267,806,208 available bytes against the unchanged
1,275,081,088-byte requirement (7,274,880 bytes below the estimate plus
headroom), and rejected the job before training. No limit was changed. After
the suite, Windows reported 2.05 GiB free; that exact test passed in isolation
in 45.67 seconds. This points to suite-level host pressure, not a full-suite
pass or a relaxed admission check. An earlier run failed both LightGBM task
parametrizations at 972,898,304 and 989,519,872 available bytes; both exact
cases passed isolated when 2.03 GiB was free (**2 passed, 4 deselected in
88.72 seconds**).

A separate focused `test_cli_ingest_prints_dataset_summary` run while Compose
was active also failed closed at 0.40 GiB available against its 0.50 GiB
minimum. The same test passed in the full suite after Compose stopped. Earlier
M6 notes reported four admission/load-sensitive failures and one HTTP worker
failure; this campaign's complete suite instead produced the two LightGBM
admission failures above, and the real HTTP/worker flows passed. These runs are
not combined into a single all-green claim.

## 2026-10-17 — Bike Sharing `casual` target audit

This is a targeted correctness re-check of the existing “Bike Sharing · UI
review” project, not a new training benchmark. The project reuses the previously
registered Bike Sharing hour file; the source bytes and historical package
were not modified.

| Project | Dataset rows | Target | Task | Ingestion | Target-aware EDA | Training | Verification | Prediction | Status |
|---|---:|---|---|---|---|---|---|---|---|
| Bike Sharing · UI review | 17,379 | `casual` | Regression | Existing registration/hash reused | PASS; job `f29636f411a248e1852cad39706732fb`; regression profile; exact arithmetic review signal in all 17,379 compared rows; EDA job wall 6.85 s, 309.0 MB sampled peak RSS; leakage analyzer 0.911 s | NOT_RUN; review-worthy target identity has not been acknowledged in a new plan | NOT_RUN | NOT_RUN | EDA PASS; supervised workflow pending explicit review |

The current project target is `casual`, but project metadata has no target edit
history or actor field. The user who originally set it therefore cannot be
identified. The target-aware EDA operation used for this audit explicitly
submitted `casual`. It recorded 322 distinct values over 0–367, so regression
is the appropriate task for this count-valued target. The target profile is
based on the real registered dataset; the EDA result is labelled `SAMPLED`,
and the arithmetic comparison included all 17,379 available rows in this
dataset. The leakage analyzer checked 105 numeric pairs and screened 16
features in its 17,379-row sample. The job's 6.85-second wall time includes
the full target-aware EDA workflow; the 0.911-second value is the leakage
analyzer's own reported wall time. The 309.0 MB RSS is sampled worker telemetry,
not a memory cap.

An independent standard-library CSV check found the Bike Sharing identity
`cnt = casual + registered` on every source row. Glassbox's new bounded
pairwise arithmetic screen reported `casual = cnt - registered`, match
fraction 1.0, with 17,379 matched/compared rows. The finding is CRITICAL and
requires user review, but it does not remove either feature or change an
approved plan. A new plan, explicit exclusions, acknowledgement, approval,
and generated training are required before these features are omitted from a
future run. Peak RSS was not retained for this EDA job.

### Historical classifier and perfect scores

The earlier completed model belongs to training job
`b67e7a1f4338450389dd12e9506f12f8`, experiment `EXP-2026-00065`, and approved
plan `826aeef2e29c48ac9ae288ee237fd752`. Its frozen identity is
`abfe4de04e268858d9ebb9d5efe65e59d6e79c2e288523913b7ad2d774f49d6d`. Its
stored target is `weekday`, its task is multiclass classification, its model
is Logistic, and it uses a stratified 60/20/20 split (10,427 train, 3,476
validation, 3,476 test). The approved feature configuration included
`dteday`. In the source file, every `dteday` deterministically maps to its
`weekday` value. The perfect validation/test accuracy and macro-F1 (1.0) and
log losses 0.060035/0.060148 are thus target-date leakage results, not evidence
that the model generalizes to unseen weekday information. The recorded dummy
majority baseline accuracy was 0.144. The target/task mismatch in the old
workspace view joined the current `casual` project field to this separate
`weekday` training result; it did not prove a `casual` multiclass model existed.

The historical plan, generated script and package have not been rewritten or
deleted. The project screen now identifies them as historical and does not
show their scores as `casual` metrics. The system currently lacks a durable
artifact trust-invalidation record, so this display warning is not a general
package revocation mechanism. No new training, verification, or prediction
was run as part of this audit.
