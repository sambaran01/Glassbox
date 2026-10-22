# Real-world ML benchmarks — v1.0

> These are single-run measurements on the recorded Windows host, not performance guarantees. Glassbox and both baselines use the exact same recorded train/validation/test row assignments. See the JSON file beside this report for raw stage output, resource samples, hashes, and failures.

- Application base commit: `ada6f48af9a5aa13aedace9613ebe5ee790db002`
- Benchmark source SHA-256: `3c6fec4543f4a0d446a542b4af1f09031223ff8819396bdc4cdb59b9141ac309`
- Platform: Windows-11-10.0.26300-SP0
- CPU: Intel64 Family 6 Model 154 Stepping 4, GenuineIntel; logical processors: 12; RAM: 7.73 GiB

## Comparison

All binary classifiers select the F1 threshold on the shared validation partition; the held-out test partition is evaluated once. Dummy uses prior scores for classification and the training mean for regression; threshold tuning can select one label for all rows when a prior score is constant. The sklearn pipeline fits median/mode imputers, standard scaling for numeric columns, one-hot encoding for categorical columns, then LogisticRegression or Ridge. Glassbox runs one approved LogisticRegression candidate (Ridge for regression), with its normal 2 GiB budget and one thread. Glassbox full-workflow time includes ingest, sampled leakage EDA, planning, approval, and training; baseline time includes the baseline worker's load, fit, validation threshold selection, and test scoring.

| Dataset / arm | Rows (train / val / test) | Test metrics | Wall seconds | Peak process-tree RSS |
|---|---:|---|---:|---:|
| Adult Income — Glassbox; workflow 52.543s / training 20.323s | 32561 (19536 / 6512 / 6513) | accuracy=0.829, f1=0.671, roc_auc=0.895, average_precision=0.730 | 52.543 | 479.48 MiB |
| Adult Income — dummy | 32561 (19536 / 6512 / 6513) | accuracy=0.241, f1=0.388, roc_auc=0.500, average_precision=0.241 | 3.341 | 192.44 MiB |
| Adult Income — sklearn-pipeline | 32561 (19536 / 6512 / 6513) | accuracy=0.840, f1=0.684, roc_auc=0.901, average_precision=0.761 | 3.785 | 211.86 MiB |
| Bike Sharing (hourly) — Glassbox; workflow 59.123s / training 20.327s | 17379 (10427 / 3476 / 3476) | rmse=187.281, mae=139.279, r2=0.279 | 59.123 | 451.99 MiB |
| Bike Sharing (hourly) — dummy | 17379 (10427 / 3476 / 3476) | rmse=243.764, mae=179.497, r2=-0.222 | 3.389 | 176.67 MiB |
| Bike Sharing (hourly) — sklearn-pipeline | 17379 (10427 / 3476 / 3476) | rmse=187.281, mae=139.279, r2=0.279 | 3.529 | 180.92 MiB |
| Bank Marketing (pre-call) — Glassbox; workflow 52.778s / training 19.874s | 45211 (27126 / 9042 / 9043) | accuracy=0.870, f1=0.460, roc_auc=0.778, average_precision=0.442 | 52.778 | 483.07 MiB |
| Bank Marketing (pre-call) — dummy | 45211 (27126 / 9042 / 9043) | accuracy=0.117, f1=0.209, roc_auc=0.500, average_precision=0.117 | 3.453 | 207.30 MiB |
| Bank Marketing (pre-call) — sklearn-pipeline | 45211 (27126 / 9042 / 9043) | accuracy=0.878, f1=0.459, roc_auc=0.777, average_precision=0.443 | 3.825 | 230.71 MiB |
| Covertype — Glassbox; workflow 111.164s / training 58.610s | 581012 (348607 / 116202 / 116203) | accuracy=0.726, f1_macro=0.532, f1_weighted=0.717, roc_auc_ovr=0.937 | 111.164 | 1185.87 MiB |
| Covertype — dummy | 581012 (348607 / 116202 / 116203) | accuracy=0.488, f1_macro=0.094, f1_weighted=0.320, roc_auc_ovr=0.500 | 5.185 | 1237.53 MiB |
| Covertype — sklearn-pipeline | 581012 (348607 / 116202 / 116203) | accuracy=0.726, f1_macro=0.533, f1_weighted=0.717, roc_auc_ovr=0.937 | 107.533 | 1875.56 MiB |

`Peak process-tree RSS` is the highest sampled sum across the measured process tree, not a hard memory bound. Glassbox RSS is the maximum across workflow stages; baseline RSS is measured for its worker. Wall time is a single observed process run and includes startup overhead.

## Dataset timing, leakage review, and outcome

| Dataset | Target policy and excluded columns | Glassbox leakage review | Result / failure stage |
|---|---|---|---|
| Adult Income (`income`) | none; Predict income >50K from the 14 supplied non-target census attributes; no documented post-outcome field was excluded. | WARNING / SAMPLED; review flags: education, marital_status, native_country, occupation, relationship, workclass. These are screening/review signals, not automatic feature removals or proof of leakage. | passed |
| Bike Sharing (hourly) (`cnt`) | `casual`, `registered`, `instant`, `dteday`, `event_timestamp`; Bike Sharing casual and registered counts sum to cnt and are excluded; instant and source date fields are not predictors. | WARNING / SAMPLED; review flags: dteday, event_timestamp, instant. These are screening/review signals, not automatic feature removals or proof of leakage. | passed |
| Bank Marketing (pre-call) (`y`) | `duration`; Bank Marketing duration is observed after the call and is excluded for the pre-call prediction target. | WARNING / SAMPLED; review flags: day, pdays. These are screening/review signals, not automatic feature removals or proof of leakage. | passed |
| Covertype (`Cover_Type`) | none; Predict Cover_Type from the 54 supplied cartographic predictors; no target-derived field was identified in the source schema. | SUCCESS / SAMPLED; no flags. These are screening/review signals, not automatic feature removals or proof of leakage. | passed |

## Reproduction

Use the same source files whose SHA-256 values appear in the raw JSON. No benchmark data is committed. The workspace must be new and empty; the runner refuses to reuse a workspace containing old plans or artifacts.

```powershell
python -m benchmarks.real_world_ml `
  --data-root C:\Users\Lenovo\Desktop\datas `
  --workspace .build\real-world-ml-v1.0-new `
  --output docs\audits\real-world-ml-benchmarks-v1.0.json
python -m benchmarks.render_real_world_report `
  docs\audits\real-world-ml-benchmarks-v1.0.json `
  docs\audits\real-world-ml-benchmarks-v1.0.md
```

Dataset sources: [Adult Income](https://archive.ics.uci.edu/dataset/2/adult), [Bike Sharing (hourly)](https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset), [Bank Marketing (pre-call)](https://archive.ics.uci.edu/dataset/222/bank+marketing), [Covertype](https://archive.ics.uci.edu/dataset/31/covertype).

## Interpretation limits

The datasets have different sizes and domains; each is a separate task, not a pooled leaderboard. These results are one seed/one host and do not establish confidence intervals, 1M–2M row performance, sustained-load behavior, or production capacity. A standard-library validation failure or runtime error remains recorded as a failure in the JSON rather than being omitted from the comparison.
