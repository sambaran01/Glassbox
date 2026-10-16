import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModelDiagnostics } from "./ModelDiagnostics";

const report = {
  schema_version: 1,
  provenance: {
    dataset_identity: "a".repeat(64),
    schema_identity: "b".repeat(64),
    experiment_identity: "EXP-2026-00001",
    approved_plan_identity: "c".repeat(64),
    model_identity: "random_forest",
    training_job_identity: "job-1",
    task: "binary_classification",
    training_mode: "IN_MEMORY",
    metric_definitions: { primary_metric: "accuracy", metric_direction: "maximize" },
  },
  split: {
    strategy: "stratified",
    seed: 7,
    counts: { original: 10, eligible: 10, excluded: 0, train: 6, validation: 2, test: 2, omitted: 0 },
    percentages: { train: 60, validation: 20, test: 20, omitted: 0 },
    class_distribution: { train: { no: 3, yes: 3 }, validation: { no: 1, yes: 1 }, test: { no: 1, yes: 1 } },
    leakage_checks: { status: "not_performed", reason: "No row overlap audit was run." },
  },
  partitions: {
    train: { status: "sampled", rows: 6, source_partition_rows: 6, metrics: { accuracy: 1 }, classification: null, regression: null },
    validation: { status: "exact", rows: 2, metrics: { accuracy: 0.5, f1: 0.5 }, classification: { status: "available", rows: 2, class_labels: ["no", "yes"], matrix: [[1, 0], [1, 0]], per_class: [{ label: "no", support: 1, precision: 0.5, recall: 1, f1: 0.67 }, { label: "yes", support: 1, precision: null, recall: 0, f1: null }] }, regression: null },
    test: { status: "exact", rows: 2, metrics: { accuracy: 1 }, classification: { status: "available", rows: 2, class_labels: ["no", "yes"], matrix: [[1, 0], [0, 1]], per_class: [{ label: "no", support: 1, precision: 1, recall: 1, f1: 1 }, { label: "yes", support: 1, precision: 1, recall: 1, f1: 1 }] }, regression: null },
  },
  learning_curve: { status: "available", metric: "accuracy", scope: "recorded during fit", best_iteration: 3, series: [{ partition: "validation", metric: "accuracy", iterations: [1, 2, 3], values: [0.5, 0.75, 0.75] }] },
  generalization: { assessment: "possible_overfitting", metric: "accuracy", generalization_gap: 0.5, baseline_validation: 0.5, explanation: "Measured train-to-validation gap." },
  feature_importance: { status: "available", method: "impurity_decrease", feature_space: "transformed_features", total_features: 1, truncated_inline: false, entries: [{ feature: "numeric__value", value: 0.8, rank: 1 }] },
  warnings: [],
};

function query(overrides: Record<string, unknown> = {}): UseQueryResult<unknown, Error> {
  return {
    data: report,
    error: null,
    isPending: false,
    isFetching: false,
    fetchStatus: "idle",
    refetch: vi.fn(),
    ...overrides,
  } as unknown as UseQueryResult<unknown, Error>;
}

describe("ModelDiagnostics", () => {
  afterEach(cleanup);

  it("renders measured partitions, explanations, and accessible charts", () => {
    render(<ModelDiagnostics jobId="job-1" available query={query()} />);

    expect(screen.getByRole("heading", { name: "Model diagnostics" })).toBeInTheDocument();
    expect(screen.getByText("Eligible 10 / 10 rows")).toBeInTheDocument();
    expect(screen.getByText(/no row overlap audit was run/i)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /learning curve/i })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /validation confusion matrix/i })).toBeInTheDocument();
    expect(screen.getByText("numeric__value")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download report" })).toHaveAttribute("href", expect.stringContaining("/artifacts/diagnostics"));
  });

  it("switches the confusion matrix to the final test partition", () => {
    render(<ModelDiagnostics jobId="job-1" available query={query()} />);

    fireEvent.click(screen.getByRole("button", { name: "test" }));

    expect(screen.getByRole("table", { name: /test confusion matrix/i })).toBeInTheDocument();
    expect(screen.getByText(/matrix uses the exact test partition \(2 rows\)/i)).toBeInTheDocument();
  });

  it("shows the matrix limit reason and class metrics for high-cardinality output", () => {
    const highCardinalityReport = {
      ...report,
      partitions: {
        ...report.partitions,
        test: {
          ...report.partitions.test,
          classification: {
            status: "matrix_unavailable",
            rows: 2,
            source_partition_rows: 2,
            partition_scope: "exact_partition",
            class_labels: ["no", "yes"],
            reason: "The interactive matrix is limited to 50 classes.",
            per_class: report.partitions.test.classification.per_class,
          },
        },
      },
    };
    render(<ModelDiagnostics jobId="job-1" available query={query({ data: highCardinalityReport })} />);

    fireEvent.click(screen.getByRole("button", { name: "test" }));

    expect(screen.getByText("The interactive matrix is limited to 50 classes.")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /per-class support and metrics/i })).toBeInTheDocument();
  });

  it("does not reconstruct diagnostics for older packages", () => {
    render(<ModelDiagnostics jobId="job-1" available={false} query={query()} />);

    expect(screen.getByText("Diagnostics not recorded")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Learning curve" })).not.toBeInTheDocument();
  });

  it("shows a loading state only during an active diagnostics request", () => {
    render(<ModelDiagnostics jobId="job-1" available query={query({ data: undefined, isPending: true, isFetching: true, fetchStatus: "fetching" })} />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading manifest-verified model diagnostics");
  });

  it("offers a retry when the verified artifact request fails", () => {
    const refetch = vi.fn();
    render(<ModelDiagnostics jobId="job-1" available query={query({ data: undefined, error: new Error("artifact unavailable"), refetch })} />);

    expect(screen.getByRole("alert")).toHaveTextContent("artifact unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("shows regression plots with truthful sample scope", () => {
    const regressionReport = {
      ...report,
      provenance: { ...report.provenance, task: "regression" },
      partitions: {
        ...report.partitions,
        train: { ...report.partitions.train, metrics: { rmse: 0.4 } },
        validation: {
          ...report.partitions.validation,
          metrics: { mae: 0.5, rmse: 0.8, r2: 0.75 },
          classification: null,
          regression: {
            status: "available",
            rows: 2,
            source_partition_rows: 2,
            partition_scope: "exact_partition",
            mean_residual: 0.1,
            mean_absolute_residual: 0.5,
            rmse: 0.8,
            histogram: { counts: [1, 1], edges: [-1, 0, 1], sample_size: 2, total_rows: 2 },
            sample: { sample_size: 2, total_rows: 2, points: [{ actual: 1, predicted: 0.5, residual: 0.5 }, { actual: 2, predicted: 2.1, residual: -0.1 }] },
          },
        },
        test: { ...report.partitions.test, classification: null, regression: null },
      },
      split: { ...report.split, class_distribution: {} },
    };

    render(<ModelDiagnostics jobId="job-regression" available query={query({ data: regressionReport })} />);

    expect(screen.getByRole("heading", { name: "Actual vs predicted" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /actual versus predicted/i })).toBeInTheDocument();
    expect(screen.getByText(/exact chunked calculations over the full partition/i)).toBeInTheDocument();
  });

  it("states when the estimator did not persist a native learning curve", () => {
    const noCurve = { ...report, learning_curve: { status: "unavailable", reason: "No iteration history was returned." } };
    render(<ModelDiagnostics jobId="job-1" available query={query({ data: noCurve })} />);

    expect(screen.getByText("No iteration history was returned.")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /learning curve/i })).not.toBeInTheDocument();
  });
});
