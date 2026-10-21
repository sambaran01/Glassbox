# Glassbox experiment package

This package contains the fitted model and the generated source that produced it.

Reproduce training with `python source/training.py --data PATH --out OUTPUT`.
Evaluate the test set once with `python source/evaluation.py --final --data PATH --model model --out OUTPUT`.
Predict with `python source/predict.py --input FILE --model model/model.joblib --output OUTPUT`.


The original normalized Parquet dataset matching the dataset and schema hashes in
`config/config.json` is required to reproduce training and final evaluation.
The Glassbox runner verifies these hashes once before launching model runs; its
subsequent generated training processes record `hash_check=skipped_by_runner`
and `hash_verified_by_runner=true`. Running `training.py` directly verifies
the hashes by default.

Classification labels are encoded to integer class indices for model fitting
and mapped back to the configured class values for metrics and prediction.

**Security:** joblib/pickle executes code when loaded. Load this package only from
a trusted source. Reproducibility tier verification is deferred until M5.
