import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { api, ApiError, type DatasetRecord, type JobRecord, type PlanEnvelope, type ProjectRecord, type ResultRecord } from "../lib/api";
import { TestEventSource } from "../test/setup";

const sampleDataset: DatasetRecord = {
  id: "dataset-version-1",
  dataset_hash: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  schema_hash: "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
  rows: 120,
  columns: 3,
  size_bytes: 2048,
  name: "acceptance.csv",
  created_at: "2026-10-16T10:00:00Z",
  schema: [
    { name: "feature", logical_type: "double", nullable: false },
    { name: "category", logical_type: "varchar", nullable: true },
    { name: "target", logical_type: "integer", nullable: false },
  ],
  schema_status: "available",
};

const sampleProject: ProjectRecord = {
  id: "a".repeat(32),
  name: "Acceptance workspace",
  dataset_version_id: sampleDataset.id,
  dataset_hash: sampleDataset.dataset_hash,
  dataset_name: sampleDataset.name,
  rows: sampleDataset.rows,
  columns: sampleDataset.columns,
  size_bytes: sampleDataset.size_bytes,
  target: "target",
  created_at: "2026-10-16T10:00:00Z",
  updated_at: "2026-10-16T10:00:00Z",
};

function job(id: string, kind: string, status: JobRecord["status"]): JobRecord {
  return {
    id,
    kind,
    status,
    created_at: "2026-10-16T10:00:00Z",
    updated_at: "2026-10-16T10:01:00Z",
    attempts: 1,
    progress: status === "RUNNING" ? { schema_version: 1, stage: "profile", status: "running", message: "Profiling input", attempt: 1 } : null,
    failure_reason: null,
    cancel_requested: false,
  };
}

const emptyPlan: PlanEnvelope = {
  plan_id: "plan-job",
  job_status: "SUCCEEDED",
  plan_identity: "a".repeat(64),
  approval_status: "pending",
  dataset_fingerprint: sampleDataset.dataset_hash,
  schema_fingerprint: sampleDataset.schema_hash,
  configurations: ["logistic"],
  plan: {
    schema_version: 1,
    dataset: { reference: "dataset", fingerprint: sampleDataset.dataset_hash, schema_fingerprint: sampleDataset.schema_hash, columns: ["feature", "target"] },
    configurations: {
      logistic: {
        dataset_hash: sampleDataset.dataset_hash,
        schema_hash: sampleDataset.schema_hash,
        problem: { target: "target", task: "binary_classification", primary_metric: "roc_auc", metric_direction: "maximize", classes: ["0", "1"] },
        model: { name: "logistic", params: {}, seed: 42 },
        preprocessing: { included_columns: ["feature"], excluded_columns: [], numeric_columns: ["feature"], boolean_columns: [], categorical_low_columns: [], categorical_high_columns: [], datetime_columns: [] },
        training_mode: "IN_MEMORY",
        budget: { memory_gb: 2, threads: 1, time_minutes: 30 },
        split: { strategy: "random" },
        cleaning: null,
        feature_engineering: null,
      },
    },
    suggested_configurations: {},
    decisions: [{ decision_id: "d1", ledger_run_id: "r1", ledger_sequence: 1, evidence_reference: "profile:target", action: "target_selection", explanation: "Target selected from an explicit user request.", evidence_summary: { classes: 2 }, confidence: 1, alternatives: [], override_eligible: false }],
    overrides: [],
    approval: { status: "pending", approval_identity: null, executable_hash: null, actor: null },
  },
};

const apiMock = vi.mocked(api);

beforeEach(() => {
  window.history.replaceState({}, "", "/workspace");
  sessionStorage.clear();
  localStorage.clear();
  vi.spyOn(api, "health");
  vi.spyOn(api, "ready");
  vi.spyOn(api, "datasets");
  vi.spyOn(api, "dataset");
  vi.spyOn(api, "experiments");
  vi.spyOn(api, "projects");
  vi.spyOn(api, "project");
  vi.spyOn(api, "projectJobs");
  vi.spyOn(api, "createProject");
  vi.spyOn(api, "updateProject");
  vi.spyOn(api, "experiment");
  vi.spyOn(api, "experimentRuns");
  vi.spyOn(api, "experimentJobs");
  vi.spyOn(api, "jobs");
  vi.spyOn(api, "job");
  vi.spyOn(api, "jobResult");
  vi.spyOn(api, "artifacts");
  vi.spyOn(api, "artifactJson");
  vi.spyOn(api, "artifactText");
  vi.spyOn(api, "result");
  vi.spyOn(api, "submitJob");
  vi.spyOn(api, "createPlan");
  vi.spyOn(api, "plan");
  vi.spyOn(api, "validatePlan");
  vi.spyOn(api, "approvePlan");
  vi.spyOn(api, "train");
  vi.spyOn(api, "cancelJob");
  vi.spyOn(api, "uploadDataset");
  vi.spyOn(api, "predict");
  vi.spyOn(api, "verify");
  apiMock.health.mockResolvedValue({ status: "ok", service: "glassbox" });
  apiMock.ready.mockResolvedValue({ status: "ready", queue: "sqlite" });
  apiMock.datasets.mockResolvedValue([sampleDataset]);
  apiMock.dataset.mockResolvedValue(sampleDataset);
  apiMock.experiments.mockResolvedValue([]);
  apiMock.projects.mockResolvedValue([]);
  apiMock.project.mockResolvedValue(sampleProject);
  apiMock.projectJobs.mockResolvedValue([]);
  apiMock.createProject.mockResolvedValue(sampleProject);
  apiMock.updateProject.mockResolvedValue(sampleProject);
  apiMock.experiment.mockResolvedValue({ id: "EXP-2026-00001", dataset_version_id: "ds1", task: "binary_classification", config_hash: "b".repeat(64), status: "SUCCEEDED", seed: 42, created_at: "2026-10-16T10:00:00Z", finished_at: null });
  apiMock.experimentRuns.mockResolvedValue([]);
  apiMock.experimentJobs.mockResolvedValue([]);
  apiMock.jobs.mockResolvedValue([]);
  apiMock.job.mockImplementation(async (id) => job(id, "ingest", "SUCCEEDED"));
  apiMock.jobResult.mockResolvedValue({ job_id: "job-1", kind: "ingest", status: "succeeded", operation: "ingest", attempt: 1, wall_seconds: 1.25, peak_rss_mb: 42 });
  apiMock.artifacts.mockResolvedValue({ job_id: "job-1", artifacts: [], pickle_export: null });
  apiMock.artifactJson.mockResolvedValue({});
  apiMock.artifactText.mockResolvedValue({ text: "# generated Glassbox script\n", identitySha256: "d".repeat(64) });
  apiMock.result.mockResolvedValue({ job_id: "job-1", artifact: { rows: 120, columns: ["feature", "target"] } });
  apiMock.submitJob.mockResolvedValue(job("eda-job", "eda", "QUEUED"));
  apiMock.createPlan.mockResolvedValue(job("plan-job", "plan", "QUEUED"));
  apiMock.plan.mockResolvedValue(emptyPlan);
  apiMock.validatePlan.mockResolvedValue(job("validation-job", "plan_validation", "QUEUED"));
  apiMock.approvePlan.mockResolvedValue(job("approval-job", "plan_approval", "QUEUED"));
  apiMock.train.mockResolvedValue(job("training-job", "training", "QUEUED"));
  apiMock.cancelJob.mockResolvedValue(job("job-1", "ingest", "CANCELLED"));
  apiMock.uploadDataset.mockResolvedValue({
    upload_id: "c".repeat(32), sha256: "d".repeat(64), size_bytes: 16,
    ingestion_job: job("ingest-job", "ingest", "QUEUED"),
  });
  apiMock.predict.mockResolvedValue(job("prediction-job", "prediction", "QUEUED"));
  apiMock.verify.mockResolvedValue(job("verify-job", "verification", "QUEUED"));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Glassbox browser workflow", () => {
  it("serves the public site at / while keeping the workspace at /workspace", async () => {
    window.history.replaceState({}, "", "/");
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1 }, { timeout: 10_000 })).toHaveTextContent("Every AutoML decision, in view.");
    expect(screen.getByRole("link", { name: "Workspace" })).toHaveAttribute("href", "/workspace");
  });
  it("creates a persisted project from a registered dataset and opens its workspace", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/projects");
    render(<App />);

    await user.type(await screen.findByLabelText("Project name", {}, { timeout: 10_000 }), "Customer model review");
    await user.selectOptions(screen.getByLabelText("Registered dataset"), sampleDataset.dataset_hash);
    await user.click(screen.getByRole("button", { name: "Create project" }));

    expect(await screen.findByRole("heading", { name: "Acceptance workspace" })).toBeInTheDocument();
    expect(apiMock.createProject).toHaveBeenCalledWith({ name: "Customer model review", dataset_hash: sampleDataset.dataset_hash });
    expect(screen.getByText("No training run recorded")).toBeInTheDocument();
  });

  it("shows real EDA, run metrics, package and executed script in the project workspace", async () => {
    const user = userEvent.setup();
    const edaJob = job("e".repeat(32), "eda", "SUCCEEDED");
    const trainingJob = job("f".repeat(32), "training", "SUCCEEDED");
    apiMock.projectJobs.mockResolvedValue([edaJob]);
    apiMock.experiments.mockResolvedValue([{ id: "EXP-2026-00042", dataset_version_id: sampleDataset.id, task: "binary_classification", config_hash: "b".repeat(64), status: "SUCCEEDED", seed: 42, created_at: sampleDataset.created_at, finished_at: sampleDataset.created_at }]);
    apiMock.experimentJobs.mockResolvedValue([trainingJob]);
    apiMock.experimentRuns.mockResolvedValue([{ id: "1", experiment_id: "EXP-2026-00042", model: "logistic", rung: 0, metrics_json: JSON.stringify({ validation_metrics: { roc_auc: 0.875 } }), train_seconds: 1, peak_rss_mb: 80, status: "succeeded", created_at: sampleDataset.created_at }]);
    apiMock.job.mockResolvedValue(trainingJob);
    apiMock.artifacts.mockResolvedValue({
      job_id: trainingJob.id,
      artifacts: [
        { id: "model-package", label: "Portable model package", filename: "glassbox-model-package.zip", content_type: "application/zip", size_bytes: 512, identity_sha256: "a".repeat(64), download_url: "/api/v1/jobs/training/artifacts/model-package" },
        { id: "training-script", label: "Generated training.py", filename: "training.py", content_type: "text/x-python", size_bytes: 32, identity_sha256: "c".repeat(64), download_url: "/api/v1/jobs/training/artifacts/training-script" },
        { id: "configuration", label: "Configuration", filename: "config.json", content_type: "application/json", size_bytes: 64, identity_sha256: "b".repeat(64), download_url: "/api/v1/jobs/training/artifacts/configuration" },
        { id: "preprocessing", label: "Preprocessing metadata", filename: "features.json", content_type: "application/json", size_bytes: 48, identity_sha256: "e".repeat(64), download_url: "/api/v1/jobs/training/artifacts/preprocessing" },
        { id: "decision-ledger", label: "Training decision ledger", filename: "ledger.json", content_type: "application/json", size_bytes: 64, identity_sha256: "d".repeat(64), download_url: "/api/v1/jobs/training/artifacts/decision-ledger" },
      ],
      pickle_export: { available: false, message: "Pickle export is not enabled." },
    });
    apiMock.artifactJson.mockImplementation(async (_jobId, artifactId) => {
      if (artifactId === "configuration") return { problem: { target: "target", primary_metric: "roc_auc", metric_direction: "maximize", task: "binary_classification" }, model: { name: "logistic" } };
      if (artifactId === "preprocessing") return { input: ["feature"], output: ["feature"] };
      if (artifactId === "diagnostics") return { feature_importance: { status: "unavailable", reason: "No native importance is recorded for this estimator." } };
      return { ledger: [] };
    });
    apiMock.result.mockImplementation(async (kind): Promise<ResultRecord> => kind === "eda"
      ? { job_id: edaJob.id, artifact: { dataset_profile: { rows: 120, columns: 3 }, target: "target", classifications: { feature: { role: "NUMERICAL" }, target: { role: "CATEGORICAL" } }, results: [{ analyzer: "quality", columns: { feature: { null_count: 2, null_pct: 0.01 } } }, { analyzer: "numerical", columns: { feature: { histogram: { counts: [4, 8, 3] }, histogram_range_quantiles: [0, 1, 2] } } }], ledger: [{ run_id: "eda-run", seq: 1, stage: "profiling", subject: "target", decision: "Selected target", reasons: ["Target was provided by the user."], evidence: { rows: 120 }, confidence: 1, alternatives: [] }] } }
      : { job_id: trainingJob.id, artifact: { model: "logistic", validation_metrics: { roc_auc: 0.875 } } });

    window.history.replaceState({}, "", `/projects/${sampleProject.id}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Acceptance workspace" })).toBeInTheDocument();
    expect(screen.queryByText("Workflow completed. The recorded result is available.")).not.toBeInTheDocument();
    expect((await screen.findAllByText("Selected target")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText("0.8750")).length).toBe(2);
    expect(screen.getByText("Decision Ledger")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Best model" })).toBeInTheDocument();
    expect(screen.getByText(/Selected by recorded Roc Auc/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Missing values" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Persisted histogram for feature; 3 bins/ })).toBeInTheDocument();
    expect(document.querySelector('[title="Cleaning: No separate cleaning result persisted"]')).toBeInTheDocument();
    expect(document.querySelector('[title="Feature engineering: Executed input/output schema"]')).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Plan" }));
    expect(screen.getByText("Executed feature schema")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Model package" }));
    expect(screen.getByRole("link", { name: "Download" })).toHaveAttribute("href", expect.stringContaining("model-package"));
    expect(apiMock.artifactJson).not.toHaveBeenCalledWith(trainingJob.id, "decision-ledger", expect.any(AbortSignal));
    await user.click(screen.getByRole("tab", { name: "training.py" }));
    await waitFor(() => expect(apiMock.artifactText).toHaveBeenCalledWith(trainingJob.id, "training-script", expect.any(AbortSignal)));
    expect(await screen.findByText(/generated Glassbox script/)).toBeInTheDocument();
  });

  it("does not attribute historical metrics or stages to a different project target", async () => {
    const user = userEvent.setup();
    const currentProject = { ...sampleProject, name: "L3-D Browser Acceptance 2026-10-18T08:55:02.438Z", created_at: "2026-10-18T08:55:02.438Z", target: "casual" };
    const edaJob = job("e".repeat(32), "eda", "SUCCEEDED");
    const trainingJob = job("f".repeat(32), "training", "SUCCEEDED");
    apiMock.project.mockResolvedValue(currentProject);
    apiMock.projectJobs.mockResolvedValue([edaJob]);
    apiMock.experiments.mockResolvedValue([{ id: "EXP-2026-00065", dataset_version_id: sampleDataset.id, task: "multiclass_classification", config_hash: "b".repeat(64), status: "SUCCEEDED", seed: 42, created_at: sampleDataset.created_at, finished_at: sampleDataset.created_at }]);
    apiMock.experimentJobs.mockResolvedValue([trainingJob]);
    apiMock.experimentRuns.mockResolvedValue([{ id: "run-1", experiment_id: "EXP-2026-00065", model: "logistic", rung: null, metrics_json: JSON.stringify({ validation_metrics: { accuracy: 1, f1_macro: 1 } }), train_seconds: 3, peak_rss_mb: 220, status: "succeeded", created_at: sampleDataset.created_at }]);
    apiMock.job.mockResolvedValue(trainingJob);
    apiMock.artifacts.mockResolvedValue({ job_id: trainingJob.id, artifacts: [{ id: "model-package", label: "Portable model package", filename: "package.zip", content_type: "application/zip", size_bytes: 100, identity_sha256: "a".repeat(64), download_url: "/artifact" }, { id: "configuration", label: "Configuration", filename: "config.json", content_type: "application/json", size_bytes: 100, identity_sha256: "b".repeat(64), download_url: "/configuration" }], pickle_export: null });
    apiMock.artifactJson.mockImplementation(async (_jobId, artifactId) => artifactId === "configuration"
      ? { problem: { target: "weekday", task: "multiclass_classification", primary_metric: "f1_macro", metric_direction: "maximize" }, model: { name: "logistic" } }
      : {});
    apiMock.result.mockImplementation(async (kind): Promise<ResultRecord> => kind === "eda"
      ? { job_id: edaJob.id, artifact: { target: "weekday", dataset_profile: { rows: 120, columns: 3 }, classifications: {}, results: [{ analyzer: "target", columns: { weekday: { task: "multiclass_classification" } } }], ledger: [] } }
      : { job_id: trainingJob.id, artifact: { validation: { accuracy: 1 }, test: { accuracy: 1 } } });

    window.history.replaceState({}, "", `/projects/${currentProject.id}`);
    render(<App />);

    expect(await screen.findByRole("heading", { name: "L3-D Browser Acceptance" })).toBeInTheDocument();
    expect(screen.getByText("Created 18 Oct 2026, 08:55")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Result" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "training.py" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Model package" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Plan" })).toBeInTheDocument();
    expect(await screen.findByText("Historical results use a different target")).toBeInTheDocument();
    expect(screen.getByRole("note", { name: "Historical target caution" }).textContent).toContain("casual");
    expect(screen.getByRole("note", { name: "Historical target caution" }).textContent).toContain("weekday");
    expect(screen.getByText("Target-aware EDA required")).toBeInTheDocument();
    expect(document.querySelector('[title="Evaluation: Metrics belong to another target"]')).toBeInTheDocument();
    expect(document.querySelector('[title="Cleaning: No separate cleaning result persisted"]')).toBeInTheDocument();
    expect(screen.getByText("No comparable runs for this target")).toBeInTheDocument();
    expect(screen.getByText("No model ranked for this target")).toBeInTheDocument();
    expect(screen.queryByText("1.0000")).not.toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Model package" }));
    expect(document.querySelector(".package-tab-heading .latest-run-target code")?.textContent).toBe("weekday");
    expect(apiMock.artifactJson).not.toHaveBeenCalledWith(trainingJob.id, "diagnostics", expect.any(AbortSignal));
  });

  it("keeps the overview data-first with an integrated count strip and compact activity records", async () => {
    const opaqueName = "8a782e95241641448840b44f4eec70a1.csv";
    const fullJobId = "job-0123456789abcdef0123456789abcdef";
    apiMock.datasets.mockResolvedValue([{ ...sampleDataset, name: opaqueName }]);
    apiMock.jobs.mockResolvedValue([job(fullJobId, "ingest", "SUCCEEDED")]);
    apiMock.experiments.mockResolvedValue([{ id: "EXP-2026-00042", dataset_version_id: sampleDataset.id, task: "regression", config_hash: "a".repeat(64), status: "SUCCEEDED", seed: 42, created_at: "2026-10-16T10:00:00Z", finished_at: "2026-10-16T10:05:00Z" }]);
    sessionStorage.setItem("glassbox.recent-uploads.v1", JSON.stringify([{ uploadId: "upload-1", filename: "bike-sharing.csv", sha256: sampleDataset.dataset_hash, sizeBytes: 4096, ingestionJobId: fullJobId, savedAt: "2026-10-16T10:00:00Z" }]));

    render(<App />);

    expect(await screen.findByRole("heading", { name: "Recent activity" })).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText(fullJobId)).toHaveAttribute("title", fullJobId);
    expect(screen.getByText("bike-sharing.csv")).toBeInTheDocument();
    expect(screen.getByText("EXP-2026-00042")).toBeInTheDocument();
    expect(screen.queryByText(/Explainable work, from first upload/)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Workflow" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Workspace at a glance" })).toHaveTextContent("Datasets1Experiments1Active jobs0");
  });

  it("uses a neutral dataset label when only a hash-shaped storage name is available", async () => {
    apiMock.datasets.mockResolvedValue([{ ...sampleDataset, name: "8a782e95241641448840b44f4eec70a1.csv" }]);

    render(<App />);

    expect(await screen.findByText("Uploaded dataset")).toBeInTheDocument();
    const datasetIdentity = screen.getByTitle(sampleDataset.dataset_hash);
    expect(datasetIdentity).toHaveTextContent(`${sampleDataset.dataset_hash.slice(0, 12)}…`);
  });

  it("navigates from overview to registered datasets", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Datasets" }));
    expect(await screen.findByRole("heading", { name: "Datasets" })).toBeInTheDocument();
    expect(await screen.findByText("acceptance.csv")).toBeInTheDocument();
  });

  it("rejects unsupported upload extensions before sending data", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Upload dataset" }));
    const file = new File(["not a dataset"], "report.txt", { type: "text/plain" });
    fireEvent.drop(screen.getByText("Drop your file here").closest(".drop-zone")!, { dataTransfer: { files: [file] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a .csv or .parquet file");
    expect(screen.getByRole("button", { name: "Upload and queue ingestion" })).toBeDisabled();
    expect(apiMock.uploadDataset).not.toHaveBeenCalled();
  });

  it("queues a valid dataset and navigates to its durable ingestion job", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Upload dataset" }));
    const file = new File(["feature,target\n1,0\n2,1\n"], "sample.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText("Dataset file"), file);
    await user.click(screen.getByRole("button", { name: "Upload and queue ingestion" }));
    expect(await screen.findByRole("heading", { name: "Ingest" })).toBeInTheDocument();
    expect(apiMock.uploadDataset).toHaveBeenCalledWith(file, expect.any(Function));
  });

  it("renders EDA only from the result returned by the service", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", `/datasets/${sampleDataset.dataset_hash}`);
    render(<App />);
    expect(await screen.findByText("Schema fingerprint")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Run numerical + quality EDA" }));
    expect(await screen.findByText("EDA report")).toBeInTheDocument();
    expect(screen.getByText(/feature, target/)).toBeInTheDocument();
  });

  it("requires target-aware leakage review before generating a plan", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", `/datasets/${sampleDataset.dataset_hash}`);
    apiMock.result.mockResolvedValue({
      job_id: "eda-job",
      artifact: {
        target: "target",
        classifications: { feature: {}, target: {} },
        results: [
          { analyzer: "target", findings: [] },
          {
            analyzer: "leakage",
            findings: [
              {
                code: "suspicious_leakage_signal",
                columns: ["feature"],
                message: "feature has a review-worthy signal.",
                severity: "CRITICAL",
                evidence: { requires_user_approval: true },
              },
              {
                code: "target_arithmetic_identity",
                columns: ["target", "feature"],
                message: "A feature relationship reproduces the selected target.",
                severity: "CRITICAL",
                evidence: { requires_user_approval: true, expression: "feature + 1", match_fraction: 1, matched_rows: 120, compared_rows: 120 },
              },
            ],
          },
        ],
      },
    });
    render(<App />);

    const targetSelect = await screen.findByLabelText("Target column");
    expect(targetSelect.tagName).toBe("SELECT");
    expect(within(targetSelect).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Choose a processed column…",
      "feature · double",
      "category · varchar",
      "target · integer",
    ]);
    expect(screen.queryByRole("button", { name: "Generate plan" })).not.toBeInTheDocument();
    await user.selectOptions(targetSelect, "target");
    const runEdaForPlan = screen.getByRole("button", {
      name: "Run EDA for selected target",
    });
    expect(runEdaForPlan).toBeEnabled();
    await user.click(runEdaForPlan);
    await waitFor(() =>
      expect(apiMock.submitJob).toHaveBeenCalledWith(
        "eda",
        expect.objectContaining({
          target: "target",
          analyzers: expect.arrayContaining(["target", "leakage"]),
        }),
      ),
    );
    expect(await screen.findByText("EDA report")).toBeInTheDocument();
    const generatePlan = screen.getByRole("button", { name: "Generate plan" });
    expect(generatePlan).toBeDisabled();
    expect(screen.getByText(/Recorded target relationship:/)).toHaveTextContent("feature + 1");
    expect(screen.queryByRole("checkbox", { name: /Exclude target/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("checkbox", { name: /Exclude feature/ }));
    await user.click(
      screen.getByRole("checkbox", { name: /I reviewed the flagged feature risks/ }),
    );
    expect(generatePlan).toBeEnabled();
    await user.click(generatePlan);
    await waitFor(() => expect(apiMock.createPlan).toHaveBeenCalledWith(
      sampleDataset.dataset_hash.slice(0, 12),
      "target",
      ["feature"],
    ));
  });

  it("shows frozen plan and Decision Ledger evidence and requires validation plus confirmation", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/plans/plan-job");
    apiMock.job.mockImplementation(async (id) => id === "validation-job" ? job(id, "plan_validation", "SUCCEEDED") : job(id, "plan", "SUCCEEDED"));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Recommendation overview" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Decision Ledger" }));
    expect(screen.getByRole("heading", { name: "Decision Ledger" })).toBeInTheDocument();
    await user.click(screen.getByText("Target Selection"));
    expect(screen.getByText("Evidence · profile:target")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Validate plan" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Plan validated" })).toBeDisabled());
    const review = screen.getByRole("button", { name: "Review and approve" });
    expect(review).toBeEnabled();
    await user.click(review);
    const approve = screen.getByRole("button", { name: "Approve this plan" });
    expect(approve).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I reviewed the recommendation and approve/ }));
    expect(approve).toBeEnabled();
    await user.click(approve);
    expect(apiMock.approvePlan).toHaveBeenCalledWith("plan-job", "a".repeat(64));
  });

  it("explains 409 stale-plan errors using the stable API error contract", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/datasets");
    apiMock.datasets.mockRejectedValue(new ApiError("The selected resource changed.", 409, "plan_identity_conflict"));
    render(<App />);
    await user.click(screen.getByRole("link", { name: "Datasets" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The selected resource changed");
    expect(screen.getByRole("alert")).toHaveTextContent("reload it and review the current state");
  });

  it("submits training through the API only for an approved plan", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/plans/plan-job");
    apiMock.plan.mockResolvedValue({
      ...emptyPlan,
      approval_status: "approved",
      plan: { ...emptyPlan.plan, approval: { status: "approved", approval_identity: "c".repeat(64), executable_hash: "a".repeat(64), actor: "user" } },
    });
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "Submit approved training" }));
    await waitFor(() => expect(apiMock.train).toHaveBeenCalledWith("plan-job"));
  });

  it("renders empty dataset state from an empty API response", async () => {
    window.history.replaceState({}, "", "/datasets");
    apiMock.datasets.mockResolvedValue([]);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "No datasets registered" })).toBeInTheDocument();
  });

  it("shows live job snapshots and updates from the durable SSE event", async () => {
    const sourceCount = TestEventSource.instances.length;
    window.history.replaceState({}, "", "/jobs/live-job");
    apiMock.job.mockResolvedValue(job("live-job", "ingest", "RUNNING"));
    render(<App />);
    expect(await screen.findByText("Profiling input")).toBeInTheDocument();
    const source = TestEventSource.instances[sourceCount];
    if (!source) throw new Error("Expected one active EventSource subscription");
    expect(source.url).toContain("/api/v1/jobs/live-job/events");
    const updated = { ...job("live-job", "ingest", "RUNNING"), progress: { schema_version: 1, stage: "profile", status: "running", message: "Profile snapshot saved", attempt: 1 } };
    act(() => source.publish("snapshot", JSON.stringify({ schema_version: 1, job: updated, progress: updated.progress })));
    expect(await screen.findByText("Profile snapshot saved")).toBeInTheDocument();
    cleanup();
    expect(source.closed).toBe(true);
  });

  it("falls back to status polling when the SSE connection reports an error", async () => {
    const sourceCount = TestEventSource.instances.length;
    window.history.replaceState({}, "", "/jobs/reconnect-job");
    apiMock.job.mockResolvedValue(job("reconnect-job", "eda", "RUNNING"));
    render(<App />);
    expect(await screen.findByText("Live snapshot stream")).toBeInTheDocument();
    const source = TestEventSource.instances[sourceCount];
    if (!source) throw new Error("Expected one active EventSource subscription");
    act(() => source.dispatchEvent(new Event("error")));
    expect(await screen.findByText("Latest durable snapshot")).toBeInTheDocument();
  });

  it("requests cancellation only for a running job", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/jobs/running-job");
    apiMock.job.mockResolvedValue(job("running-job", "eda", "RUNNING"));
    apiMock.cancelJob.mockResolvedValue(job("running-job", "eda", "CANCELLED"));
    render(<App />);
    await screen.findByText("Profiling input");
    await user.click(screen.getByRole("button", { name: "Cancel job" }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Request cancellation" }));
    await waitFor(() => expect(apiMock.cancelJob).toHaveBeenCalledWith("running-job"));
    expect(await screen.findByText("CANCELLED")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel job" })).not.toBeInTheDocument();
  });

  it("shows terminal failure details without a cancellation action", async () => {
    window.history.replaceState({}, "", "/jobs/failed-job");
    apiMock.job.mockResolvedValue({ ...job("failed-job", "training", "FAILED"), failure_reason: "RESOURCE_LIMIT" });
    render(<App />);
    expect(await screen.findByText("RESOURCE LIMIT")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel job" })).not.toBeInTheDocument();
  });

  it("requires explicit verification authorization and displays prediction results", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/jobs/training-job");
    apiMock.job.mockResolvedValue(job("training-job", "training", "SUCCEEDED"));
    apiMock.result.mockResolvedValue({ job_id: "training-job", artifact: { primary_metric: "roc_auc", value: 0.75 } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Training result" })).toBeInTheDocument();
    expect(await screen.findByText(/integrity confirms that stored bytes match the manifest/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Package verification" }));
    const verifyTier = screen.getByLabelText("Verification request");
    await user.selectOptions(verifyTier, "T2");
    const submit = screen.getByRole("button", { name: "Queue verification" });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Registered dataset hash prefix"), "0123456789abcdef");
    await user.click(screen.getByRole("checkbox", { name: /authorize execution/ }));
    expect(submit).toBeEnabled();
    await user.click(submit);
    await waitFor(() => expect(apiMock.verify).toHaveBeenCalledWith("training-job", { tier: "T2", execute_generated_code: true, dataset: "0123456789abcdef" }));
  });

  it("renders a completed ingestion result without treating a disabled typed query as loading", async () => {
    window.history.replaceState({}, "", "/jobs/ingest-job#result");
    apiMock.job.mockResolvedValue(job("ingest-job", "ingest", "SUCCEEDED"));
    apiMock.jobResult.mockResolvedValue({
      job_id: "ingest-job",
      kind: "ingest",
      status: "succeeded",
      operation: "ingest",
      attempt: 1,
      wall_seconds: 2.5,
      peak_rss_mb: 44,
      dataset_status: "available",
      dataset: {
        id: "version-1",
        dataset_hash: sampleDataset.dataset_hash,
        schema_hash: sampleDataset.schema_hash,
        name: "fixture.csv",
        rows: 120,
        columns: 3,
        format: "csv",
        source_size_bytes: 2048,
        stored_size_bytes: 1024,
        schema: [{ name: "feature", logical_type: "double", nullable: false }],
        schema_truncated: false,
        warnings: [],
        ingestion_decisions: [{ subject: "source_format", decision: "csv" }],
      },
    });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Ingested dataset" })).toBeInTheDocument();
    expect(screen.getByText("120 · 3")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open dataset" })).toHaveAttribute("href", `/datasets/${sampleDataset.dataset_hash}`);
    expect(screen.getByText("Recorded ingestion decisions (1)")).toBeInTheDocument();
    expect(screen.queryByText("Loading safe result summary…")).not.toBeInTheDocument();
    expect(apiMock.result).not.toHaveBeenCalled();
  });

  it("shows a result request error with a working retry action", async () => {
    const user = userEvent.setup();
    window.history.replaceState({}, "", "/jobs/ingest-error");
    apiMock.job.mockResolvedValue(job("ingest-error", "ingest", "SUCCEEDED"));
    const result: ResultRecord = { job_id: "ingest-error", kind: "ingest", status: "succeeded", dataset_status: "unavailable", dataset_message: "The registered dataset could not be resolved from the stored ingestion input." };
    apiMock.jobResult.mockRejectedValueOnce(new ApiError("A successful job result is not available.", 409, "result_unavailable"));
    apiMock.jobResult.mockResolvedValueOnce(result);
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This job is marked successful, but its persisted result is missing or inaccessible.");
    expect(screen.queryByText("Loading persisted job summary…")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(apiMock.jobResult).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("The registered dataset could not be resolved from the stored ingestion input.")).toBeInTheDocument();
  });

  it("offers job-scoped artifact downloads for a completed training package", async () => {
    window.history.replaceState({}, "", "/jobs/training-artifacts");
    apiMock.job.mockResolvedValue(job("training-artifacts", "training", "SUCCEEDED"));
    apiMock.result.mockResolvedValue({ job_id: "training-artifacts", artifact: { validation: { accuracy: 0.75, roc_auc: 0.81 }, test: { accuracy: 0.7, roc_auc: 0.78 } } });
    apiMock.artifacts.mockResolvedValue({
      job_id: "training-artifacts",
      artifacts: [
        { id: "training-script", label: "Generated training.py", filename: "training.py", content_type: "text/x-python", size_bytes: 512, identity_sha256: "a".repeat(64), download_url: "/api/v1/jobs/training-artifacts/artifacts/training-script" },
        { id: "model-package", label: "Portable model package", filename: "glassbox-model-package.zip", content_type: "application/zip", size_bytes: 1024, identity_sha256: "b".repeat(64), download_url: "/api/v1/jobs/training-artifacts/artifacts/model-package" },
      ],
      pickle_export: { available: false, message: "A pickle export is not created for this job." },
    });
    render(<App />);
    const link = await screen.findByRole("link", { name: "Download training.py" });
    expect(link).toHaveAttribute("href", "/api/v1/jobs/training-artifacts/artifacts/training-script");
    expect(link).toHaveAttribute("download", "training.py");
    const packageLink = screen.getByRole("link", { name: "Download model package" });
    expect(packageLink).toHaveAttribute("href", "/api/v1/jobs/training-artifacts/artifacts/model-package");
    expect(packageLink).toHaveAttribute("download", "glassbox-model-package.zip");
    expect(await screen.findByRole("heading", { name: "Validation metrics" })).toBeInTheDocument();
    const validationMetrics = screen.getByRole("heading", { name: "Validation metrics" }).parentElement;
    expect(validationMetrics).not.toBeNull();
    expect(within(validationMetrics as HTMLElement).getByText("Roc Auc")).toBeVisible();
    expect(within(validationMetrics as HTMLElement).getByText("0.81")).toBeVisible();
    expect(screen.getByText("View full recorded training result")).toBeInTheDocument();
    expect(await screen.findByText(/Pickle files can execute code/)).toBeInTheDocument();
  });

  it("links experiment records to their verified training job and dataset", async () => {
    window.history.replaceState({}, "", "/experiments/EXP-2026-00001");
    apiMock.experiment.mockResolvedValue({
      id: "EXP-2026-00001",
      dataset_version_id: sampleDataset.id,
      task: "binary_classification",
      config_hash: "b".repeat(64),
      status: "SUCCEEDED",
      seed: 42,
      created_at: "2026-10-16T10:00:00Z",
      finished_at: null,
    });
    apiMock.experimentJobs.mockResolvedValue([{
      ...job("training-job", "training", "SUCCEEDED"),
      artifact_trust: { status: "Verified", eligible_for_analysis: true, evidence_integrity: "present", events: [], evidence_sha256: ["a".repeat(64)] },
    }]);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "EXP-2026-00001" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open dataset & EDA" })).toHaveAttribute("href", `/datasets/${sampleDataset.dataset_hash}`);
    await userEvent.setup().click(screen.getByRole("tab", { name: "History" }));
    const jobLinks = await screen.findAllByRole("link", { name: /training-job/ });
    expect(jobLinks.some((link) => link.getAttribute("href") === "/jobs/training-job")).toBe(true);
    expect(screen.getByText("Verified")).toBeInTheDocument();
  });

  it("renders prediction outputs returned by the service", async () => {
    window.history.replaceState({}, "", "/jobs/prediction-job");
    apiMock.job.mockResolvedValue(job("prediction-job", "prediction", "SUCCEEDED"));
    apiMock.result.mockResolvedValue({ job_id: "prediction-job", artifact: { predictions: [{ row: 1, prediction: "positive" }] } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Prediction result" })).toBeInTheDocument();
    expect(await screen.findByText("positive")).toBeInTheDocument();
  });

  it("explains the empty prediction-package state", async () => {
    window.history.replaceState({}, "", "/predictions");
    apiMock.jobs.mockResolvedValue([]);
    render(<App />);
    expect(await screen.findByText(/No completed training package is available yet/)).toBeInTheDocument();
    expect(screen.getByText(/Older training jobs may predate target-aware review/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit prediction job" })).toBeDisabled();
  });

  it("explains unsupported raw prediction files before upload", async () => {
    window.history.replaceState({}, "", "/predictions");
    render(<App />);
    const file = new File(["not tabular"], "notes.txt", { type: "text/plain" });
    fireEvent.change(await screen.findByLabelText("Upload CSV or Parquet"), { target: { files: [file] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a CSV or Parquet file.");
    expect(apiMock.uploadDataset).not.toHaveBeenCalled();
  });

  it("provides keyboard reachable primary navigation", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.tab();
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Glassbox workspace overview" })).toHaveFocus();
  });

  it("opens mobile navigation and returns focus after Escape", async () => {
    const user = userEvent.setup();
    render(<App />);
    const toggle = await screen.findByRole("button", { name: "Open navigation" });

    await user.click(toggle);
    const closeToggle = screen.getAllByRole("button", { name: "Close navigation" }).find((button) => button.classList.contains("nav-toggle"));
    expect(closeToggle).toHaveAttribute("aria-controls", "workspace-navigation");
    expect(screen.getByRole("link", { name: "Glassbox workspace overview" })).toHaveFocus();

    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Open navigation" })).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Close navigation" })).not.toBeInTheDocument();
  });

  it("groups primary navigation around the workspace workflow", async () => {
    window.history.replaceState({}, "", "/workspace");
    render(<App />);

    const workspaceNavigation = screen.getByRole("navigation", { name: "Workspace navigation" });
    const analysisNavigation = screen.getByRole("navigation", { name: "Analysis navigation" });
    const executionNavigation = screen.getByRole("navigation", { name: "Execution navigation" });

    expect(within(workspaceNavigation).getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    expect(within(workspaceNavigation).getByRole("link", { name: "Projects" })).toHaveAttribute("href", "/projects");
    expect(within(workspaceNavigation).getByRole("link", { name: "Datasets" })).toHaveAttribute("href", "/datasets");
    expect(within(analysisNavigation).getByRole("link", { name: "Experiments" })).toHaveAttribute("href", "/experiments");
    expect(within(executionNavigation).getByRole("link", { name: "Jobs" })).toHaveAttribute("href", "/jobs");
  });

  it("toggles and persists the dark theme", async () => {
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByRole("button", { name: "Switch to light mode" })).toBeInTheDocument();
    expect(document.documentElement).toHaveClass("dark");
    await user.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(document.documentElement).not.toHaveClass("dark");
    expect(localStorage.getItem("glassbox-theme")).toBe("light");
    expect(screen.getByRole("button", { name: "Switch to dark mode" })).toBeInTheDocument();
  });
});
