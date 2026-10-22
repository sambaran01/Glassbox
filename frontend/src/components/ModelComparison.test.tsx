import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModelComparison } from "./ModelComparison";
import { api, type FailureAnalysisOptions, type JobRecord, type JsonValue, type ModelComparisonReport, type ModelComparisonRun } from "../lib/api";

const experimentId = "EXP-2026-00001";
const baselineId = "a".repeat(32);
const candidateId = "b".repeat(32);
const comparisonId = "c".repeat(32);
const artifactTrust = {
  status: "Verified" as const,
  eligible_for_analysis: true,
  evidence_integrity: "present" as const,
  events: [],
  evidence_sha256: [],
};

function trainingJob(id: string): JobRecord {
  return {
    id,
    kind: "training",
    status: "SUCCEEDED",
    created_at: "2026-10-20T10:00:00Z",
    updated_at: "2026-10-20T10:01:00Z",
    attempts: 1,
    progress: null,
    failure_reason: null,
    cancel_requested: false,
  };
}

function trainingRun(id: string, runExperimentId = experimentId): ModelComparisonRun {
  return {
    ...trainingJob(id),
    experiment_id: runExperimentId,
  };
}

function evidence(jobId: string, runExperimentId = experimentId): FailureAnalysisOptions {
  return {
    schema_version: 1,
    policy_version: "glassbox.failure-feature-eligibility/1",
    experiment_id: runExperimentId,
    training_job_id: jobId,
    artifact_trust: artifactTrust,
    package_manifest_sha256: "a".repeat(64),
    model_name: jobId === baselineId ? "logistic" : "forest",
    estimator_class: jobId === baselineId ? "LogisticRegression" : "RandomForestClassifier",
    task: "binary_classification",
    target_name: "target",
    dataset_fingerprint: "3".repeat(64),
    schema_fingerprint: "9".repeat(64),
    approved_plan_sha256: "b".repeat(64),
    model_sha256: jobId === baselineId ? "1".repeat(64) : "4".repeat(64),
    split_identity: "5".repeat(64),
    split_assignments_sha256: "6".repeat(64),
    evaluation_partition: "validation",
    prediction_rows: 4,
    validation_partition_rows: 4,
    eligible_features: ["signal"],
    eligible_feature_count: 1,
    excluded_feature_count: 0,
    feature_selection_limit: 30,
    supported: true,
  };
}

const completedComparison: JobRecord = {
  ...trainingJob(comparisonId),
  kind: "model_comparison",
};

const report = {
  schema_version: 1,
  version: "glassbox.model-comparison/1",
  baseline: { estimator_class: "sklearn.linear_model.LogisticRegression", model_sha256: "1".repeat(64), approved_plan_sha256: "2".repeat(64), dataset_fingerprint: "3".repeat(64) },
  candidate: { estimator_class: "sklearn.ensemble.RandomForestClassifier", model_sha256: "4".repeat(64), approved_plan_sha256: "5".repeat(64), dataset_fingerprint: "3".repeat(64) },
  task: "binary_classification",
  compatibility: { outcome: "compatible_paired", reason_codes: ["exact_validation_population"], explanations: ["The held-out rows match by verified source identity."], baseline_only_rows: 0, candidate_only_rows: 0, aligned_rows: 4, disclosures: ["Approved plans differ."] },
  aggregate_metrics: { baseline_accuracy: 0.5, candidate_accuracy: 0.75, accuracy_delta_candidate_minus_baseline: 0.25, aligned_rows: 4 },
  classification: { label_order: ["no", "yes"], baseline_confusion_actual_rows_predicted_columns: [[1, 1], [1, 1]], candidate_confusion_actual_rows_predicted_columns: [[2, 0], [1, 1]], class_metrics: [], paired_correctness_transitions: { both_correct: 2, both_incorrect: 0, baseline_correct_candidate_incorrect: 0, baseline_incorrect_candidate_correct: 2 }, mcnemar: { exact_two_sided_p_value: 0.5 } },
  regression: null,
  segments: { status: "unsupported", reason: "No common F1-B segments were selected." },
  rows: [],
  alignment_sha256: "6".repeat(64),
  row_index_sha256: "7".repeat(64),
  report_sha256: "8".repeat(64),
  metric_definitions: { accuracy_delta: "candidate minus baseline" },
  limitations: ["Observed differences do not establish causal superiority."],
} as unknown as ModelComparisonReport;

function renderComparison(initialEntry = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter initialEntries={[initialEntry]}><QueryClientProvider client={client}><ModelComparison experimentId={experimentId} trainingJobs={[trainingJob(baselineId), trainingJob(candidateId)]} /></QueryClientProvider></MemoryRouter>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ModelComparison", () => {
  it("shows verified paired metrics, transitions, provenance, and row navigation", async () => {
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({ items: [trainingRun(baselineId), trainingRun(candidateId)], total: 2 });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [completedComparison], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(completedComparison);
    vi.spyOn(api, "result").mockResolvedValue({ job_id: comparisonId, artifact: report as unknown as JsonValue });
    vi.spyOn(api, "modelComparisonRows").mockResolvedValue({
      job_id: comparisonId,
      report_sha256: report.report_sha256,
      transition: null,
      segment_id: null,
      sort_by: "source_row_id",
      direction: "asc",
      offset: 0,
      limit: 25,
      total: 1,
      items: [{
        source_row_id: 11,
        baseline_evaluation_row_id: "a".repeat(64),
        candidate_evaluation_row_id: "b".repeat(64),
        baseline_evaluation_position: 1,
        candidate_evaluation_position: 1,
        actual: "yes",
        baseline_prediction: "no",
        candidate_prediction: "yes",
        transition: "baseline_incorrect_candidate_correct",
        baseline_probabilities: null,
        candidate_probabilities: null,
        baseline_absolute_error: null,
        candidate_absolute_error: null,
        improvement: null,
        residual_delta_candidate_minus_baseline: null,
        segment_ids: [],
      }],
    });
    vi.spyOn(api, "modelComparisonSegments").mockResolvedValue({ status: "unsupported", reason: "No shared segments." });

    const { container } = renderComparison();

    expect(await screen.findByText("compatible paired")).toBeInTheDocument();
    expect(container.querySelector(".comparison-transition-grid")).toHaveClass("failure-metric-grid");
    expect(screen.getByText("25.00%", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getAllByText("baseline incorrect candidate correct").length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText("11")).toBeInTheDocument();
    expect(screen.getAllByText(/LogisticRegression/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/candidate minus baseline/)).toBeInTheDocument();
  });

  it("rounds accuracy percentages at decimal half-hundredths consistently", async () => {
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({ items: [trainingRun(baselineId), trainingRun(candidateId)], total: 2 });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [completedComparison], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(completedComparison);
    vi.spyOn(api, "result").mockResolvedValue({
      job_id: comparisonId,
      artifact: {
        ...report,
        aggregate_metrics: {
          baseline_accuracy: 0.64125,
          candidate_accuracy: 0.91175,
          accuracy_delta_candidate_minus_baseline: 0.2705,
          aligned_rows: 20_000,
        },
      } as unknown as JsonValue,
    });
    vi.spyOn(api, "modelComparisonRows").mockResolvedValue({
      job_id: comparisonId,
      report_sha256: report.report_sha256,
      transition: null,
      segment_id: null,
      sort_by: "source_row_id",
      direction: "asc",
      offset: 0,
      limit: 25,
      total: 0,
      items: [],
    });
    vi.spyOn(api, "modelComparisonSegments").mockResolvedValue({ status: "unsupported", reason: "No shared segments." });

    renderComparison();

    expect(await screen.findByText("64.13%", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText("91.18%", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText("27.05%", { selector: "strong" })).toBeInTheDocument();
  });

  it("submits the selected runs through the durable API", async () => {
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({ items: [trainingRun(baselineId), trainingRun(candidateId)], total: 2 });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    const comparisons = vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "submitModelComparison").mockResolvedValue(completedComparison);
    renderComparison();

    const submit = await screen.findByRole("button", { name: "Compare verified models" });
    fireEvent.click(submit);

    await vi.waitFor(() => expect(api.submitModelComparison).toHaveBeenCalledWith(
      experimentId,
      baselineId,
      candidateId,
    ));
    expect(comparisons).toHaveBeenCalledWith(experimentId, baselineId, candidateId, expect.anything());
  });

  it("restores the selected run pair and report after a refresh", async () => {
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({ items: [trainingRun(baselineId), trainingRun(candidateId)], total: 2 });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [completedComparison], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(completedComparison);
    vi.spyOn(api, "result").mockResolvedValue({ job_id: comparisonId, artifact: report as unknown as JsonValue });
    renderComparison(`/?comparison_baseline=${baselineId}&comparison_candidate=${candidateId}&comparison_job=${comparisonId}`);

    expect(await screen.findByRole("combobox", { name: "Baseline model" })).toHaveValue(baselineId);
    expect(screen.getByRole("combobox", { name: "Candidate model" })).toHaveValue(candidateId);
    expect(await screen.findByText("compatible paired")).toBeInTheDocument();
    expect(screen.getByText("Verified report · 8888888888888888888888888888888888888888888888888888888888888888")).toBeInTheDocument();
  });

  it("filters the verified row explorer from a selected outcome segment", async () => {
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({ items: [trainingRun(baselineId), trainingRun(candidateId)], total: 2 });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    const segmentId = "9".repeat(64);
    const segmentedReport = {
      ...report,
      segments: { status: "available", matching_segment_count: 1, items: [{
        segment_id: segmentId,
        dimensions: [{ feature: "signal", kind: "numeric_range", lower: 10, upper: 20 }],
        metric: "error_rate",
        support: 3,
        complement_support: 1,
        baseline: 0.66,
        candidate: 0.33,
        delta_candidate_minus_baseline: -0.33,
        paired_row_counts: { improved: 1, regressed: 0, unchanged: 2 },
        paired_uncertainty: { status: "available", interval: [-0.6, 0.1] },
      }] },
    } as unknown as ModelComparisonReport;
    vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [completedComparison], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(completedComparison);
    vi.spyOn(api, "result").mockResolvedValue({ job_id: comparisonId, artifact: segmentedReport as unknown as JsonValue });
    const rows = vi.spyOn(api, "modelComparisonRows").mockResolvedValue({
      job_id: comparisonId,
      report_sha256: segmentedReport.report_sha256,
      transition: null,
      segment_id: segmentId,
      sort_by: "source_row_id",
      direction: "asc",
      offset: 0,
      limit: 25,
      total: 0,
      items: [],
    });
    vi.spyOn(api, "modelComparisonSegments").mockResolvedValue(segmentedReport.segments as unknown as Record<string, JsonValue>);

    renderComparison();
    fireEvent.click(await screen.findByRole("button", { name: "Inspect paired rows in segment 1" }));

    await vi.waitFor(() => expect(rows).toHaveBeenLastCalledWith(
      comparisonId,
      expect.objectContaining({ segment_id: segmentId }),
      expect.anything(),
    ));
    expect(screen.getByText(/filtered to the selected exploratory segment/i)).toBeInTheDocument();
  });

  it("allows a genuinely trained candidate from a different experiment", async () => {
    const candidateExperimentId = "EXP-2026-00002";
    vi.spyOn(api, "modelComparisonRuns").mockResolvedValue({
      items: [trainingRun(baselineId), trainingRun(candidateId, candidateExperimentId)],
      total: 2,
    });
    vi.spyOn(api, "failureAnalysisOptions").mockImplementation(async (exp, id) => evidence(id, exp));
    const comparisons = vi.spyOn(api, "modelComparisons").mockResolvedValue({ items: [], total: 0 });
    const submit = vi.spyOn(api, "submitModelComparison").mockResolvedValue(completedComparison);
    renderComparison();

    fireEvent.click(await screen.findByRole("button", { name: "Compare verified models" }));

    await vi.waitFor(() => expect(submit).toHaveBeenCalledWith(
      experimentId,
      baselineId,
      candidateId,
    ));
    expect(comparisons).toHaveBeenCalledWith(
      experimentId,
      baselineId,
      candidateId,
      expect.anything(),
    );
    expect(screen.getByText(/Candidate: forest · RandomForestClassifier.*EXP-2026-00002/)).toBeInTheDocument();
  });
});
