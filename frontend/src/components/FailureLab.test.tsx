import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FailureLab } from "./FailureLab";
import {
  api,
  type FailureAnalysisReport,
  type JobRecord,
  type JsonValue,
} from "../lib/api";

const experimentId = "EXP-2026-00001";
const trainingJobId = "a".repeat(32);
const analysisJobId = "b".repeat(32);
const artifactTrust = {
  status: "Verified" as const,
  eligible_for_analysis: true,
  evidence_integrity: "present" as const,
  events: [],
  evidence_sha256: [],
};

const trainingJob: JobRecord = {
  id: trainingJobId,
  kind: "training",
  status: "SUCCEEDED",
  created_at: "2026-10-20T10:00:00Z",
  updated_at: "2026-10-20T10:01:00Z",
  attempts: 1,
  progress: null,
  failure_reason: null,
  cancel_requested: false,
};

const analysisJob: JobRecord = {
  ...trainingJob,
  id: analysisJobId,
  kind: "failure_analysis",
};

const report: FailureAnalysisReport = {
  schema_version: 1,
  evidence_identity: {
    package_manifest_sha256: "1".repeat(64),
    evaluation_manifest_sha256: "2".repeat(64),
    prediction_sha256: "3".repeat(64),
    dataset_fingerprint: "4".repeat(64),
    schema_fingerprint: "5".repeat(64),
    approved_plan_identity: "6".repeat(64),
    approved_plan_sha256: "7".repeat(64),
    model_sha256: "8".repeat(64),
    generated_source_sha256: "9".repeat(64),
    split_identity: "a".repeat(64),
    split_assignments_sha256: "b".repeat(64),
    experiment_id: experimentId,
    model_name: "logistic",
    estimator_class: "LogisticRegression",
    task: "binary_classification",
    training_mode: "IN_MEMORY",
    evaluation_partition: "validation",
  },
  analysis_config: {
    min_cohort_rows: 2,
    max_findings: 5,
    max_features: 1,
    max_pairwise_intersections: 0,
    confidence_threshold: 0.9,
    excluded_features: ["customerEmail"],
  },
  task: "binary_classification",
  global_metrics: {
    evidence_kind: "verified_descriptive",
    evaluation_rows: 2,
    correct_predictions: 1,
    errors: 1,
    accuracy: 0.5,
    error_rate: 0.5,
    binary_positive_class: "yes",
    false_positives: 0,
    false_negatives: 1,
    confusion_matrix: {
      label_order: ["no", "yes"],
      actual_rows_predicted_columns: [[1, 0], [1, 0]],
    },
  },
  class_analysis: [
    { label: "no", support: 1, predicted_count: 2, true_positive: 1, errors: 0, precision: 0.5, recall: 1, f1: 2 / 3 },
    { label: "yes", support: 1, predicted_count: 0, true_positive: 0, errors: 1, precision: null, recall: 0, f1: null },
  ],
  regression_analysis: null,
  confidence_analysis: {
    status: "available",
    reason: null,
    predicted_confidence_correct: { mean: 0.8 },
    predicted_confidence_incorrect: { mean: 0.95 },
    true_class_probability_mean: 0.525,
    high_confidence_threshold: 0.9,
    high_confidence_error_count: 1,
    high_confidence_error_rate: 1,
    brier_score: 0.1,
    brier_positive_class: "yes",
    expected_calibration_error: 0.1,
    calibration_bins: [
      { lower: 0.9, upper: 1, rows: 1, mean_confidence: 0.95, accuracy: 0 },
    ],
  },
  cohort_findings: [
    {
      finding_id: "c".repeat(64),
      dimensions: [{ feature: "signal", kind: "numeric_range", lower: 40, upper: 80, upper_inclusive: true }],
      metric: "error_rate",
      cohort_rows: 2,
      evaluation_fraction: 1,
      performance: 0.5,
      complement_rows: 0,
      complement_performance: 0,
      overall_baseline: 0.5,
      absolute_difference: 0.5,
      relative_difference: 1,
      performance_interval_95: [0.1, 0.9],
      complement_interval_95: [0, 0],
      difference_interval_95: [0.1, 0.9],
      minimum_support_met: true,
      p_value: 0.5,
      adjusted_p_value: null,
      statistical_status: "exploratory",
      evidence_kind: "exploratory_association",
      description: "Observed error rate is 50.0% for 2 held-out rows.",
      representative_evaluation_row_ids: ["d".repeat(64)],
    },
  ],
  representative_failures: [
    {
      evaluation_row_id: "d".repeat(64),
      source_row_id: 314,
      evaluation_position: 0,
      actual: "yes",
      predicted: "no",
      reason: "high_confidence_error",
      confidence: 0.95,
      absolute_error: null,
      cohort_finding_id: "c".repeat(64),
    },
  ],
  limitations: ["Cohort findings are descriptive and do not establish causation."],
  provenance: { engine_version: "glassbox.failure-analysis/1" },
  report_hash: "e".repeat(64),
};

function renderFailureLab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <FailureLab experimentId={experimentId} trainingJobs={[trainingJob]} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("FailureLab", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders a verified report, bounded cohorts, row references, and provenance", async () => {
    vi.spyOn(api, "failureAnalysisOptions").mockResolvedValue({
      schema_version: 1,
      policy_version: "glassbox.failure-feature-eligibility/1",
      experiment_id: experimentId,
      training_job_id: trainingJobId,
      artifact_trust: artifactTrust,
      package_manifest_sha256: "1".repeat(64),
      eligible_features: ["signal"],
      eligible_feature_count: 1,
      excluded_feature_count: 5,
      feature_selection_limit: 30,
      supported: true,
    });
    vi.spyOn(api, "failureAnalysisJobs").mockResolvedValue({ items: [analysisJob], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(analysisJob);
    vi.spyOn(api, "result").mockResolvedValue({
      job_id: analysisJobId,
      artifact: report as unknown as JsonValue,
    });

    renderFailureLab();

    expect(await screen.findByRole("heading", { name: "Failure overview" })).toBeInTheDocument();
    expect(screen.getAllByText("50.0%", { exact: true }).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Cohort explorer" })).toBeInTheDocument();
    expect(screen.getAllByText(/signal ∈/).length).toBeGreaterThan(0);
    expect(screen.getByText("314")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Provenance and verification" })).toBeInTheDocument();
    expect(screen.getByText(/Verified held-out evidence/)).toBeInTheDocument();
    expect(screen.getByText(/do not show that a feature caused an error/)).toBeInTheDocument();
    expect(screen.queryByText("customerEmail")).not.toBeInTheDocument();
  });

  it("allows only the server-returned eligible feature set to be submitted", async () => {
    vi.spyOn(api, "failureAnalysisOptions").mockResolvedValue({
      schema_version: 1,
      policy_version: "glassbox.failure-feature-eligibility/1",
      experiment_id: experimentId,
      training_job_id: trainingJobId,
      artifact_trust: artifactTrust,
      package_manifest_sha256: "1".repeat(64),
      eligible_features: ["signal"],
      eligible_feature_count: 1,
      excluded_feature_count: 1,
      feature_selection_limit: 30,
      supported: true,
    });
    vi.spyOn(api, "failureAnalysisJobs").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "job").mockResolvedValue({ ...analysisJob, status: "QUEUED" });
    const submit = vi.spyOn(api, "submitFailureAnalysis").mockResolvedValue({
      ...analysisJob,
      status: "QUEUED",
    });

    renderFailureLab();
    const button = await screen.findByRole("button", { name: "Analyze verified predictions" });
    fireEvent.click(button);

    await waitFor(() => expect(submit).toHaveBeenCalled());
    expect(submit).toHaveBeenCalledWith(
      experimentId,
      expect.objectContaining({
        training_job_id: trainingJobId,
        selected_features: ["signal"],
      }),
      expect.any(String),
    );
  });

  it("renders regression residual summaries and marks probabilities inapplicable", async () => {
    const metrics: Record<string, JsonValue> = {
      evidence_kind: "verified_descriptive",
      evaluation_rows: 2,
      mae: 1.5,
      rmse: 2,
      residual_bias_predicted_minus_actual: -0.5,
      underprediction_count: 1,
      overprediction_count: 1,
      exact_prediction_count: 0,
      absolute_error_quantiles: { "0.5": 1.5, "0.95": 2 },
      constant_target: false,
    };
    const regressionReport: FailureAnalysisReport = {
      ...report,
      evidence_identity: {
        ...report.evidence_identity,
        estimator_class: "Ridge",
        task: "regression",
      },
      task: "regression",
      global_metrics: metrics,
      class_analysis: [],
      regression_analysis: metrics,
      confidence_analysis: {
        status: "not_applicable",
        reason: "Regression predictions do not contain class probabilities.",
      },
      cohort_findings: [],
      representative_failures: [],
    };
    vi.spyOn(api, "failureAnalysisOptions").mockResolvedValue({
      schema_version: 1,
      policy_version: "glassbox.failure-feature-eligibility/1",
      experiment_id: experimentId,
      training_job_id: trainingJobId,
      artifact_trust: artifactTrust,
      package_manifest_sha256: "1".repeat(64),
      eligible_features: [],
      eligible_feature_count: 0,
      excluded_feature_count: 0,
      feature_selection_limit: 30,
      supported: true,
    });
    vi.spyOn(api, "failureAnalysisJobs").mockResolvedValue({ items: [analysisJob], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue({ ...analysisJob, status: "SUCCEEDED" });
    vi.spyOn(api, "result").mockResolvedValue({
      job_id: analysisJobId,
      artifact: regressionReport as unknown as JsonValue,
    });

    renderFailureLab();

    expect(await screen.findByRole("heading", { name: "Residual distribution" })).toBeInTheDocument();
    expect(screen.getByText("Absolute-error quantiles")).toBeInTheDocument();
    expect(screen.getByText("50.0%")).toBeInTheDocument();
    expect(screen.getByText("95.0%")).toBeInTheDocument();
    expect(screen.getAllByText("1.5")).toHaveLength(2);
    expect(screen.getByText("Probability analysis is not_applicable: Regression predictions do not contain class probabilities.")).toBeInTheDocument();
  });
});
