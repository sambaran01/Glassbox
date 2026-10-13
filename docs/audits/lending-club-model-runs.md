# Lending Club H3 model matrix measurement

**Current verification:** The [2026-10-13 follow-up](#h3-verification-follow-up--2026-10-13) completed all 16 plans and two independently safe dummy runs. The eight original multi-model runs remain `SKIPPED_RESOURCE` with measured retry thresholds. The section below records the earlier attempt unchanged.

**Measurement status:** the clean-tree matrix was attempted on commit `2ceb32e1958e6fddb36eea0db22b1ef5fc6975e3`. All requested plan and training commands were skipped by the prescribed RAM preflight after 20 checks each. No Glassbox plan or training subprocess launched, so this attempt produced no model metrics, feature importances, packages, or round-trip artifacts. The JSON record is [lending_club_matrix.json](../../benchmarks/results/audit/lending_club_matrix.json) (git-ignored); the reproducible runner is [run_lending_club_matrix.py](../../scripts/run_lending_club_matrix.py).

## Environment and RAM / swap per operation

Windows-11-10.0.26300-SP0, Python 3.12.10, Glassbox 0.0.1, psutil 7.2.2. Commit `2ceb32e1958e6fddb36eea0db22b1ef5fc6975e3`; every operation recorded dirty flag `false`. Total physical RAM was 8,301,043,712 bytes (7.731 GiB); the measured 70% budget ceiling was 5,810,730,598 bytes (5.412 GiB). Requested budgets of 2, 3, 4 and 5 GB are below that ceiling. Preflight requires budget bytes plus 1.5 GiB.

| Operation | Budget GB | Total RAM GiB | Available before wait GiB | Available at skip GiB | Required GiB | Swap before B | Swap after B | 30 s checks | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| plan_linear_2gb_excluded | 2 | 7.731 | 1.800 | 1.851 | 3.363 | 132,927,488 | 135,847,936 | 20 | skipped_available_ram |
| plan_linear_3gb_excluded | 3 | 7.731 | 1.851 | 1.831 | 4.294 | 135,847,936 | 145,174,528 | 20 | skipped_available_ram |
| plan_linear_4gb_excluded | 4 | 7.731 | 1.831 | 1.824 | 5.225 | 145,174,528 | 145,174,528 | 20 | skipped_available_ram |
| plan_linear_5gb_excluded | 5 | 7.731 | 1.823 | 1.761 | 6.157 | 145,174,528 | 150,421,504 | 20 | skipped_available_ram |
| plan_gbdt_2gb_excluded | 2 | 7.731 | 1.761 | 1.726 | 3.363 | 150,421,504 | 143,671,296 | 20 | skipped_available_ram |
| plan_gbdt_3gb_excluded | 3 | 7.731 | 1.726 | 1.837 | 4.294 | 143,671,296 | 151,736,320 | 20 | skipped_available_ram |
| plan_gbdt_4gb_excluded | 4 | 7.731 | 1.835 | 1.827 | 5.225 | 151,736,320 | 151,736,320 | 20 | skipped_available_ram |
| plan_gbdt_5gb_excluded | 5 | 7.731 | 1.827 | 1.805 | 6.157 | 151,736,320 | 151,736,320 | 20 | skipped_available_ram |
| plan_linear_2gb_all | 2 | 7.731 | 1.805 | 1.878 | 3.363 | 151,736,320 | 143,605,760 | 20 | skipped_available_ram |
| plan_linear_3gb_all | 3 | 7.731 | 1.878 | 1.867 | 4.294 | 143,605,760 | 143,605,760 | 20 | skipped_available_ram |
| plan_linear_4gb_all | 4 | 7.731 | 1.867 | 1.853 | 5.225 | 143,605,760 | 128,315,392 | 20 | skipped_available_ram |
| plan_linear_5gb_all | 5 | 7.731 | 1.853 | 2.057 | 6.157 | 128,315,392 | 148,504,576 | 20 | skipped_available_ram |
| plan_gbdt_2gb_all | 2 | 7.731 | 2.057 | 2.036 | 3.363 | 148,504,576 | 148,504,576 | 20 | skipped_available_ram |
| plan_gbdt_3gb_all | 3 | 7.731 | 2.036 | 2.059 | 4.294 | 148,504,576 | 167,989,248 | 20 | skipped_available_ram |
| plan_gbdt_4gb_all | 4 | 7.731 | 2.058 | 2.012 | 5.225 | 167,989,248 | 156,094,464 | 20 | skipped_available_ram |
| plan_gbdt_5gb_all | 5 | 7.731 | 2.012 | 2.000 | 6.157 | 156,094,464 | 156,094,464 | 20 | skipped_available_ram |
| binary_excluded_2gb | 2 | 7.731 | 2.000 | 1.958 | 3.363 | 156,094,464 | 155,832,320 | 20 | skipped_available_ram |
| binary_excluded_3gb | 3 | 7.731 | 1.958 | 2.018 | 4.294 | 155,832,320 | 150,294,528 | 20 | skipped_available_ram |
| binary_excluded_4gb | 4 | 7.731 | 2.017 | 2.077 | 5.225 | 150,294,528 | 150,294,528 | 20 | skipped_available_ram |
| binary_excluded_5gb | 5 | 7.731 | 2.076 | 2.035 | 6.157 | 150,294,528 | 150,294,528 | 20 | skipped_available_ram |
| binary_all_3gb | 3 | 7.731 | 2.035 | 2.105 | 4.294 | 150,294,528 | 161,972,224 | 20 | skipped_available_ram |
| binary_all_4gb | 4 | 7.731 | 2.105 | 2.077 | 5.225 | 161,972,224 | 161,189,888 | 20 | skipped_available_ram |
| binary_excluded_3gb_repeat | 3 | 7.731 | 2.077 | 1.904 | 4.294 | 161,189,888 | 152,215,552 | 20 | skipped_available_ram |
| full_multiclass_3gb | 3 | 7.731 | 1.903 | 1.981 | 4.294 | 152,215,552 | 152,432,640 | 20 | skipped_available_ram |

Registered dataset metadata reports binary data at 1,345,310 rows Ã— 151 columns and full data at 2,260,701 rows Ã— 151 columns. The source and results remained in ignored locations.

## Exclusion file

The ignored `data/lc_exclude.txt` has 35 distinct expanded columns. Every explicit name exists; no listed explicit name is missing. The patterns match names already present in the explicit list. Expanded list:

`collection_recovery_fee`, `debt_settlement_flag`, `debt_settlement_flag_date`, `hardship_amount`, `hardship_dpd`, `hardship_end_date`, `hardship_flag`, `hardship_last_payment_amount`, `hardship_length`, `hardship_loan_status`, `hardship_payoff_balance_amount`, `hardship_reason`, `hardship_start_date`, `hardship_status`, `hardship_type`, `last_credit_pull_d`, `last_fico_range_high`, `last_fico_range_low`, `last_pymnt_amnt`, `last_pymnt_d`, `next_pymnt_d`, `out_prncp`, `out_prncp_inv`, `payment_plan_start_date`, `recoveries`, `settlement_amount`, `settlement_date`, `settlement_percentage`, `settlement_status`, `settlement_term`, `total_pymnt`, `total_pymnt_inv`, `total_rec_int`, `total_rec_late_fee`, `total_rec_prncp`

## Plan attempts

The requested binary task is binary classification with average precision as primary metric; the requested full-data task is multiclass classification with macro F1. These are configured metric choices, not observed plan output. Every plan command was skipped before Glassbox started. No split sizes, training mode, selected sample rows, memory estimates, or planner included/excluded counts were emitted. The source schema has 151 columns; the requested exclusion set expands to 35 names.

| Family | Budget GB | Exclusions | Preflight result | Available RAM at skip | Wait |
|---|---:|---|---|---:|---|
| linear | 2 | yes | skipped_available_ram | 1.851 GiB available at skip | 20 checks; command not launched |
| linear | 3 | yes | skipped_available_ram | 1.831 GiB available at skip | 20 checks; command not launched |
| linear | 4 | yes | skipped_available_ram | 1.824 GiB available at skip | 20 checks; command not launched |
| linear | 5 | yes | skipped_available_ram | 1.761 GiB available at skip | 20 checks; command not launched |
| gbdt | 2 | yes | skipped_available_ram | 1.726 GiB available at skip | 20 checks; command not launched |
| gbdt | 3 | yes | skipped_available_ram | 1.837 GiB available at skip | 20 checks; command not launched |
| gbdt | 4 | yes | skipped_available_ram | 1.827 GiB available at skip | 20 checks; command not launched |
| gbdt | 5 | yes | skipped_available_ram | 1.805 GiB available at skip | 20 checks; command not launched |
| linear | 2 | no | skipped_available_ram | 1.878 GiB available at skip | 20 checks; command not launched |
| linear | 3 | no | skipped_available_ram | 1.867 GiB available at skip | 20 checks; command not launched |
| linear | 4 | no | skipped_available_ram | 1.853 GiB available at skip | 20 checks; command not launched |
| linear | 5 | no | skipped_available_ram | 2.057 GiB available at skip | 20 checks; command not launched |
| gbdt | 2 | no | skipped_available_ram | 2.036 GiB available at skip | 20 checks; command not launched |
| gbdt | 3 | no | skipped_available_ram | 2.059 GiB available at skip | 20 checks; command not launched |
| gbdt | 4 | no | skipped_available_ram | 2.012 GiB available at skip | 20 checks; command not launched |
| gbdt | 5 | no | skipped_available_ram | 2.000 GiB available at skip | 20 checks; command not launched |

No plan JSON was produced because preflight skipped each command. Therefore planner memory estimates cannot be compared with the 70% limit, and no split or training-row percentage was produced.

## Run matrix

| Run | Budget GB | Exclusions | Mode | Rows / metrics / winner | Available RAM at skip | Swap before â†’ after | Status |
|---|---:|---|---|---|---:|---|---|
| binary_excluded_2gb | 2 | yes | not resolved | no training process launched | 1.958 GiB | 156,094,464 â†’ 155,832,320 B | skipped before launch |
| binary_excluded_3gb | 3 | yes | not resolved | no training process launched | 2.018 GiB | 155,832,320 â†’ 150,294,528 B | skipped before launch |
| binary_excluded_4gb | 4 | yes | not resolved | no training process launched | 2.077 GiB | 150,294,528 â†’ 150,294,528 B | skipped before launch |
| binary_excluded_5gb | 5 | yes | not resolved | no training process launched | 2.035 GiB | 150,294,528 â†’ 150,294,528 B | skipped before launch |
| binary_all_3gb | 3 | no | not resolved | no training process launched | 2.105 GiB | 150,294,528 â†’ 161,972,224 B | skipped before launch |
| binary_all_4gb | 4 | no | not resolved | no training process launched | 2.077 GiB | 161,972,224 â†’ 161,189,888 B | skipped before launch |
| binary_excluded_3gb_repeat | 3 | yes | not resolved | no training process launched | 1.904 GiB | 161,189,888 â†’ 152,215,552 B | skipped before launch |
| full_multiclass_3gb | 3 | no | not resolved | no training process launched | 1.981 GiB | 152,215,552 â†’ 152,432,640 B | skipped before launch |

No model subprocess ran. Wall time, per-stage timing, process-tree RSS, RSS/budget, training rows, validation/test metrics, logistic convergence, trainer estimates, dummy hash-skip behavior, artifact size, and watchdog overshoot were not produced. The JSON records the RAM and swap snapshots and each preflight result. No Glassbox run failed, and no run was killed for timeout or swapping.

## Full-dataset class counts

An exact DuckDB `GROUP BY` over the registered full Parquet dataset took 3.438602 seconds with a 536,870,912-byte DuckDB memory limit and 1 thread. Available RAM was 2,046,767,104 bytes before and 1,959,206,912 bytes after; swap was 150,441,984 bytes before and 150,441,984 bytes after.

| `loan_status` | Rows |
|---|---:|
| Charged Off | 268,559 |
| Current | 878,317 |
| Default | 40 |
| Does not meet the credit policy. Status:Charged Off | 761 |
| Does not meet the credit policy. Status:Fully Paid | 1,988 |
| Fully Paid | 1,076,751 |
| In Grace Period | 8,436 |
| Late (16-30 days) | 4,349 |
| Late (31-120 days) | 21,467 |
| (null) | 33 |

The smallest non-null class was `Default` with 40 rows, above the configured minimum of 10. This count found no class requiring a filtered derive retry; the requested full-data 3 GB run was skipped before class detection.

## Leakage evidence

No LightGBM or logistic artifact was generated in this attempt. There are no gain importances or coefficients to rank, and no measured 3 GB or 4 GB validation/test comparison. The requested exclusion/no-exclusion pairs produced no training rows, so row identity and leakage effect cannot be evaluated. No causal leakage claim follows from this attempt.

The 35 expanded exclusion columns above are the requested known post-outcome set. There is no observed top-feature list to classify against it.

## Package verification

No with-exclusion package was generated. Manifest verification, the requested test-split export and prediction, output-label/probability checks, prediction metrics, round-trip comparison, and post-prediction manifest/bytecode check could not run without a package. This attempt produced no package files and did not modify registered datasets.

## Learning curve and budget findings

No training rows or validation metrics were produced, so there is no learning-curve measurement. This attempt cannot establish what 4 GB or 5 GB buys over 2 GB, whether additional rows improve average precision, which training stage dominates, or whether any run exceeds 85% of budget. The highest available-RAM snapshot among the 24 operations was 2.105 GiB, below the 2 GB run threshold of 3.363 GiB. No operation had a process-tree RSS measurement.

## Issues

| ID | Severity | Category | Evidence | Suspected cause | Proposed fix | Milestone |
|---|---|---|---|---|---|---|
| LC-MATRIX-01 | medium | Measurement environment | All 24 operations reached 20 preflight checks and skipped; available RAM at skip ranged from 1.726 to 2.105 GiB. The lowest required threshold was 3.363 GiB. | The host did not provide the required headroom during the measured windows. | Repeat the clean-tree runner when available RAM satisfies each per-operation threshold; retain this attempt as a preflight record. | M2 part 3 measurement prerequisite |

No source bug blocked an executed model run, so no source fix or bug-fix commit was made.

## Implications for M2 part 3 and M4

This attempt supplies no leakage ranking, comparison, or learning curve for M2 part 3. It supplies no out-of-core evidence for M4. The measured plans and model runs did not reach Glassbox, so these results cannot establish the usable fraction of Lending Club data at 2â€“5 GB. Repeat the matrix with adequate RAM before using it to guide either milestone.

## H3 verification follow-up — 2026-10-13

The earlier skipped matrix above remains historical evidence. This follow-up used the current implementation and the existing registered binary dataset. The binary Parquet was measured at 1,345,310 rows, with 268,559 `Charged Off` and 1,076,751 `Fully Paid` labels. The registered full H3 dataset still has 2,260,701 rows, whereas the separate H4 fresh ingest has 2,260,668; the full multiclass H3 attempt below was resource-skipped. Results are saved in ignored `benchmarks/results/audit/h3_verification/results.json` and `supplemental.json`.

### RAM gate and plan grid

The old runner required the configured budget plus 1.5 GiB of free RAM, regardless of the operation. The revised runner uses available physical RAM, the selected trainer RSS estimate, a concurrent CLI parent allowance, and one 256 MiB host safety margin. Controller RSS is recorded but is already reflected in `available` and is not added again. The generated trainer retains its 85% `ResourceBudget` watchdog; the outer controller aborts its own process tree if available RAM falls below the margin or swap grows by more than 1 GiB. The uncached plan after the cache fix measured 662.4 MiB RSS. Cached plans in the grid peaked between 448.1 and 458.5 MiB. The plan gate reserves 750 MiB plus the 256 MiB margin.

All 16 plans succeeded on clean commit `f97abf2faee8cc1328b28c27a9e796e2a7ba40fb`. The binary split was 807,186 train / 269,062 validation / 269,062 test. Every plan chose `SAMPLED` mode.

| Family | Exclusions | Budget GB | Train rows used | % train split | Estimate MiB | Included / excluded | Wall s | Peak RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| linear | yes | 2 | 120,486 | 14.9% | 1433.6 | 104 / 47 | 9.734 | 450.2 |
| linear | yes | 3 | 217,323 | 26.9% | 2150.4 | 104 / 47 | 9.750 | 453.2 |
| linear | yes | 4 | 314,161 | 38.9% | 2867.2 | 104 / 47 | 9.469 | 452.1 |
| linear | yes | 5 | 410,998 | 50.9% | 3584.0 | 104 / 47 | 9.735 | 451.8 |
| gbdt | yes | 2 | 193,506 | 24.0% | 1433.6 | 104 / 47 | 9.969 | 455.8 |
| gbdt | yes | 3 | 328,587 | 40.7% | 2150.4 | 104 / 47 | 9.734 | 456.6 |
| gbdt | yes | 4 | 463,668 | 57.4% | 2867.2 | 104 / 47 | 10.078 | 458.5 |
| gbdt | yes | 5 | 598,748 | 74.2% | 3584.0 | 104 / 47 | 9.594 | 455.3 |
| linear | no | 2 | 95,257 | 11.8% | 1433.6 | 132 / 19 | 9.391 | 456.4 |
| linear | no | 3 | 173,044 | 21.4% | 2150.4 | 132 / 19 | 9.390 | 452.5 |
| linear | no | 4 | 251,978 | 31.2% | 2867.2 | 132 / 19 | 9.484 | 451.2 |
| linear | no | 5 | 330,913 | 41.0% | 3584.0 | 132 / 19 | 9.375 | 451.2 |
| gbdt | no | 2 | 137,158 | 17.0% | 1433.6 | 132 / 19 | 9.375 | 449.9 |
| gbdt | no | 3 | 235,316 | 29.2% | 2150.4 | 132 / 19 | 9.375 | 456.4 |
| gbdt | no | 4 | 333,474 | 41.3% | 2867.2 | 132 / 19 | 9.485 | 451.9 |
| gbdt | no | 5 | 431,632 | 53.5% | 3584.0 | 132 / 19 | 9.360 | 448.1 |

### Original H3 training configurations

Each original multi-model configuration was checked in order. None met the host requirement during its 30-second preflight. `SKIPPED_RESOURCE` means no Glassbox training subprocess launched; there are no Logistic or LightGBM validation/test metrics or packages from these rows. The selected estimator is the larger linear/GBDT plan estimate; the required host memory adds one 750 MiB CLI allowance and one 256 MiB margin. This does not add the configured budget to an estimate.

| Configuration | Budget GB | Available MiB | Selected estimate MiB | Required MiB | Status |
|---|---:|---:|---:|---:|---|
| `binary_excluded_2gb` | 2 | 1956.4 | 1433.6 | 2439.6 | SKIPPED_RESOURCE |
| `binary_excluded_3gb` | 3 | 1919.4 | 2150.4 | 3156.4 | SKIPPED_RESOURCE |
| `binary_excluded_4gb` | 4 | 1964.5 | 2867.2 | 3873.2 | SKIPPED_RESOURCE |
| `binary_excluded_5gb` | 5 | 2219.4 | 3584.0 | 4590.0 | SKIPPED_RESOURCE |
| `binary_all_3gb` | 3 | 2250.6 | 2150.4 | 3156.4 | SKIPPED_RESOURCE |
| `binary_all_4gb` | 4 | 2228.0 | 2867.2 | 3873.2 | SKIPPED_RESOURCE |
| `binary_excluded_3gb_repeat` | 3 | 2206.8 | 2150.4 | 3156.4 | SKIPPED_RESOURCE |
| `full_multiclass_3gb` | 3 | 2206.0 | 2150.4 | 3156.4 | SKIPPED_RESOURCE |

The 2 GB excluded trio needs at least 2,439.6 MiB available under this measured gate; the largest measured preflight availability for any original run was 2,250.6 MiB. The 3, 4 and 5 GB requirements were 3,156.4, 3,873.2 and 4,590.0 MiB. The full multiclass run also skipped; its H3 registered full dataset identity differs from the later H4 ingest.

### Independently safe dummy measurements

Two isolated dummy-only experiments succeeded after a diagnostic dummy run was stopped when host available RAM fell below 256 MiB. These are supplemental baselines, not successful runs of the three-model configurations. Both used all 807,186 train rows, the original string labels, the same stratified 269,062-row validation and test partitions, and the one-use final test evaluation. `Charged Off` is the positive class (code 0); `Fully Paid` is code 1.

| Model | Budget GB | Exclusions | Train rows | Validation AP | Test AP | ROC-AUC | F1 | Precision | Recall | Wall s | Peak tree RSS MiB | Status |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| dummy | 2 | yes | 807,186 | 0.199626852 | 0.199626852 | 0.500 | 0.332814911 | 0.199626852 | 1.000 | 25.219 | 1261.4 | SUCCEEDED |
| dummy | 3 | no | 807,186 | 0.199626852 | 0.199626852 | 0.500 | 0.332814911 | 0.199626852 | 1.000 | 26.112 | 1259.6 | SUCCEEDED |

The full binary class prevalence for `Charged Off` is 268,559 / 1,345,310 = 0.19962685. The dummy AP matched that prevalence. Its frozen combined trainer estimate was 677,045,835 bytes (645.7 MiB); the generated child peaks were 464.0 and 465.8 MiB, while the whole CLI process trees peaked at 1,261.4 and 1,259.6 MiB. The 2 GB and 3 GB package artifacts were 413,998 and 395,297 bytes at packaging.

### Leakage and label compatibility

The excluded and no-exclusion dummy runs had identical validation and test AP because the dummy does not use predictors. The plan samples differ by exclusion mode (for example, excluded linear 3 GB used 217,323 rows versus 173,044 without exclusions), so a later trained-model comparison at that budget would also be confounded by sample size. Logistic and LightGBM did not launch; there is no new measured leakage effect or feature ranking. Historical H2 numbers above remain separate. The random split is a software verification split, not a temporal credit-risk evaluation.

The generated binary config preserved `Charged Off` and `Fully Paid` in deterministic code order, and the positive-class `score` equaled `probability_Charged Off` on every held-out prediction row. Probability columns summed to 1.0, and decoded output labels used the original strings. Real-data Logistic and LightGBM string-label compatibility remains unverified because their runs were resource-skipped.

### Generated package verification

The fixed excluded dummy package and the no-exclusion dummy package both passed manifest verification before and after `glassbox predict`. A 1,000-row sample was exported from test indices computed by the generated split function; that function, the split config, and the dataset identity were identical in both packages. The sample contained 196 `Charged Off` and 804 `Fully Paid` rows. Both packages predicted 1,000 `Charged Off` labels, emitted both probability columns and `score`, and had zero null output values. The bounded sample measured accuracy 0.196, AP 0.196, ROC-AUC 0.5, F1 0.327759197, precision 0.196, and recall 1.0.

The generated `training.py` in each package had the same SHA-256 as the source script actually executed in its experiment home. Isolated source/config replays verified the dataset hash, reproduced validation metrics exactly, and matched all 1,000 stored validation predictions exactly. Replays took 11.194 s / 793.5 MiB and 11.269 s / 810.4 MiB for the excluded and no-exclusion packages. Importing generated preprocessing created one `__pycache__` directory per package; both manifests still passed. Trusted local joblib files were loaded only for verification.

### Bugs and remaining work

| ID | Severity | Evidence and cause | Action |
|---|---|---|---|
| H3-01 | high | A safe first plan failed with `KeyError: 'date_format_ambiguous'`; legacy classifier sampling cache entries lacked the current field. | Cache namespace moved to v2, with a regression test; `54fa76a`. |
| H3-02 | high | Before the fix, a dummy package predicted 1,000 `Fully Paid` test labels even though its thresholded lockbox evaluation predicted `Charged Off` throughout. | Generated dummy prediction now applies the saved validation threshold; regression test and successful real-data retry; `a413b43`. |
| H3-03 | medium | An early dummy probe peaked at 1,160,069,120 bytes and was stopped as host available RAM fell to 240,832,512 bytes. The original three-model runs then lacked their recorded 2,439.6–4,590.0 MiB requirements. | Retry the same H3 matrix on a host with stable available RAM above each recorded requirement; keep the 85% watchdog. |
| H3-04 | medium | The registered full H3 source has 2,260,701 rows; the H4 fresh ingest has 2,260,668. | Resolve full-dataset lineage before retrying the multiclass case. |

The next actionable verification is the 2 GB excluded trio when at least 2,439.6 MiB remains available through its run, followed by the original 3–5 GB pairs and full multiclass case. The current task produced no evidence for Logistic or LightGBM real-data performance, a leakage ranking, or a learning curve in validation AP.
