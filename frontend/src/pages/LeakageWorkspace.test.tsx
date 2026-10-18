import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LeakageWorkspacePage } from "./LeakageWorkspace";
import { api, type JobRecord, type ProjectRecord } from "../lib/api";

const projectId = "a".repeat(32);
const datasetHash = "b".repeat(64);
const schemaHash = "c".repeat(64);
const planIdentity = "d".repeat(64);
const planId = "e".repeat(32);
const project: ProjectRecord = {
  id: projectId,
  name: "Bike Sharing",
  dataset_version_id: "dataset-version",
  dataset_hash: datasetHash,
  schema_hash: schemaHash,
  dataset_name: "hour.csv",
  rows: 17_379,
  columns: 17,
  size_bytes: 1024,
  target: "cnt",
  created_at: "2026-10-17T00:00:00Z",
  updated_at: "2026-10-17T00:00:00Z",
};
const plan = {
  schema_version: 1,
  dataset: { reference: datasetHash.slice(0, 12), fingerprint: datasetHash, schema_fingerprint: schemaHash, columns: ["casual", "registered", "cnt"] },
  configurations: {
    random_forest: {
      dataset_hash: datasetHash,
      schema_hash: schemaHash,
      problem: { target: "cnt", task: "regression", primary_metric: "rmse", metric_direction: "minimize", classes: [] },
      model: { name: "random_forest", params: {}, seed: 42 },
      preprocessing: { included_columns: ["casual", "registered"], excluded_columns: [], numeric_columns: ["casual", "registered"], boolean_columns: [], categorical_low_columns: [], categorical_high_columns: [], datetime_columns: [] },
      training_mode: "IN_MEMORY",
      budget: { memory_gb: 2, threads: 1, time_minutes: 10 },
      split: { strategy: "random" },
      cleaning: null,
      feature_engineering: null,
    },
  },
  suggested_configurations: {},
  decisions: [],
  overrides: [],
  approval: { status: "approved" as const, approval_identity: "f".repeat(64), executable_hash: planIdentity, actor: "local" },
};
const queuedJob: JobRecord = {
  id: "1".repeat(32),
  kind: "leakage_scan",
  status: "QUEUED",
  created_at: "2026-10-17T00:00:00Z",
  updated_at: "2026-10-17T00:00:00Z",
  attempts: 0,
  progress: null,
  failure_reason: null,
  cancel_requested: false,
};

function renderWorkspace() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/projects/${projectId}/leakage`]}>
        <Routes><Route path="/projects/:projectId/leakage" element={<LeakageWorkspacePage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LeakageWorkspacePage", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows explicit plan context and submits a durable scan from a registered project", async () => {
    vi.spyOn(api, "project").mockResolvedValue(project);
    vi.spyOn(api, "projectPlans").mockResolvedValue({
      items: [{ plan_id: planId, plan_identity: planIdentity, approval_status: "approved", target: "cnt", task: "regression", source: "generated", created_at: "2026-10-17T00:00:00Z" }],
      total: 1,
      current_plan_id: planId,
      current_plan_identity: planIdentity,
    });
    vi.spyOn(api, "currentProjectPlan").mockResolvedValue({
      selected: true,
      project_id: projectId,
      plan_id: planId,
      plan_identity: planIdentity,
      revision_id: null,
      approval_status: "approved",
      target: "cnt",
      task: "regression",
      plan,
    });
    vi.spyOn(api, "leakageScans").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "leakageTrainingRuns").mockResolvedValue({ plan_id: planId, plan_identity: planIdentity, items: [], unsupported_successful_runs: 0, results_limited: false, candidate_limit: 100 });
    vi.spyOn(api, "leakageDecisions").mockResolvedValue({ items: [] });
    const submit = vi.spyOn(api, "submitLeakageScan").mockResolvedValue(queuedJob);

    renderWorkspace();

    expect(await screen.findByRole("heading", { name: "Leakage & shortcuts" })).toBeInTheDocument();
    expect(screen.getByText("Bike Sharing")).toBeInTheDocument();
    expect(screen.getByText(/cnt · regression/i)).toBeInTheDocument();
    expect(screen.getByText("No scan performed")).toBeInTheDocument();
    const runScanButton = screen.getByRole("button", { name: "Run leakage scan" });
    await waitFor(() => expect(runScanButton).toBeEnabled());
    fireEvent.click(runScanButton);
    await waitFor(() => expect(submit).toHaveBeenCalledWith(projectId, expect.any(String), undefined));
  });

  it("binds an opted-in scan to a verified run from the selected plan", async () => {
    const trainingJobId = "9".repeat(32);
    vi.spyOn(api, "project").mockResolvedValue(project);
    vi.spyOn(api, "projectPlans").mockResolvedValue({
      items: [{ plan_id: planId, plan_identity: planIdentity, approval_status: "approved", target: "cnt", task: "regression", source: "generated", created_at: "2026-10-17T00:00:00Z" }],
      total: 1,
      current_plan_id: planId,
      current_plan_identity: planIdentity,
    });
    vi.spyOn(api, "currentProjectPlan").mockResolvedValue({
      selected: true,
      project_id: projectId,
      plan_id: planId,
      plan_identity: planIdentity,
      revision_id: null,
      approval_status: "approved",
      target: "cnt",
      task: "regression",
      plan,
    });
    vi.spyOn(api, "leakageScans").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "leakageTrainingRuns").mockResolvedValue({
      plan_id: planId,
      plan_identity: planIdentity,
      items: [{
        training_job_id: trainingJobId,
        created_at: "2026-10-17T00:00:00Z",
        plan_identity: planIdentity,
        dataset_fingerprint: datasetHash,
        split_identity: "8".repeat(64),
        generator_backend: "plan-aware-v2",
        pipeline_event_count: 6,
      }],
      unsupported_successful_runs: 0,
      results_limited: false,
      candidate_limit: 100,
    });
    vi.spyOn(api, "leakageDecisions").mockResolvedValue({ items: [] });
    const submit = vi.spyOn(api, "submitLeakageScan").mockResolvedValue(queuedJob);

    renderWorkspace();

    const runSelector = await screen.findByLabelText(/Training execution evidence/);
    await waitFor(() => expect(runSelector).toBeEnabled());
    fireEvent.change(runSelector, { target: { value: trainingJobId } });
    expect(runSelector).toHaveValue(trainingJobId);
    const runScanButton = screen.getByRole("button", { name: "Run leakage scan" });
    await waitFor(() => expect(runScanButton).toBeEnabled());
    fireEvent.click(runScanButton);
    await waitFor(() =>
      expect(submit).toHaveBeenCalledWith(projectId, expect.any(String), trainingJobId),
    );
  });
});
