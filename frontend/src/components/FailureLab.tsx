import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api, type FailureAnalysisCohort, type FailureAnalysisReport, type JobRecord, type JsonValue } from "../lib/api";
import { useJob } from "../hooks/useJob";
import { Button, EmptyState, ErrorNotice, Loading, StatusBadge } from "./ui";
import { ModelComparison } from "./ModelComparison";
import { ImprovementAdvisor } from "./ImprovementAdvisor";
import "./failure-lab.css";

const DEFAULT_CONTROLS = {
  min_cohort_rows: 30,
  max_findings: 20,
  max_examples: 30,
  max_numeric_bins: 5,
  max_categorical_values: 8,
  max_pairwise_intersections: 0,
  confidence_threshold: 0.9,
  significance_alpha: 0.05,
};

function objectValue(value: JsonValue | undefined): Record<string, JsonValue> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value : null;
}

function display(value: JsonValue | undefined): string {
  if (value === null || value === undefined || value === "") return "Not recorded";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof value === "string" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function numberValue(value: JsonValue | undefined): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatPercent(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

function reportFrom(value: JsonValue | undefined): FailureAnalysisReport | null {
  if (!objectValue(value)) return null;
  return value as unknown as FailureAnalysisReport;
}

function statusCopy(error: unknown): string {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : "The request failed.";
  if (error.status === 409) return "This package has no supported verified held-out evidence, or its evidence changed. Refresh the experiment and inspect the package verification status.";
  return error.message;
}

function orderedTrainingJobs(jobs: JobRecord[]): JobRecord[] {
  return jobs.filter((job) => job.kind === "training" && job.status === "SUCCEEDED");
}

function metricCards(report: FailureAnalysisReport): [string, string][] {
  const metrics = report.global_metrics;
  if (report.task === "regression") {
    const cards: [string, string][] = [
      ["Held-out rows", display(metrics.evaluation_rows)],
      ["Mean absolute error", display(metrics.mae)],
      ["Root mean squared error", display(metrics.rmse)],
      ["Residual bias · predicted − actual", display(metrics.residual_bias_predicted_minus_actual)],
    ];
    return cards;
  }
  const cards: [string, string][] = [
    ["Held-out rows", display(metrics.evaluation_rows)],
    ["Accuracy", formatPercent(numberValue(metrics.accuracy))],
    ["Observed error rate", formatPercent(numberValue(metrics.error_rate))],
    ["Observed errors", display(metrics.errors)],
  ];
  if (report.task === "binary_classification") {
    cards.push(
      ["False positives", display(metrics.false_positives)],
      ["False negatives", display(metrics.false_negatives)],
    );
  }
  return cards;
}

function ConfusionMatrix({ report }: { report: FailureAnalysisReport }) {
  if (report.task === "regression") {
    const metrics = report.global_metrics;
    const quantiles = Object.entries(objectValue(metrics.absolute_error_quantiles) ?? {})
      .map(([quantile, value]) => ({ quantile: Number(quantile), value }))
      .filter((item) => Number.isFinite(item.quantile) && item.quantile >= 0 && item.quantile <= 1 && typeof item.value === "number")
      .sort((left, right) => left.quantile - right.quantile);
    return <div className="failure-residual-summary">
      <dl><dt>Underprediction</dt><dd>{display(metrics.underprediction_count)}</dd></dl>
      <dl><dt>Exact predictions</dt><dd>{display(metrics.exact_prediction_count)}</dd></dl>
      <dl><dt>Overprediction</dt><dd>{display(metrics.overprediction_count)}</dd></dl>
      <div className="failure-json-summary"><strong>Absolute-error quantiles</strong>
        {quantiles.length > 0 ? <dl className="failure-quantile-list">{quantiles.map(({ quantile, value }) => <div key={quantile}><dt>{formatPercent(quantile)}</dt><dd>{display(value)}</dd></div>)}</dl> : <p className="failure-note">Not recorded</p>}
      </div>
      <p className="failure-note">Residual bias is predicted minus actual. Positive values indicate average overprediction.</p>
    </div>;
  }
  const confusion = objectValue(report.global_metrics.confusion_matrix);
  const labels = Array.isArray(confusion?.label_order) ? confusion.label_order : [];
  const matrix = Array.isArray(confusion?.actual_rows_predicted_columns) ? confusion.actual_rows_predicted_columns : [];
  if (!labels.length || matrix.length !== labels.length) return <EmptyState title="Confusion matrix unavailable" description="The verified report did not contain a reconciled classification matrix." />;
  return <div className="failure-table-scroll"><table className="failure-matrix"><caption>Rows are actual labels; columns are predicted labels.</caption><thead><tr><th scope="col">Actual ↓ / Predicted →</th>{labels.map((label, index) => <th scope="col" key={index}>{display(label)}</th>)}</tr></thead><tbody>{matrix.map((row, rowIndex) => <tr key={rowIndex}><th scope="row">{display(labels[rowIndex])}</th>{(Array.isArray(row) ? row : []).map((count, columnIndex) => <td key={columnIndex}>{display(count)}</td>)}</tr>)}</tbody></table>
    <div className="failure-table-scroll"><table className="failure-class-table"><thead><tr><th>Class</th><th>Support</th><th>Precision</th><th>Recall</th><th>F1</th><th>Errors</th></tr></thead><tbody>{report.class_analysis.map((item, index) => <tr key={`${String(item.label)}-${index}`}><th scope="row">{display(item.label)}</th><td>{item.support}</td><td>{formatPercent(item.precision)}</td><td>{formatPercent(item.recall)}</td><td>{formatPercent(item.f1)}</td><td>{item.errors}</td></tr>)}</tbody></table></div>
  </div>;
}

function ConfidencePanel({ report }: { report: FailureAnalysisReport }) {
  const confidence = report.confidence_analysis;
  const status = typeof confidence.status === "string" ? confidence.status : "unsupported";
  const reason = typeof confidence.reason === "string"
    ? confidence.reason
    : "the report does not contain verified model-produced probabilities";
  if (status !== "available") return <p className="failure-note">Probability analysis is {status}: {reason}</p>;
  const bins = Array.isArray(confidence.calibration_bins) ? confidence.calibration_bins.map(objectValue).filter((item): item is Record<string, JsonValue> => item !== null) : [];
  return <>
    <div className="failure-metric-grid failure-metric-grid-compact">
      <Metric label="High-confidence errors" value={display(confidence.high_confidence_error_count)} />
      <Metric label="High-confidence threshold" value={formatPercent(numberValue(confidence.high_confidence_threshold))} />
      <Metric label="Brier score" value={display(confidence.brier_score)} />
      <Metric label="Expected calibration error" value={display(confidence.expected_calibration_error)} />
      <Metric label="Mean true-class probability" value={display(confidence.true_class_probability_mean)} />
    </div>
    {bins.length > 0 && <div className="failure-table-scroll"><table className="failure-calibration-table"><caption>Fixed equal-width top-label confidence bins; descriptive on this validation sample.</caption><thead><tr><th>Confidence range</th><th>Rows</th><th>Mean confidence</th><th>Accuracy</th></tr></thead><tbody>{bins.map((bin, index) => <tr key={index}><td>{formatPercent(numberValue(bin.lower))}–{formatPercent(numberValue(bin.upper))}</td><td>{display(bin.rows)}</td><td>{formatPercent(numberValue(bin.mean_confidence))}</td><td>{formatPercent(numberValue(bin.accuracy))}</td></tr>)}</tbody></table></div>}
    <p className="failure-note">Calibration and confidence summarize verified probabilities; they do not establish that probabilities are calibrated in future data.</p>
  </>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="failure-mini-metric"><span>{label}</span><strong>{value}</strong></div>;
}

function dimensionText(finding: FailureAnalysisCohort): string {
  return finding.dimensions.map((item) => {
    if (item.kind === "numeric_range" || item.kind === "target_range") return `${item.feature} ∈ [${item.lower ?? "−∞"}, ${item.upper ?? "+∞"}${item.upper_inclusive ? "]" : ")"}`;
    if (item.kind === "missing") return `${item.feature} is missing`;
    if (item.kind === "class_label") return `${item.feature} = ${display(item.value)}`;
    return `${item.feature} = ${display(item.value)}`;
  }).join(" AND ");
}

function CohortExplorer({ report, onSelect, selectedId }: { report: FailureAnalysisReport; onSelect: (id: string) => void; selectedId: string | null }) {
  if (!report.cohort_findings.length) return <EmptyState title="No eligible cohorts were analyzed" description="The server-approved feature set may be empty, or the selected controls yielded no cohorts with the required support." />;
  return <div className="failure-table-scroll"><table className="failure-cohort-table"><thead><tr><th>Observed pattern</th><th>Metric</th><th>Support</th><th>Cohort</th><th>Complement</th><th>Difference · 95% interval</th><th>Evidence status</th></tr></thead><tbody>{report.cohort_findings.map((finding) => <tr key={finding.finding_id} className={finding.finding_id === selectedId ? "is-selected" : ""}><td><button type="button" className="failure-cohort-select" aria-pressed={finding.finding_id === selectedId} onClick={() => onSelect(finding.finding_id)}>{dimensionText(finding)}</button><small>{finding.description}</small></td><td>{finding.metric.replaceAll("_", " ")}</td><td>{finding.cohort_rows.toLocaleString()} · {formatPercent(finding.evaluation_fraction)}</td><td>{formatPercent(finding.performance)}</td><td>{formatPercent(finding.complement_performance)}</td><td>{finding.absolute_difference.toFixed(3)} · [{finding.difference_interval_95[0]?.toFixed(3)}, {finding.difference_interval_95[1]?.toFixed(3)}]</td><td><span className={`failure-evidence-tag failure-evidence-${finding.statistical_status}`}>{finding.statistical_status.replaceAll("_", " ")}</span><small>{finding.evidence_kind.replaceAll("_", " ")}{finding.adjusted_p_value === null ? "" : ` · Holm p=${finding.adjusted_p_value.toFixed(3)}`}</small></td></tr>)}</tbody></table></div>;
}

function FailureInspector({ report, finding }: { report: FailureAnalysisReport; finding: FailureAnalysisCohort | null }) {
  const ids = new Set(finding?.representative_evaluation_row_ids ?? []);
  const examples = report.representative_failures.filter((item) => finding ? ids.has(item.evaluation_row_id) || item.cohort_finding_id === finding.finding_id : true);
  return <>
    <p className="failure-note">These are references to verified held-out rows. Feature values are not copied into the report; open the authorized source dataset to inspect the row.</p>
    {finding && <p className="failure-selected-cohort">Selected pattern: <strong>{dimensionText(finding)}</strong></p>}
    {examples.length ? <div className="failure-table-scroll"><table><thead><tr><th>Evaluation row</th><th>Source row</th><th>Actual</th><th>Predicted</th><th>Confidence</th><th>Absolute error</th><th>Why included</th></tr></thead><tbody>{examples.map((item) => <tr key={item.evaluation_row_id}><td><code title={item.evaluation_row_id}>{item.evaluation_position}</code></td><td><code>{item.source_row_id}</code></td><td>{display(item.actual)}</td><td>{display(item.predicted)}</td><td>{item.confidence === null ? "—" : formatPercent(item.confidence)}</td><td>{item.absolute_error === null ? "—" : item.absolute_error.toLocaleString(undefined, { maximumFractionDigits: 5 })}</td><td>{item.reason.replaceAll("_", " ")}</td></tr>)}</tbody></table></div> : <EmptyState title="No representative rows for this pattern" description="The report contains no held-out examples linked to this cohort. No replacement examples are inferred." />}
  </>;
}

function Provenance({ report }: { report: FailureAnalysisReport }) {
  const identity = report.evidence_identity;
  const rows: [string, string][] = [
    ["Experiment", display(identity.experiment_id)],
    ["Fitted estimator", display(identity.estimator_class)],
    ["Approved candidate", display(identity.model_name)],
    ["Task", report.task.replaceAll("_", " ")],
    ["Evaluation partition", display(identity.evaluation_partition)],
    ["Training mode", display(identity.training_mode)],
    ["Dataset SHA-256", display(identity.dataset_fingerprint)],
    ["Schema SHA-256", display(identity.schema_fingerprint)],
    ["Approved plan SHA-256", display(identity.approved_plan_sha256)],
    ["Model SHA-256", display(identity.model_sha256)],
    ["Generated source SHA-256", display(identity.generated_source_sha256)],
    ["Split assignment SHA-256", display(identity.split_assignments_sha256)],
    ["Prediction SHA-256", display(identity.prediction_sha256)],
    ["Package manifest SHA-256", display(identity.package_manifest_sha256)],
    ["F1-B report SHA-256", report.report_hash],
  ];
  return <div className="failure-provenance-grid">{rows.map(([label, value]) => <div key={label}><span>{label}</span><code title={value}>{value}</code></div>)}<p>Verification status: <strong>Verified held-out evidence</strong>. Engine {String(report.provenance.engine_version)}. Report content hash is checked by the API before it is returned.</p></div>;
}

export function FailureLab({ experimentId, trainingJobs }: { experimentId: string; trainingJobs: JobRecord[] }) {
  const queryClient = useQueryClient();
  const candidates = useMemo(() => orderedTrainingJobs(trainingJobs), [trainingJobs]);
  const [trainingJobId, setTrainingJobId] = useState("");
  const selectedTrainingJobId = candidates.some((job) => job.id === trainingJobId) ? trainingJobId : candidates[0]?.id ?? "";
  const optionsQuery = useQuery({
    queryKey: ["failure-analysis-options", experimentId, selectedTrainingJobId],
    queryFn: ({ signal }) => api.failureAnalysisOptions(experimentId, selectedTrainingJobId, signal),
    enabled: Boolean(selectedTrainingJobId),
    retry: false,
  });
  const runsQuery = useQuery({
    queryKey: ["failure-analysis-jobs", experimentId, selectedTrainingJobId],
    queryFn: ({ signal }) => api.failureAnalysisJobs(experimentId, selectedTrainingJobId, signal),
    enabled: Boolean(selectedTrainingJobId),
    retry: false,
  });
  const [selectedRun, setSelectedRun] = useState<{ trainingJobId: string; jobId: string } | null>(null);
  const [featureSelection, setFeatureSelection] = useState<{ trainingJobId: string; names: string[] } | null>(null);
  const [selectedCohortId, setSelectedCohortId] = useState<string | null>(null);
  const [controls, setControls] = useState(DEFAULT_CONTROLS);
  const [includeIntersections, setIncludeIntersections] = useState(false);
  const options = optionsQuery.data;
  const eligible = options?.eligible_features ?? [];
  const selectedFeatures = featureSelection?.trainingJobId === selectedTrainingJobId
    ? featureSelection.names.filter((name) => eligible.includes(name))
    : eligible.slice(0, options?.feature_selection_limit ?? 30);
  const runs = [...(runsQuery.data?.items ?? [])].sort((left, right) =>
    right.created_at.localeCompare(left.created_at) || right.id.localeCompare(left.id),
  );
  const latestRun = runs[0];
  const activeRunId = selectedRun?.trainingJobId === selectedTrainingJobId ? selectedRun.jobId : latestRun?.id;
  const analysisJob = useJob(activeRunId);
  const reportQuery = useQuery({
    queryKey: ["failure-analysis-report", activeRunId],
    queryFn: ({ signal }) => api.result("failure-analysis", activeRunId!, signal),
    enabled: Boolean(activeRunId && analysisJob.data?.status === "SUCCEEDED"),
    retry: false,
  });
  const submit = useMutation({
    mutationFn: () => api.submitFailureAnalysis(experimentId, {
      training_job_id: selectedTrainingJobId,
      selected_features: selectedFeatures,
      controls: {
        ...controls,
        max_pairwise_intersections: includeIntersections ? 100 : 0,
      },
    }, crypto.randomUUID()),
    onSuccess: async (job) => {
      setSelectedRun({ trainingJobId: selectedTrainingJobId, jobId: job.id });
      setSelectedCohortId(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["failure-analysis-jobs", experimentId, selectedTrainingJobId] }),
        queryClient.invalidateQueries({ queryKey: ["job", job.id] }),
      ]);
    },
  });
  const report = reportFrom(reportQuery.data?.artifact);
  const selectedCohort = report?.cohort_findings.find((finding) => finding.finding_id === selectedCohortId) ?? report?.cohort_findings[0] ?? null;
  const featureSelectionTouched = featureSelection?.trainingJobId === selectedTrainingJobId;

  if (!candidates.length) return <EmptyState title="No verified training package" description="Failure Lab requires a successful training job linked to this experiment. Packages without supported, verified held-out predictions remain unavailable." />;

  return <div className="failure-lab">
    <ModelComparison experimentId={experimentId} trainingJobs={candidates} />
    <ImprovementAdvisor experimentId={experimentId} trainingJobs={candidates} />
    <section className="failure-lab-controls" aria-labelledby="failure-lab-controls-title">
      <div className="failure-lab-control-heading"><div><span className="eyebrow">VERIFIED PREDICTIONS</span><h2 id="failure-lab-controls-title">Choose evidence and bounded controls</h2><p>Analysis uses the recorded validation predictions. It does not retrain the model or modify its package.</p></div>
        <label className="failure-control-field"><span>Training evidence</span><select aria-label="Training evidence" value={selectedTrainingJobId} onChange={(event) => { setTrainingJobId(event.target.value); setSelectedRun(null); setFeatureSelection(null); setSelectedCohortId(null); }}>
          {candidates.map((job) => <option value={job.id} key={job.id}>{job.id.slice(0, 12)}… · {new Date(job.updated_at).toLocaleString()}</option>)}
        </select></label>
      </div>
      {optionsQuery.isPending ? <Loading label="Checking the server-approved feature set…" /> : optionsQuery.error ? <ErrorNotice message={statusCopy(optionsQuery.error)} onRetry={() => void optionsQuery.refetch()} /> : options && <>
        <div className="failure-safe-policy" role="status"><strong>Server eligibility policy {options.policy_version}</strong><span>{options.eligible_feature_count} feature(s) approved for cohort search; {options.excluded_feature_count} plan feature(s) withheld by plan exclusions and server safety rules. Browser exclusions can only narrow eligibility.</span></div>
        <div className="failure-safe-policy" role="status"><strong>Artifact trust: {options.artifact_trust.status}</strong><span>{options.artifact_trust.evidence_integrity === "invalid" ? "Stored trust evidence failed its content-hash check; analysis is blocked." : options.artifact_trust.status === "Unverified" ? "This historical package predates durable artifact-trust records; the analysis endpoint independently verifies its package evidence." : options.artifact_trust.status === "Superseded" ? "A later approved plan superseded this immutable historical artifact; it remains available for historical analysis." : "Package integrity and execution provenance were verified for this run."}</span></div>
        <details className="failure-feature-picker" open={eligible.length > 0}>
          <summary>Eligible feature selection <span>{selectedFeatures.length} selected · maximum {options.feature_selection_limit}</span></summary>
          {eligible.length ? <div className="failure-feature-list">{eligible.map((feature) => {
            const checked = selectedFeatures.includes(feature);
            const canAdd = selectedFeatures.length < options.feature_selection_limit;
            return <label key={feature}><input type="checkbox" checked={checked} disabled={!checked && !canAdd} onChange={(event) => {
              const next = event.target.checked ? [...selectedFeatures, feature] : selectedFeatures.filter((item) => item !== feature);
              setFeatureSelection({ trainingJobId: selectedTrainingJobId, names: next });
            }} /><span>{feature}</span></label>;
          })}</div> : <p>No plan-approved features passed the server safety policy. Global metrics and held-out examples remain available.</p>}
          {!featureSelectionTouched && eligible.length > options.feature_selection_limit && <small>First {options.feature_selection_limit} eligible fields are selected by default; choose another field to replace one.</small>}
        </details>
        <div className="failure-control-grid">
          <label className="failure-control-field"><span>Minimum cohort rows</span><input type="number" min={2} max={20_000} value={controls.min_cohort_rows} onChange={(event) => setControls((current) => ({ ...current, min_cohort_rows: Number(event.target.value) }))} /></label>
          <label className="failure-control-field"><span>Maximum findings</span><input type="number" min={1} max={20} value={controls.max_findings} onChange={(event) => setControls((current) => ({ ...current, max_findings: Number(event.target.value) }))} /></label>
          <label className="failure-control-field"><span>High-confidence threshold</span><input type="number" min={0.01} max={1} step={0.01} value={controls.confidence_threshold} onChange={(event) => setControls((current) => ({ ...current, confidence_threshold: Number(event.target.value) }))} /></label>
          <label className="failure-control-check"><input type="checkbox" checked={includeIntersections} onChange={(event) => setIncludeIntersections(event.target.checked)} /><span>Evaluate bounded two-feature intersections (maximum 100)</span></label>
          <Button onClick={() => submit.mutate()} disabled={submit.isPending || optionsQuery.isPending || selectedFeatures.length > options.feature_selection_limit}>
            {submit.isPending ? "Queueing analysis…" : "Analyze verified predictions"}
          </Button>
        </div>
      </>}
      {submit.error && <ErrorNotice message={statusCopy(submit.error)} />}
    </section>

    {selectedTrainingJobId && runsQuery.isError && <ErrorNotice message={statusCopy(runsQuery.error)} onRetry={() => void runsQuery.refetch()} />}
    {selectedTrainingJobId && runsQuery.isPending && <Loading label="Loading earlier analyses…" />}
    {(runs.length > 0 || selectedRun?.trainingJobId === selectedTrainingJobId) && <div className="failure-run-strip">
      {runs.length > 1 && <label className="failure-control-field"><span>Earlier analysis</span><select aria-label="Earlier analysis" value={activeRunId ?? ""} onChange={(event) => setSelectedRun({ trainingJobId: selectedTrainingJobId, jobId: event.target.value })}>{runs.map((job) => <option key={job.id} value={job.id}>{job.id.slice(0, 12)}… · {job.status} · {new Date(job.created_at).toLocaleString()}</option>)}</select></label>}
      {analysisJob.data && <div><StatusBadge status={analysisJob.data.status} /> <span>{analysisJob.data.progress?.message ?? analysisJob.data.failure_reason ?? "Analysis uses the bounded worker; intermediate progress is not fabricated."}</span></div>}
      {analysisJob.isError && <ErrorNotice message={statusCopy(analysisJob.error)} onRetry={() => void analysisJob.refetch()} />}
    </div>}
    {analysisJob.data?.status === "FAILED" && <ErrorNotice message={analysisJob.data.failure_reason ?? "Failure analysis did not complete."} onRetry={() => void analysisJob.refetch()} />}
    {reportQuery.isPending && reportQuery.fetchStatus === "fetching" && <Loading label="Loading verified failure report…" />}
    {reportQuery.error && <ErrorNotice message={statusCopy(reportQuery.error)} onRetry={() => void reportQuery.refetch()} />}
    {report && <>
      <section className="failure-report-disclaimer"><strong>Observed errors, not causes</strong><p>Cohorts describe measured associations in this held-out validation sample. They do not show that a feature caused an error. The validation partition may have informed approved threshold selection or early stopping; it is not the final test lockbox.</p></section>
      <section className="failure-report-section" aria-labelledby="failure-overview-title"><div className="failure-section-heading"><div><span className="eyebrow">HELD-OUT PERFORMANCE</span><h2 id="failure-overview-title">Failure overview</h2></div><span className="failure-task-tag">{report.task.replaceAll("_", " ")}</span></div>
        <div className="failure-metric-grid">{metricCards(report).map(([label, value]) => <Metric key={label} label={label} value={value} />)}</div>
        <div className="failure-overview-grid"><section><h3>{report.task === "regression" ? "Residual distribution" : "Confusion and class performance"}</h3><ConfusionMatrix report={report} /></section><section><h3>Confidence and calibration</h3><ConfidencePanel report={report} /></section></div>
      </section>
      <section className="failure-report-section" aria-labelledby="failure-cohorts-title"><div className="failure-section-heading"><div><span className="eyebrow">RANKED PATTERNS</span><h2 id="failure-cohorts-title">Cohort explorer</h2></div><span className="failure-exploratory-label">Observed associations</span></div>
        <p className="failure-note">Intervals and Holm-adjusted tests are shown where supported. Small or exploratory cohorts are labeled; ranking is not a causal or repair recommendation.</p>
        <CohortExplorer report={report} selectedId={selectedCohort?.finding_id ?? null} onSelect={setSelectedCohortId} />
      </section>
      <section className="failure-report-section" aria-labelledby="failure-inspector-title"><div className="failure-section-heading"><div><span className="eyebrow">VERIFIED ROW REFERENCES</span><h2 id="failure-inspector-title">Failure inspector</h2></div><span className="failure-exploratory-label">No raw feature values copied</span></div><FailureInspector report={report} finding={selectedCohort} /></section>
      <section className="failure-report-section" aria-labelledby="failure-provenance-title"><div className="failure-section-heading"><div><span className="eyebrow">EVIDENCE BINDING</span><h2 id="failure-provenance-title">Provenance and verification</h2></div><span className="failure-verified-tag">Verified</span></div><Provenance report={report} /><details className="failure-limitations"><summary>Analysis limitations and coverage</summary><ul>{report.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul><ul className="failure-control-summary"><li>Minimum cohort support: {display(report.analysis_config.min_cohort_rows)}</li><li>Maximum returned findings: {display(report.analysis_config.max_findings)}</li><li>Analyzed feature limit: {display(report.analysis_config.max_features)}</li><li>Pairwise intersections: {display(report.analysis_config.max_pairwise_intersections)}</li><li>High-confidence threshold: {formatPercent(numberValue(report.analysis_config.confidence_threshold))}</li></ul></details></section>
    </>}
  </div>;
}
