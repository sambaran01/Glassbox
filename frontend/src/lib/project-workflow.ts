export type ProjectWorkflowStatus = "Draft" | "EDA reviewed" | "Plan approved";

export interface ProjectWorkflowEvidence {
  currentTarget: string | null;
  successfulEdaTarget?: string | null;
  currentPlanApproval?: "pending" | "approved" | null;
  currentPlanTarget?: string | null;
  planIsCurrent?: boolean;
}

export function projectWorkflowStatus(evidence: ProjectWorkflowEvidence): ProjectWorkflowStatus {
  const currentPlanApproved = evidence.planIsCurrent === true
    && evidence.currentPlanApproval === "approved"
    && evidence.currentPlanTarget === evidence.currentTarget;
  if (currentPlanApproved) return "Plan approved";

  if (evidence.successfulEdaTarget !== undefined && evidence.successfulEdaTarget === evidence.currentTarget) {
    return "EDA reviewed";
  }
  return "Draft";
}
