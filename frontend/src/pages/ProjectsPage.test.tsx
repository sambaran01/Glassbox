import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ProjectsPage } from "./projects";
import { api, type JobRecord, type PlanDocument, type ProjectCurrentPlan, type ProjectRecord } from "../lib/api";

const firstProjectId = "a".repeat(32);
const secondProjectId = "b".repeat(32);
const datasetHash = "d66836a9c7284aa194d7226ff3683c7f";
const project = (id: string, name: string, target: string | null, updatedAt: string, currentPlan = false): ProjectRecord => ({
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
    expect(firstRow).toHaveTextContent("d66836a9 · CSV · 17,379 rows · 17 cols");
    expect(firstRow).toHaveTextContent("18 Oct");
    expect(firstRow).not.toHaveTextContent("L3-D");

    const secondRow = screen.getByRole("link", { name: /Bike Sharing leakage review/ });
    expect(secondRow).toHaveTextContent("EDA reviewed");
    expect(within(firstRow).getByText("Target")).toBeInTheDocument();
    expect(within(firstRow).getByText("cnt", { selector: ".project-target-value" })).toBeInTheDocument();
  });

  it("renders varied workflow states and a missing target without duplicate fixture rows", async () => {
    const approvedProject = project(firstProjectId, "Browser review", "cnt", "2026-10-18T08:55:02Z", true);
    const edaProject = project(secondProjectId, "Bike Sharing analysis", "casual", "2026-10-17T18:54:24Z");
    const runningProject = project("c".repeat(32), "Adult income run", "income", "2026-10-16T12:00:00Z");
    const failedProject = project("d".repeat(32), "Bank marketing check", "subscribed", "2026-10-15T12:00:00Z");
    const draftProject = project("e".repeat(32), "Covertype exploration", null, "2026-10-14T12:00:00Z");
    const approvedProjectEda = { ...edaJob, id: "1".repeat(32) };
    const reviewProjectEda = { ...edaJob, id: "5".repeat(32) };
    const verifiedTraining: JobRecord = {
      ...edaJob,
      id: "2".repeat(32),
      kind: "training",
      artifact_trust: {
        status: "Verified",
        eligible_for_analysis: true,
        evidence_integrity: "present",
        events: [{
          event_id: "trust-event",
          schema_version: 1,
          training_job_id: "2".repeat(32),
          project_id: firstProjectId,
          status: "Verified",
          reason_code: "verified_current_plan",
          dataset_fingerprint: datasetHash,
          plan_identity: "e".repeat(64),
          package_manifest_sha256: "f".repeat(64),
          evidence: {},
          evidence_sha256: "a".repeat(64),
          created_at: "2026-10-18T09:00:00Z",
        }],
        evidence_sha256: ["a".repeat(64)],
      },
    };
    const runningJob = { ...edaJob, id: "3".repeat(32), kind: "training", status: "RUNNING" as const };
    const failedJob = { ...edaJob, id: "4".repeat(32), status: "FAILED" as const };
    vi.spyOn(api, "projects").mockResolvedValue([approvedProject, edaProject, runningProject, failedProject, draftProject]);
    vi.spyOn(api, "datasets").mockResolvedValue([]);
    vi.spyOn(api, "projectJobs").mockImplementation(async (id) => {
      if (id === firstProjectId) return [approvedProjectEda, verifiedTraining];
      if (id === secondProjectId) return [reviewProjectEda];
      if (id === runningProject.id) return [runningJob];
      if (id === failedProject.id) return [failedJob];
      return [];
    });
    vi.spyOn(api, "currentProjectPlan").mockResolvedValue({
      selected: true,
      project_id: firstProjectId,
      plan_id: "c".repeat(32),
      plan_identity: "e".repeat(64),
      revision_id: null,
      approval_status: "approved",
      target: "cnt",
      task: "regression",
      plan: {} as unknown as PlanDocument,
    });
    vi.spyOn(api, "result").mockImplementation(async (_kind, id) => ({ job_id: id, artifact: { target: id === reviewProjectEda.id ? "casual" : "cnt" } }));

    renderProjects();

    expect(await screen.findByRole("link", { name: /Browser review/ })).toHaveTextContent("Plan approved");
    expect(screen.getByRole("link", { name: /Bike Sharing analysis/ })).toHaveTextContent("EDA reviewed");
    expect(screen.getByRole("link", { name: /Adult income run/ })).toHaveTextContent("Running");
    expect(screen.getByRole("link", { name: /Bank marketing check/ })).toHaveTextContent("Failed");
    const draftRow = screen.getByRole("link", { name: /Covertype exploration/ });
    expect(draftRow).toHaveTextContent("Draft");
    expect(draftRow).toHaveTextContent("Not set");
    expect(screen.getAllByRole("link", { name: /Browser review/ })).toHaveLength(1);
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

  it("filters and sorts projects and switches between list and grid layouts", async () => {
    const projects = [
      project(firstProjectId, "Zebra review", "cnt", "2026-10-18T08:55:02Z"),
      { ...project(secondProjectId, "Alpha draft", null, "2026-10-17T08:55:02Z"), rows: 12_000 },
    ];
    vi.spyOn(api, "projects").mockResolvedValue(projects);
    vi.spyOn(api, "datasets").mockResolvedValue([]);
    vi.spyOn(api, "projectJobs").mockResolvedValue([]);

    const { container } = renderProjects();
    expect(await screen.findByRole("link", { name: /Zebra review/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approved" }));
    expect(await screen.findByText("No projects match this view")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.change(screen.getByLabelText("Sort projects"), { target: { value: "name" } });
    const rows = container.querySelectorAll(".project-list-row");
    expect(rows[0]).toHaveTextContent("Alpha draft");
    fireEvent.change(screen.getByLabelText("Sort projects"), { target: { value: "rows" } });
    expect(container.querySelectorAll(".project-list-row")[0]).toHaveTextContent("Zebra review");
    fireEvent.click(screen.getByRole("button", { name: "Grid view" }));
    expect(container.querySelector(".project-list-grid")).toBeInTheDocument();
  });

  it("shows inline validation when project creation is incomplete", async () => {
    vi.spyOn(api, "projects").mockResolvedValue([]);
    vi.spyOn(api, "datasets").mockResolvedValue([{
      id: "version-1",
      dataset_hash: datasetHash,
      schema_hash: "c".repeat(64),
      rows: 17_379,
      columns: 17,
      size_bytes: 153_600,
      name: `${datasetHash}.csv`,
      created_at: "2026-10-17T08:00:00Z",
    }]);

    renderProjects();
    await screen.findByLabelText("Project name");
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a project name to continue.");
    expect(screen.getByLabelText("Project name")).toHaveAttribute("aria-invalid", "true");
  });
});
