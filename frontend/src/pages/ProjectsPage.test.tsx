import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ProjectsPage } from "./projects";
import { api, type JobRecord, type PlanDocument, type ProjectCurrentPlan, type ProjectRecord } from "../lib/api";

const firstProjectId = "a".repeat(32);
const secondProjectId = "b".repeat(32);
const datasetHash = "d66836a9c7284aa194d7226ff3683c7f";
const project = (id: string, name: string, target: string, updatedAt: string, currentPlan = false): ProjectRecord => ({
  id,
  name,
  dataset_version_id: `version-${id}`,
  dataset_hash: datasetHash,
  dataset_name: `${datasetHash}.csv`,
  rows: 17_379,
  columns: 17,
  size_bytes: 153_600,
  target,
  current_plan_id: currentPlan ? "c".repeat(32) : null,
  current_plan_identity: currentPlan ? "e".repeat(64) : null,
  current_plan_revision_id: null,
  created_at: "2026-10-17T08:00:00Z",
  updated_at: updatedAt,
});
const edaJob: JobRecord = {
  id: "f".repeat(32),
  kind: "eda",
  status: "SUCCEEDED",
  created_at: "2026-10-18T08:00:00Z",
  updated_at: "2026-10-18T08:00:00Z",
  attempts: 1,
  progress: null,
  failure_reason: null,
  cancel_requested: false,
};

function renderProjects() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter><ProjectsPage /></MemoryRouter></QueryClientProvider>);
}

describe("ProjectsPage", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows readable project records and evidence-based workflow badges", async () => {
    const approvedPlan = {
      selected: true as const,
      project_id: firstProjectId,
      plan_id: "c".repeat(32),
      plan_identity: "e".repeat(64),
      revision_id: null,
      approval_status: "approved" as const,
      target: "cnt",
      task: "regression",
      plan: {} as unknown as PlanDocument,
    } as ProjectCurrentPlan;
    vi.spyOn(api, "projects").mockResolvedValue([
      project(firstProjectId, "L3-D Browser Acceptance 2026-10-18T08:55:02.438Z", "cnt", "2026-10-18T08:55:02.438Z", true),
      project(secondProjectId, "L3-D Bike Sharing Leakage Acceptance Fresh 2026-10-17", "cnt", "2026-10-17T18:54:24Z"),
    ]);
    vi.spyOn(api, "datasets").mockResolvedValue([]);
    vi.spyOn(api, "projectJobs").mockResolvedValue([edaJob]);
    vi.spyOn(api, "currentProjectPlan").mockResolvedValue(approvedPlan);
    vi.spyOn(api, "result").mockResolvedValue({ job_id: edaJob.id, artifact: { target: "cnt" } });

    renderProjects();

    const firstRow = await screen.findByRole("link", { name: /Browser review/ });
    expect(firstRow).toHaveTextContent("Plan approved");
    expect(firstRow).toHaveTextContent("Dataset d66836a9 · CSV");
    expect(firstRow).toHaveTextContent(/Updated .*2026/);
    expect(firstRow).not.toHaveTextContent("L3-D");

    const secondRow = screen.getByRole("link", { name: /Bike Sharing leakage review/ });
    expect(secondRow).toHaveTextContent("EDA reviewed");
    expect(within(firstRow).getByText("cnt", { selector: ".project-list-target code" })).toBeInTheDocument();
  });

  it("does not label a project Draft when its workflow evidence cannot be loaded", async () => {
    vi.spyOn(api, "projects").mockResolvedValue([
      project(firstProjectId, "Churn review", "churned", "2026-10-18T08:55:02Z"),
    ]);
    vi.spyOn(api, "datasets").mockResolvedValue([]);
    vi.spyOn(api, "projectJobs").mockRejectedValue(new Error("The job history is temporarily unavailable."));

    renderProjects();

    const row = await screen.findByRole("link", { name: /Churn review/ });
    expect(row).toHaveTextContent("Status unavailable");
    expect(row).not.toHaveTextContent("Draft");
  });
});
