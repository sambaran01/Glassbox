# Independent plugin example

This directory is a separately installable Python distribution. It registers
`example_tree` in `glassbox.trainers` and `example_numeric_summary` in
`glassbox.analyzers`; the Glassbox built-in registration source is not edited.

Install into an isolated environment that already has Glassbox and its normal
runtime dependencies:

```bash
python -m venv .venv-plugin
.venv-plugin\Scripts\python -m pip install -e .
.venv-plugin\Scripts\glassbox plugins list
.venv-plugin\Scripts\glassbox plugins inspect example_tree
.venv-plugin\Scripts\glassbox plugins validate example_tree
```

Use `glassbox plan ... --model example_tree --output-yaml PLAN.yaml`, then run
the normal validate, approve, and `glassbox run --plan PLAN.yaml` lifecycle.
The trainer is CPU-only and in-memory. Its estimator uses Glassbox's generated
`training.py` runtime adapter, approved train-only preprocessing, resource
admission, ordinary model packaging, and joblib prediction. The analyzer can
be selected explicitly with `--analyzers plugin.example_numeric_summary`; its
namespaced result is included in the ordinary EDA bundle and report.

Installed plugins are trusted Python code. Entry-point loading imports and
executes package code; `plugins list` reads metadata only. Subprocess execution
is resource monitored but is not a security sandbox. See
[`docs/plugins.md`](../../docs/plugins.md) for the API and compatibility rules.
