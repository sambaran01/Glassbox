import { describe, expect, it } from "vitest";
import { formatProjectDatasetName, formatProjectName, formatProjectRowDate } from "./format";
import { projectWorkflowSummary } from "./project-workflow";

describe("project list presentation", () => {
  it("turns generated acceptance names into readable labels without changing stored values", () => {
    expect(formatProjectName("L3-D Browser Acceptance 2026-10-18T08:55:02.438Z")).toBe("Browser review");
    expect(formatProjectName("L3-D Bike Sharing Leakage Acceptance Fresh 2026-10-17")).toBe("Bike Sharing leakage review");
    expect(formatProjectName("Bike Sharing · UI review")).toBe("Bike Sharing · UI review");
  });

  it("formats project dates as calendar dates and preserves invalid values", () => {
    expect(formatProjectRowDate("2026-10-18T08:55:02.438Z")).toBe("18 Oct");
    expect(formatProjectRowDate("not-a-date")).toBe("not-a-date");
    expect(formatProjectRowDate(null)).toBe("—");
  });

  it("shortens generated upload filenames while preserving ordinary names", () => {
    expect(formatProjectDatasetName("d66836a9c7284aa194d7226ff3683c7f.csv")).toBe("d66836a9 · CSV");
    expect(formatProjectDatasetName("hour.csv")).toBe("hour.csv");
  });

  it("shows the furthest workflow stage supported by current-target evidence", () => {
    expect(projectWorkflowSummary({ currentTarget: "cnt" }).status).toBe("Draft");
    expect(projectWorkflowSummary({ currentTarget: "cnt", successfulEdaTarget: "casual" }).status).toBe("Draft");
    expect(projectWorkflowSummary({ currentTarget: "cnt", successfulEdaTarget: "cnt" }).status).toBe("EDA reviewed");
    expect(projectWorkflowSummary({
      currentTarget: "cnt",
      successfulEdaTarget: "cnt",
      currentPlanApproval: "approved",
      currentPlanTarget: "cnt",
      planIsCurrent: true,
    }).status).toBe("Plan approved");
  });

  it("prioritizes active and failed jobs without claiming an approved plan", () => {
    expect(projectWorkflowSummary({ currentTarget: "cnt", hasActiveWorkflowJob: true }).status).toBe("Running");
    expect(projectWorkflowSummary({ currentTarget: "cnt", latestWorkflowJobStatus: "FAILED" }).status).toBe("Failed");
    expect(projectWorkflowSummary({ currentTarget: "cnt", latestWorkflowJobStatus: "TIMED_OUT" }).status).toBe("Failed");
  });

  it("marks each workflow step only when its matching evidence is present", () => {
    const summary = projectWorkflowSummary({
      currentTarget: "cnt",
      successfulEdaTarget: "cnt",
      edaJobStatus: "SUCCEEDED",
      currentPlanApproval: "approved",
      currentPlanTarget: "cnt",
      planIsCurrent: true,
      planJobStatus: "SUCCEEDED",
      trainingJobStatus: "SUCCEEDED",
      trainingIsVerifiedForCurrentPlan: true,
    });
    expect(summary).toEqual({
      status: "Plan approved",
      steps: { eda: "complete", plan: "complete", training: "complete" },
    });

    expect(projectWorkflowSummary({
      currentTarget: null,
      hasActiveWorkflowJob: true,
      activeWorkflowJobKind: "training",
      trainingJobStatus: "RUNNING",
    }).steps.training).toBe("running");
    expect(projectWorkflowSummary({
      currentTarget: "cnt",
      edaJobStatus: "FAILED",
      latestWorkflowJobStatus: "FAILED",
    }).steps.eda).toBe("failed");
  });

  it("does not call a pending, stale, or target-mismatched plan approved", () => {
    expect(projectWorkflowSummary({ currentTarget: "cnt", currentPlanApproval: "pending", currentPlanTarget: "cnt" }).status).toBe("Draft");
    expect(projectWorkflowSummary({ currentTarget: "cnt", currentPlanApproval: "approved", currentPlanTarget: "casual" }).status).toBe("Draft");
    expect(projectWorkflowSummary({ currentTarget: "cnt", currentPlanApproval: "approved", currentPlanTarget: "cnt", planIsCurrent: false }).status).toBe("Draft");
  });
});
