# Trainer and analyzer plugins (M5 Part 2)

Glassbox discovers installed extensions through Python package entry points.
There is one group per plugin kind:

```toml
[project.entry-points."glassbox.trainers"]
example_tree = "my_package.trainer:plugin"

[project.entry-points."glassbox.analyzers"]
example_summary = "my_package.analyzer:plugin"
```

Each entry point returns an instance (or a class that Glassbox instantiates)
with `metadata: PluginMetadata`. Metadata binds the stable ID, kind, API and
implementation versions, capabilities, JSON configuration schema, declared
Glassbox compatibility, and required distribution dependencies. The installed
distribution name and version come from Python package metadata and are checked
against that declaration when the entry point is loaded. API version 1 is
currently supported. Plugin identifiers may not shadow built-in names.

```python
from glassbox.plugins import PluginMetadata

metadata = PluginMetadata(
    plugin_id="example_tree",
    kind="trainer",
    display_name="Example tree",
    api_version=1,
    implementation_version="1.0.0",
    capabilities={
        "tasks": ["binary_classification"],
        "training_modes": ["IN_MEMORY"],
        "feature_types": ["numeric", "boolean"],
        "preprocessing": ["Glassbox approved preprocessing"],
        "search": False,
        "prediction": "sklearn fit/predict",
        "serialization": "joblib",
        "resource_estimation": True,
        "generated_execution": True,
        "replay": True,
    },
    configuration_schema={"type": "object", "additionalProperties": False},
    required_dependencies=("scikit-learn>=1.3",),
)
```

## Discovery and trust

`glassbox plugins list [--format json]` reads entry-point and distribution
metadata only. It does not import plugin modules. `inspect` and `validate` load
the explicitly named plugin and therefore execute its import-time Python code.
Normal Glassbox startup does not load installed plugins. Plans load only the
selected trainer; EDA loads only explicitly selected analyzers. Installed
plugins are trusted code. Process monitoring is resource control, not a
security sandbox. Do not install or run unreviewed plugins.

There is no network access, package installation, directory scan, or
`sys.path` manipulation in plugin discovery. Duplicate, broken, invalid-API,
missing-dependency, and built-in-colliding entry points fail closed without
preventing metadata listing of other plugins.

## Trainer contract and lifecycle

A trainer implements the existing Glassbox trainer methods plus
`validate_config(config)`. It declares `name`, `tasks`, `family`,
`supports_in_memory`, and `supports_out_of_core`; its metadata repeats the
supported tasks/modes and declares feature/preprocessing, search,
prediction/serialization, resource-estimation, generated-execution, and replay
capabilities. The duplicated task/mode declarations must agree. Configuration
is JSON-only and validated both while planning and before generated execution.
The current plugin runtime accepts CPU in-memory trainers with search disabled.
Out-of-core plugin trainers, plugin search, custom objectives, and unsupported
capability combinations are rejected; built-in trainers and their out-of-core
paths are unchanged.

`glassbox plan DATASET --target y --model example_tree --output-yaml PLAN.yaml`
uses the ordinary planner, preprocessing, resource estimator, plan validation,
approval, and package lifecycle. `training.py` remains the execution source:
it calls the stable `glassbox.plugins.runtime` adapter with the approved plugin
identity/configuration. Plugin source is not copied into generated artifacts.
The approved config binds plugin ID, API/implementation version, entry-point
value, distribution/version, capabilities, dependencies, and validated config.
Generated execution checks this identity exactly and uses the approved
thread/seed values. Runtime admission/watchdog can reject execution but cannot
switch trainers or training modes. OOC plugins are refused rather than falling
back to memory.

The resulting package records the plugin identity in its hashed config. Generic
Glassbox prediction uses the serialized estimator's `fit`/`predict` protocol;
the plugin distribution must be installed to load plugin-defined estimator
classes. Prediction checks its approved plugin identity before model loading.
T1 checks the plugin metadata structurally without importing it. T2/T3 validate
the installed plugin identity before replaying generated training; missing or
changed plugins are reported as unsupported reproduction environments.
Joblib loading can execute code, so packages and their required plugins are
subject to the same trust boundary as other serialized artifacts.

Plugin models are not eligible for Glassbox `.pkl` export by default. Export
requires an explicit `serialization: joblib` capability and the exact plugin
distribution/version; loading still imports the plugin-defined estimator and
may execute plugin code. A valid export digest does not make that code trusted.
Plugin pickle portability is therefore opt-in and remains distinct from the
canonical plugin package and T1/T2/T3 verification. See the
[export contract](presets-and-pickle.md#optional-pkl-export).

## Analyzer contract

An analyzer implements `estimate(context)` and `run(context, plan)` from the
existing budget-aware EDA interface and declares input types, whether target
access is needed, determinism, and report integration in metadata. Estimates
must return Glassbox `Estimate` with a supported mode and positive memory
estimate. Results use the existing `AnalysisResult` schema and are namespaced
as `plugin.<plugin_id>` in bundles, caches, and reports. Target access is
withheld by default from the convenience context field; a plugin must declare
`requires_target: true` to receive it. Plugins are trusted and the data engine
is not a security isolation boundary, so a declared resource estimate remains
an admission contract, not a hard memory limit.

Select an analyzer explicitly, for example:

```bash
glassbox eda DATASET_PREFIX --analyzers plugin.example_numeric_summary
```

The analyzer participates in the existing EDA planning, headroom admission,
failure-isolated scheduler, cache, Decision Ledger, and report bundle.

## Independent example

[`examples/third_party_plugins`](../examples/third_party_plugins/README.md) is
a separately installable distribution containing a CPU decision-tree trainer
and deterministic numeric-summary analyzer. It demonstrates both entry-point
groups without changing built-in registration source.

## M5 independent acceptance status

The `glassbox-example-plugins` 0.1.0 wheel was built and installed as a
separate distribution in a fresh local environment. Public discovery,
inspection, validation, approved generated trainer execution, package
integrity, 6,000-row raw prediction, and T2 replay passed. The analyzer smoke
test used a registered feature-only dataset; its report contained the
namespaced result and no target column. This is local clean-environment
evidence, not independent clean-machine acceptance. The two-runner Ubuntu
workflow and pending status are recorded in the
[M5 acceptance audit](audits/m5-final-acceptance.md).
