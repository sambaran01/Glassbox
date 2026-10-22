import { describe, expect, it } from "vitest";
import { formatProjectDatasetName, formatProjectName, formatShortDate } from "./format";
import { projectWorkflowStatus } from "./project-workflow";

describe("project list presentation", () => {
  it("turns generated acceptance names into readable labels without changing stored values", () => {
    expect(formatProjectName("L3-D Browser Acceptance 2026-10-18T08:55:02.438Z")).toBe("Browser review");
    expect(formatProjectName("L3-D Bike Sharing Leakage Acceptance Fresh 2026-10-17")).toBe("Bike Sharing leakage review");
    expect(formatProjectName("Bike Sharing · UI review")).toBe("Bike Sharing · UI review");
  });

  it("formats project dates as calendar dates and preserves invalid values", () => {
    const formatted = formatShortDate("2026-10-18T08:55:02.438Z");
    expect(formatted).toContain("2026");
    expect(formatted).not.toMatch(/[T:]\d/);
    expect(formatShortDate("not-a-date")).toBe("not-a-date");
    expect(formatShortDate(null)).toBe("—");
  });

  it("shortens generated upload filenames while preserving ordinary names", () => {
    expect(formatProjectDatasetName("d66836a9c7284aa194d7226ff3683c7f.csv")).toBe("Dataset d66836a9 · CSV");
    expect(formatProjectDatasetName("hour.csv")).toBe("hour.csv");
  });

  it("shows the furthest workflow stage supported by current-target evidence", () => {
    expect(projectWorkflowStatus({ currentTarget: "cnt" })).toBe("Draft");
    expect(projectWorkflowStatus({ currentTarget: "cnt", successfulEdaTarget: "casual" })).toBe("Draft");
    expect(projectWorkflowStatus({ currentTarget: "cnt", successfulEdaTarget: "cnt" })).toBe("EDA reviewed");
    expect(projectWorkflowStatus({
      currentTarget: "cnt",
      successfulEdaTarget: "cnt",
      currentPlanApproval: "approved",
      currentPlanTarget: "cnt",
      planIsCurrent: true,
    })).toBe("Plan approved");
  });

  it("does not call a pending, stale, or target-mismatched plan approved", () => {
    expect(projectWorkflowStatus({ currentTarget: "cnt", currentPlanApproval: "pending", currentPlanTarget: "cnt" })).toBe("Draft");
    expect(projectWorkflowStatus({ currentTarget: "cnt", currentPlanApproval: "approved", currentPlanTarget: "casual" })).toBe("Draft");
    expect(projectWorkflowStatus({ currentTarget: "cnt", currentPlanApproval: "approved", currentPlanTarget: "cnt", planIsCurrent: false })).toBe("Draft");
  });
});
