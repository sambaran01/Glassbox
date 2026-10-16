import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EdaReport } from "./EdaReport";

const longColumn = "customer_region_with_a_deliberately_long_identifier_for_layout_regression";
const longCategory = "A regional category value with enough words to verify that normal word boundaries remain readable on narrow layouts";

const report = {
  schema_version: 1,
  target: "target",
  dataset_profile: { rows: 120, columns: 3 },
  classifications: {
    [longColumn]: {
      role: "CATEGORICAL",
      confidence: 0.9,
      reasons: ["String column is within the low-cardinality limit"],
      evidence: { distinct_count: 2, distinct_is_exact: true, dtype: "VARCHAR" },
      recommend_exclude: false,
      overridden: false,
    },
    feature: {
      role: "NUMERICAL",
      confidence: 0.85,
      reasons: ["Numeric logical type"],
      evidence: { distinct_count: 33, distinct_is_exact: false },
      recommend_exclude: false,
      overridden: false,
    },
    target: { role: "TARGET", confidence: 1, reasons: ["Explicit target"], evidence: { distinct_count: 2 } },
  },
  ledger: [{
    run_id: "run-1",
    seq: 2,
    stage: "classification",
    subject: longColumn,
    decision: "role=CATEGORICAL",
    reasons: ["String column is within the low-cardinality limit"],
    evidence: { distinct_count: 2, date_parse_ratio: 0 },
    confidence: 0.9,
    alternatives: ["TEXT"],
    timestamp: "2026-10-16T12:00:00Z",
  }],
  results: [
    {
      analyzer: "numerical",
      status: "SUCCESS",
      mode: "STREAMING",
      columns_analyzed: 1,
      columns: {
        feature: {
          dtype: "DOUBLE",
          mean: 42.75,
          std: 6.2,
          quantiles: { "0.25": 38, "0.5": 42.5, "0.75": 47 },
          quantiles_approximate: false,
          histogram: { counts: [2, 6, 4, 8] },
          zero_share: 0,
          outliers_1_5_iqr: { above: 1, below: 0, share: 0.01 },
        },
      },
      findings: [],
    },
    {
      analyzer: "categorical",
      status: "SUCCESS",
      mode: "EXACT",
      columns_analyzed: 1,
      columns: {
        [longColumn]: {
          dtype: "VARCHAR",
          distinct_count: 2,
          null_pct: 0.025,
          normalized_entropy: 0.78,
          rare_level_count: 0,
          rare_rows: 0,
          top_values: [{ value: longCategory, count: 90 }, { value: "Other", count: 27 }],
        },
      },
      findings: [],
    },
    {
      analyzer: "quality",
      status: "SUCCESS",
      mode: "EXACT",
      columns_analyzed: 3,
      columns: {
        __dataset__: { rows: 120, columns: 3, duplicate_rows: 1 },
        [longColumn]: { dtype: "VARCHAR", null_count: 3, null_pct: 0.025, distinct_count: 2, constant: false, identifier_like: false },
        feature: { dtype: "DOUBLE", null_count: 0, null_pct: 0, distinct_count: 33, constant: false, identifier_like: false },
        target: { dtype: "VARCHAR", null_count: 0, null_pct: 0, distinct_count: 2, constant: false, identifier_like: false },
      },
      findings: [],
    },
    {
      analyzer: "target",
      status: "SUCCESS",
      mode: "EXACT",
      columns_analyzed: 1,
      columns: { target: { task: "binary_classification", valid_target_rows: 120, missing_target_count: 0, class_counts: { positive: 63, negative: 57 } } },
      findings: [],
    },
    {
      analyzer: "correlation",
      status: "SUCCESS",
      mode: "EXACT",
      columns_analyzed: 2,
      columns: { associations: { items: [{ left: "feature", right: "target", measure: "point_biserial", value: 0.61, pairwise_rows: 120, mode: "EXACT" }] } },
      findings: [],
    },
    {
      analyzer: "leakage",
      status: "WARNING",
      mode: "SAMPLED",
      columns_analyzed: 1,
      columns: {},
      findings: [{ code: "suspicious_leakage_signal", severity: "CRITICAL", columns: [longColumn], message: "Review this column before model planning.", recommendation: "Confirm the feature exists before outcome time." }],
    },
  ],
};

describe("EDA report", () => {
  it("renders analyzer evidence as readable sections and structured column details", () => {
    render(<EdaReport value={report} />);

    expect(screen.getByRole("heading", { name: "Dataset overview" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "EDA column profile" })).toBeInTheDocument();
    expect(screen.getByText("Duplicate rows")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recorded associations" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Decision Ledger" })).toBeInTheDocument();
    expect(screen.getAllByText("Review this column before model planning.").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: longColumn }));
    expect(screen.getAllByRole("heading", { name: longColumn }).length).toBeGreaterThan(0);
    expect(screen.getByText("Distinct values")).toBeInTheDocument();
    expect(screen.getAllByText(longCategory).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "feature" }));
    expect(screen.getByText("Mean").parentElement).toHaveTextContent("42.75");
    expect(screen.getByText("Numeric profile")).toBeInTheDocument();
  });

  it("shows an honest empty report when structured analyzer output is missing", () => {
    render(<EdaReport value={{ job_id: "eda-1", artifact: null }} />);
    expect(screen.getByText("This job did not return a structured EDA report. No profile values are available to display.")).toBeInTheDocument();
  });
});
