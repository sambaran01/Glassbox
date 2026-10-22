export type ProjectWorkflowStatus = "Draft" | "EDA reviewed" | "Plan approved" | "Running" | "Failed";
export type ProjectWorkflowStepState = "pending" | "running" | "complete" | "failed";
export type ProjectWorkflowJobStatus = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "TIMED_OUT" | "CANCELLED";

export interface ProjectWorkflowEvidence {
  currentTarget: string | null;
  successfulEdaTarget?: string | null;
  currentPlanApproval?: "pending" | "approved" | null;
  currentPlanTarget?: string | null;
  planIsCurrent?: boolean;
  hasActiveWorkflowJob?: boolean;
  activeWorkflowJobKind?: "eda" | "plan" | "training" | null;
  latestWorkflowJobStatus?: ProjectWorkflowJobStatus | null;
  edaJobStatus?: ProjectWorkflowJobStatus | null;
  planJobStatus?: ProjectWorkflowJobStatus | null;
  trainingJobStatus?: ProjectWorkflowJobStatus | null;
  trainingIsVerifiedForCurrentPlan?: boolean;
}

export interface ProjectWorkflowSummary {
  status: ProjectWorkflowStatus;
  steps: {
    eda: ProjectWorkflowStepState;
    plan: ProjectWorkflowStepState;
    training: ProjectWorkflowStepState;
  };
}

export function projectWorkflowSummary(evidence: ProjectWorkflowEvidence): ProjectWorkflowSummary {
  const edaReviewed = evidence.successfulEdaTarget !== undefined
    && evidence.successfulEdaTarget === evidence.currentTarget;
  const planApproved = evidence.planIsCurrent === true
    && evidence.currentPlanApproval === "approved"
    && evidence.currentPlanTarget === evidence.currentTarget;
  const trainingVerified = planApproved && evidence.trainingIsVerifiedForCurrentPlan === true;

  const status: ProjectWorkflowStatus = evidence.hasActiveWorkflowJob
    ? "Running"
    : evidence.latestWorkflowJobStatus === "FAILED" || evidence.latestWorkflowJobStatus === "TIMED_OUT"
      ? "Failed"
      : planApproved
        ? "Plan approved"
        : edaReviewed
          ? "EDA reviewed"
          : "Draft";

  return {
    status,
    steps: {
      eda: stepState(evidence.edaJobStatus, edaReviewed),
      plan: stepState(evidence.planJobStatus, planApproved),
      training: stepState(evidence.trainingJobStatus, trainingVerified),
    },
  };
}

function stepState(status: ProjectWorkflowJobStatus | null | undefined, completed: boolean): ProjectWorkflowStepState {
  if (completed) return "complete";
  if (status === "QUEUED" || status === "RUNNING") return "running";
  if (status === "FAILED" || status === "TIMED_OUT") return "failed";
  return "pending";
}
