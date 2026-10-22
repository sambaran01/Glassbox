import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, type JobRecord, type JsonValue, type ModelComparisonReport, type ModelComparisonRun } from "../lib/api";
import { useJob } from "../hooks/useJob";
import { Button, EmptyState, ErrorNotice, Loading, StatusBadge } from "./ui";

function record(value: JsonValue | undefined): Record<string, JsonValue> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value : null;
}

function valueText(value: JsonValue | undefined): string {
  if (value === null || value === undefined) return "—";
  return typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 5 }) : typeof value === "string" || typeof value === "boolean" ? String(value) : JSON.stringify(value);
}

function numeric(value: JsonValue | undefined): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function percent(value: number | null): string {
  if (value === null) return "—";
  const rounded = Math.sign(value) * Math.round(Math.abs(value) * 10_000) / 100;
  return `${rounded.toFixed(2)}%`;
}

function predictionConfidence(value: ModelComparisonReport["rows"][number]["baseline_probabilities"]): string {
  if (!value?.length) return "—";
  const best = [...value].sort((left, right) => right.probability - left.probability || JSON.stringify(left.label).localeCompare(JSON.stringify(right.label)))[0];
  if (!best) return "—";
  return `${valueText(best.label)} · ${percent(best.probability)}`;
}

function comparisonReport(value: JsonValue | undefined): ModelComparisonReport | null {
  if (!record(value)) return null;
  return value as unknown as ModelComparisonReport;
}

function runLabel(job: ModelComparisonRun): string {
  return `${job.id.slice(0, 12)}… · ${job.artifact_trust?.status ?? "Unverified"} · ${job.experiment_id} · ${new Date(job.updated_at).toLocaleString()}`;
}

export function ModelComparison({ experimentId, trainingJobs }: { experimentId: string; trainingJobs: JobRecord[] }) {
  const runList = useQuery({
    queryKey: ["model-comparison-runs"],
    queryFn: ({ signal }) => api.modelComparisonRuns(signal),
    retry: false,
  });
  const candidates = useMemo(() => runList.data?.items ?? [], [runList.data]);
  const [searchParams, setSearchParams] = useSearchParams();
  const [baselineId, setBaselineId] = useState(() => searchParams.get("comparison_baseline") ?? "");
  const [candidateId, setCandidateId] = useState(() => searchParams.get("comparison_candidate") ?? "");
  const localTrainingIds = new Set(trainingJobs.filter((job) => job.kind === "training" && job.status === "SUCCEEDED").map((job) => job.id));
  const baseline = candidates.find((job) => job.id === baselineId) ?? candidates.find((job) => job.experiment_id === experimentId && localTrainingIds.has(job.id)) ?? candidates[0];
  const candidate = candidates.find((job) => job.id === candidateId && job.id !== baseline?.id) ?? candidates.find((job) => job.id !== baseline?.id);
  const validPair = Boolean(baseline && candidate && baseline.id !== candidate.id);
  const baselineEvidence = useQuery({
    queryKey: ["model-comparison-evidence", baseline?.experiment_id, baseline?.id],
    queryFn: ({ signal }) => api.failureAnalysisOptions(baseline!.experiment_id, baseline!.id, signal),
    enabled: validPair,
    retry: false,
  });
  const candidateEvidence = useQuery({
    queryKey: ["model-comparison-evidence", candidate?.experiment_id, candidate?.id],
    queryFn: ({ signal }) => api.failureAnalysisOptions(candidate!.experiment_id, candidate!.id, signal),
    enabled: validPair,
    retry: false,
  });
  const queryClient = useQueryClient();
  const history = useQuery({
    queryKey: ["model-comparisons", baseline?.experiment_id, candidate?.experiment_id, baseline?.id, candidate?.id],
    queryFn: ({ signal }) => api.modelComparisons(baseline!.experiment_id, baseline!.id, candidate!.id, signal),
    enabled: validPair,
    retry: false,
  });
  const comparisons = [...(history.data?.items ?? [])].sort((left, right) => right.created_at.localeCompare(left.created_at) || right.id.localeCompare(left.id));
  const [selectedJobId, setSelectedJobId] = useState(() => searchParams.get("comparison_job") ?? "");
  const selectedId = comparisons.some((job) => job.id === selectedJobId) ? selectedJobId : comparisons[0]?.id;
  const job = useJob(selectedId);
  const result = useQuery({
    queryKey: ["model-comparison-report", selectedId],
    queryFn: ({ signal }) => api.result("model-comparison", selectedId!, signal),
    enabled: Boolean(selectedId && job.data?.status === "SUCCEEDED"),
    retry: false,
  });
  const report = comparisonReport(result.data?.artifact);
  const submit = useMutation({
    mutationFn: () => api.submitModelComparison(baseline!.experiment_id, baseline!.id, candidate!.id),
    onSuccess: async (created) => {
      setSelectedJobId(created.id);
      setSearchParams((current) => {
        const next = new URLSearchParams(current);
        if (baseline) next.set("comparison_baseline", baseline.id);
        if (candidate) next.set("comparison_candidate", candidate.id);
        next.set("comparison_job", created.id);
        return next;
      }, { replace: true });
      setSegmentId("");
      setOffset(0);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["model-comparisons", baseline?.experiment_id, candidate?.experiment_id, baseline?.id, candidate?.id] }),
        queryClient.invalidateQueries({ queryKey: ["job", created.id] }),
      ]);
    },
  });
  const [transition, setTransition] = useState("");
  const [segmentId, setSegmentId] = useState("");
  const [sortBy, setSortBy] = useState("source_row_id");
  const [offset, setOffset] = useState(0);
  const rows = useQuery({
    queryKey: ["model-comparison-rows", selectedId, transition, segmentId, sortBy, offset],
    queryFn: ({ signal }) => api.modelComparisonRows(selectedId!, { transition: transition || undefined, segment_id: segmentId || undefined, sort_by: sortBy, direction: sortBy === "source_row_id" ? "asc" : "desc", offset, limit: 25 }, signal),
    enabled: Boolean(selectedId && report?.compatibility.outcome === "compatible_paired" && report.row_index_sha256),
    retry: false,
  });
  const segments = useQuery({
    queryKey: ["model-comparison-segments", selectedId],
    queryFn: ({ signal }) => api.modelComparisonSegments(selectedId!, signal),
    enabled: Boolean(selectedId && report?.compatibility.outcome === "compatible_paired"),
    retry: false,
  });
  const aggregate = record(report?.aggregate_metrics ?? undefined);
  const classification = record(report?.classification ?? undefined);
  const regression = record(report?.regression ?? undefined);
  const transitionCounts = record(classification?.paired_correctness_transitions);
  const classMetrics = Array.isArray(classification?.class_metrics) ? classification.class_metrics.map(record).filter((item): item is Record<string, JsonValue> => item !== null) : [];
  const baselineProbability = record(classification?.baseline_probability_analysis);
  const candidateProbability = record(classification?.candidate_probability_analysis);
  const confusionLabels = Array.isArray(classification?.label_order) ? classification.label_order : [];
  const baselineMatrix = Array.isArray(classification?.baseline_confusion_actual_rows_predicted_columns) ? classification.baseline_confusion_actual_rows_predicted_columns : [];
  const candidateMatrix = Array.isArray(classification?.candidate_confusion_actual_rows_predicted_columns) ? classification.candidate_confusion_actual_rows_predicted_columns : [];
  const segmentItems = Array.isArray(segments.data?.items) ? segments.data.items.map(record).filter((item): item is Record<string, JsonValue> => item !== null) : [];

  return <section className="failure-report-section comparison-lab" aria-labelledby="comparison-title">
    <div className="failure-section-heading"><div><span className="eyebrow">PAIRED VERIFIED EVIDENCE</span><h2 id="comparison-title">Compare models</h2><p className="failure-note">Select two successful runs. The worker verifies their F1-A evidence and exact held-out membership before it emits paired differences.</p></div><span className="failure-verified-tag">No retraining</span></div>
    {runList.isPending ? <Loading label="Loading verified training runs…" /> : runList.error ? <ErrorNotice message={runList.error instanceof Error ? runList.error.message : "Training runs could not be loaded."} onRetry={() => void runList.refetch()} /> : candidates.length < 2 ? <EmptyState title="Two training runs are required" description="Glassbox compares separately trained runs. Only server-resolved jobs are listed; unsupported F1-A evidence is identified and cannot produce paired results." /> : <>
        <div className="failure-control-grid comparison-selectors">
        <label className="failure-control-field"><span>Baseline model</span><select aria-label="Baseline model" value={baseline?.id ?? ""} onChange={(event) => { const value = event.target.value; setBaselineId(value); setSelectedJobId(""); setSearchParams((current) => { const next = new URLSearchParams(current); next.set("comparison_baseline", value); next.delete("comparison_job"); return next; }, { replace: true }); setSegmentId(""); setOffset(0); }}>
          {candidates.map((item) => <option key={item.id} value={item.id}>{runLabel(item)}</option>)}
        </select></label>
        <label className="failure-control-field"><span>Candidate model</span><select aria-label="Candidate model" value={candidate?.id ?? ""} onChange={(event) => { const value = event.target.value; setCandidateId(value); setSelectedJobId(""); setSearchParams((current) => { const next = new URLSearchParams(current); next.set("comparison_candidate", value); next.delete("comparison_job"); return next; }, { replace: true }); setSegmentId(""); setOffset(0); }}>
          {candidates.filter((item) => item.id !== baseline?.id).map((item) => <option key={item.id} value={item.id}>{runLabel(item)}</option>)}
        </select></label>
        <Button onClick={() => submit.mutate()} disabled={!validPair || !baselineEvidence.data?.supported || !candidateEvidence.data?.supported || submit.isPending}>{submit.isPending ? "Queueing comparison…" : "Compare verified models"}</Button>
      </div>
      {validPair && <div className="comparison-preflight" role="status" aria-label="Comparison evidence preflight">
        {baselineEvidence.isPending || candidateEvidence.isPending ? <span>Verifying selected F1-A evidence identities…</span> : baselineEvidence.error || candidateEvidence.error || !baselineEvidence.data?.supported || !candidateEvidence.data?.supported ? <span>Evidence is unsupported or unavailable for at least one selected run. No comparison will be treated as paired.</span> : (() => {
          const left = baselineEvidence.data;
          const right = candidateEvidence.data;
          const mismatches = [
            left.dataset_fingerprint !== right.dataset_fingerprint ? "dataset" : null,
            left.schema_fingerprint !== right.schema_fingerprint ? "schema" : null,
            left.task !== right.task ? "task" : null,
            left.target_name !== right.target_name ? "target" : null,
          ].filter((item): item is string => item !== null);
          const splitSame = left.split_assignments_sha256 === right.split_assignments_sha256;
          return <>
            <strong>{mismatches.length ? `Preflight mismatch: ${mismatches.join(", ")}` : "Evidence identities loaded"}</strong>
            <span>Baseline: {left.model_name} · {left.estimator_class} · {left.task} · {left.evaluation_partition} {left.prediction_rows}/{left.validation_partition_rows} rows · {left.experiment_id}</span>
            <span>Candidate: {right.model_name} · {right.estimator_class} · {right.task} · {right.evaluation_partition} {right.prediction_rows}/{right.validation_partition_rows} rows · {right.experiment_id}</span>
            <span>Dataset {valueText(left.dataset_fingerprint)} · target {left.target_name} · split artifacts {splitSame ? "match" : "differ; exact validation membership will be checked"}</span>
            <small>This preview is informational. The worker verifies stable held-out row identities and ground truth before making paired claims.</small>
          </>;
        })()}
      </div>}
      {submit.error && <ErrorNotice message={submit.error instanceof Error ? submit.error.message : "Comparison submission failed."} />}
      {history.isError && <ErrorNotice message={history.error instanceof Error ? history.error.message : "Comparison history could not be loaded."} onRetry={() => void history.refetch()} />}
      {history.isPending && validPair && <Loading label="Loading prior comparisons…" />}
      {comparisons.length > 0 && <label className="failure-control-field comparison-history"><span>Earlier comparison</span><select aria-label="Earlier comparison" value={selectedId ?? ""} onChange={(event) => { const value = event.target.value; setSelectedJobId(value); setSearchParams((current) => { const next = new URLSearchParams(current); next.set("comparison_job", value); return next; }, { replace: true }); }}>{comparisons.map((item) => <option key={item.id} value={item.id}>{item.id.slice(0, 12)}… · {item.status} · {new Date(item.created_at).toLocaleString()}</option>)}</select></label>}
      {job.data && <div className="comparison-job-state"><StatusBadge status={job.data.status} /><span>{job.data.progress?.message ?? job.data.failure_reason ?? "Comparison runs in the durable worker."}</span></div>}
      {job.isError && <ErrorNotice message={job.error instanceof Error ? job.error.message : "Comparison job state is unavailable."} onRetry={() => void job.refetch()} />}
      {job.data?.status === "FAILED" && <ErrorNotice message={job.data.failure_reason ?? "Model comparison failed."} onRetry={() => void job.refetch()} />}
      {result.isPending && job.data?.status === "SUCCEEDED" && <Loading label="Loading and verifying comparison report…" />}
      {result.error && <ErrorNotice message={result.error instanceof Error ? result.error.message : "Comparison report could not be verified."} onRetry={() => void result.refetch()} />}
      {report && <>
        <div className="comparison-status" role="status"><strong>{report.compatibility.outcome.replaceAll("_", " ")}</strong><span>{report.compatibility.explanations.join(" ")}</span>{report.compatibility.reason_codes.length > 0 && <small>Reason codes: {report.compatibility.reason_codes.join(", ")}</small>}</div>
        {report.compatibility.disclosures.map((item) => <p className="failure-note" key={item}>{item}</p>)}
        {report.compatibility.outcome === "compatible_aggregate_only" && <p className="failure-note">These evaluation populations differ. Standalone metrics are shown; no paired change or row-level improvement claim is available.</p>}
        {report.compatibility.outcome === "incompatible" && <EmptyState title="These runs cannot be compared" description="The report contains structured incompatibility reasons and no combined metrics." />}
        {aggregate && <div className="failure-metric-grid comparison-metric-grid">
          {report.task === "regression" ? <>
            <Metric label="Baseline MAE" value={valueText(aggregate.baseline_mae)} /><Metric label="Candidate MAE" value={valueText(aggregate.candidate_mae)} /><Metric label="MAE delta · candidate − baseline" value={valueText(aggregate.mae_delta_candidate_minus_baseline)} /><Metric label="RMSE delta · candidate − baseline" value={valueText(aggregate.rmse_delta_candidate_minus_baseline)} /><Metric label="R² delta · candidate − baseline" value={valueText(aggregate.r2_delta_candidate_minus_baseline)} />
          </> : report.compatibility.outcome === "compatible_paired" ? <>
            <Metric label="Baseline accuracy" value={percent(numeric(aggregate.baseline_accuracy))} /><Metric label="Candidate accuracy" value={percent(numeric(aggregate.candidate_accuracy))} /><Metric label="Accuracy delta · candidate − baseline" value={percent(numeric(aggregate.accuracy_delta_candidate_minus_baseline))} /><Metric label="Aligned held-out rows" value={valueText(aggregate.aligned_rows)} />
          </> : <>
            <Metric label="Baseline metrics" value={valueText(aggregate.baseline)} /><Metric label="Candidate metrics" value={valueText(aggregate.candidate)} /><Metric label="Paired deltas" value="Unsupported" />
          </>}
        </div>}
        {classification && <>
          <div className="failure-metric-grid comparison-transition-grid">{Object.entries(transitionCounts ?? {}).map(([name, count]) => <Metric key={name} label={name.replaceAll("_", " ")} value={valueText(count)} />)}</div>
          <div className="failure-table-scroll"><table><caption>Confusion matrices use the verified label order. Rows are actual labels; columns are predicted labels.</caption><thead><tr><th>Actual</th>{confusionLabels.map((label, index) => <th key={`b-${index}`} colSpan={2}>{valueText(label)}</th>)}</tr><tr><th></th>{confusionLabels.flatMap((_, index) => [<th key={`b-${index}`}>Baseline</th>, <th key={`c-${index}`}>Candidate</th>])}</tr></thead><tbody>{confusionLabels.map((label, row) => <tr key={row}><th>{valueText(label)}</th>{confusionLabels.flatMap((_, column) => [<td key={`b-${column}`}>{valueText(Array.isArray(baselineMatrix[row]) ? baselineMatrix[row][column] : undefined)}</td>, <td key={`c-${column}`}>{valueText(Array.isArray(candidateMatrix[row]) ? candidateMatrix[row][column] : undefined)}</td>])}</tr>)}</tbody></table></div>
          <div className="failure-table-scroll"><table><thead><tr><th>Class</th><th>Precision Δ</th><th>Recall Δ</th><th>F1 Δ</th><th>Candidate better</th><th>Candidate worse</th></tr></thead><tbody>{classMetrics.map((item, index) => { const transitionsForClass = record(item.paired_correctness_transitions); return <tr key={index}><th>{valueText(item.label)}</th><td>{valueText(item.precision_delta)}</td><td>{valueText(item.recall_delta)}</td><td>{valueText(item.f1_delta)}</td><td>{valueText(transitionsForClass?.baseline_incorrect_candidate_correct)}</td><td>{valueText(transitionsForClass?.baseline_correct_candidate_incorrect)}</td></tr>; })}</tbody></table></div>
          {<div className="comparison-probabilities"><div><strong>Baseline probabilities</strong><span>High-confidence errors: {valueText(baselineProbability?.high_confidence_errors_at_0_9)} · Brier: {valueText(baselineProbability?.brier_score)}</span></div><div><strong>Candidate probabilities</strong><span>High-confidence errors: {valueText(candidateProbability?.high_confidence_errors_at_0_9)} · Brier: {valueText(candidateProbability?.brier_score)}</span></div></div>}
          {[{ side: "Baseline", summary: baselineProbability }, { side: "Candidate", summary: candidateProbability }].map(({ side, summary }) => {
            const examples = Array.isArray(summary?.high_confidence_mistakes) ? summary.high_confidence_mistakes.map(record).filter((item): item is Record<string, JsonValue> => item !== null) : [];
            if (summary?.status !== "available") return <p className="failure-note" key={side}>{side} probability analysis is {valueText(summary?.status)}: {valueText(summary?.reason)}</p>;
            if (!examples.length) return null;
            return <div className="failure-table-scroll" key={side}><table><caption>{side} high-confidence errors; threshold {percent(numeric(summary.high_confidence_threshold))} on verified predicted-class probabilities.</caption><thead><tr><th>Source row</th><th>Actual</th><th>Predicted</th><th>Confidence</th></tr></thead><tbody>{examples.slice(0, 50).map((item, index) => <tr key={index}><th>{valueText(item.source_row_id)}</th><td>{valueText(item.actual)}</td><td>{valueText(item.predicted)}</td><td>{percent(numeric(item.predicted_class_confidence))}</td></tr>)}</tbody></table></div>;
          })}
          <p className="failure-note">McNemar’s exact test and the paired accuracy interval describe these held-out paired outcomes; they do not establish causal superiority or remove model-selection bias.</p>
        </>}
        {regression && <>
          <div className="comparison-transition-grid">{Object.entries(record(regression.row_counts) ?? {}).map(([name, count]) => <Metric key={name} label={`${name} rows`} value={valueText(count)} />)}</div>
          <p className="failure-note">Row improvement is baseline absolute error minus candidate absolute error: positive means the candidate reduced error. The configured absolute and relative threshold defines unchanged rows.</p>
        </>}
        <div className="comparison-provenance"><strong>Verified report · {report.report_sha256}</strong><span>Baseline {valueText(report.baseline.estimator_class)} · plan {valueText(report.baseline.approved_plan_sha256)} · model {valueText(report.baseline.model_sha256)}</span><span>Candidate {valueText(report.candidate.estimator_class)} · plan {valueText(report.candidate.approved_plan_sha256)} · model {valueText(report.candidate.model_sha256)}</span><span>Dataset {valueText(report.baseline.dataset_fingerprint)} · alignment {valueText(report.alignment_sha256)}</span></div>
        {segmentId && <p className="failure-note">Paired held-out rows are filtered to the selected exploratory segment. <Button variant="secondary" onClick={() => { setSegmentId(""); setOffset(0); }}>Clear segment filter</Button></p>}
        {report.compatibility.outcome === "compatible_paired" && report.row_index_sha256 && <section className="comparison-row-explorer" aria-labelledby="comparison-rows-title"><div className="failure-section-heading"><div><span className="eyebrow">PAIRED HELD-OUT ROWS</span><h3 id="comparison-rows-title">Improved and regressed examples</h3></div></div>
          <div className="failure-control-grid"><label className="failure-control-field"><span>Transition</span><select aria-label="Comparison row transition" value={transition} onChange={(event) => { setTransition(event.target.value); setOffset(0); }}><option value="">All transitions</option>{["both_correct", "both_incorrect", "baseline_correct_candidate_incorrect", "baseline_incorrect_candidate_correct", "improved", "regressed", "unchanged"].map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label><label className="failure-control-field"><span>Sort rows</span><select aria-label="Sort comparison rows" value={sortBy} onChange={(event) => { setSortBy(event.target.value); setOffset(0); }}><option value="source_row_id">Source row identity</option><option value="improvement">Candidate improvement</option><option value="baseline_absolute_error">Baseline absolute error</option><option value="candidate_absolute_error">Candidate absolute error</option></select></label></div>
          {rows.isPending && <Loading label="Loading verified paired rows…" />}{rows.error && <ErrorNotice message={rows.error instanceof Error ? rows.error.message : "Paired rows could not be verified."} onRetry={() => void rows.refetch()} />}
          {rows.data && <><div className="failure-table-scroll"><table><caption>Feature values are omitted. Row identities and predictions come from the verified paired evidence.</caption><thead><tr><th>Source row</th><th>Actual</th><th>Baseline</th><th>Baseline confidence</th><th>Candidate</th><th>Candidate confidence</th><th>Transition</th><th>Improvement</th></tr></thead><tbody>{rows.data.items.map((item) => <tr key={item.source_row_id}><th>{item.source_row_id}</th><td>{valueText(item.actual)}</td><td>{valueText(item.baseline_prediction)}</td><td>{predictionConfidence(item.baseline_probabilities)}</td><td>{valueText(item.candidate_prediction)}</td><td>{predictionConfidence(item.candidate_probabilities)}</td><td>{item.transition.replaceAll("_", " ")}</td><td>{valueText(item.improvement)}</td></tr>)}</tbody></table></div><div className="comparison-pagination"><span>{rows.data.total.toLocaleString()} matching row(s) · page starting at {offset + 1}</span><Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</Button><Button variant="secondary" disabled={offset + rows.data.items.length >= rows.data.total} onClick={() => setOffset(offset + 25)}>Next</Button></div></>}
        </section>}
        {segments.data && <section><h3>Outcome-selected segments</h3>{segmentItems.length ? <><p className="failure-note">Segments were selected independently by F1-B searches using evaluation outcomes. They are exploratory; paired intervals do not establish causation or independent confirmation.</p><div className="failure-table-scroll"><table><thead><tr><th>Segment</th><th>Metric</th><th>Support</th><th>Complement support</th><th>Baseline</th><th>Candidate</th><th>Δ candidate − baseline</th><th>Improved / regressed</th><th>Paired interval</th><th>Rows</th></tr></thead><tbody>{segmentItems.map((item, index) => { const id = typeof item.segment_id === "string" ? item.segment_id : ""; const counts = record(item.paired_row_counts); const uncertainty = record(item.paired_uncertainty); const interval = Array.isArray(uncertainty?.interval) ? `[${valueText(uncertainty.interval[0])}, ${valueText(uncertainty.interval[1])}]` : valueText(uncertainty?.status); return <tr key={id || index}><th>{valueText(item.dimensions)}</th><td>{valueText(item.metric)}</td><td>{valueText(item.support)}</td><td>{valueText(item.complement_support)}</td><td>{valueText(item.baseline)}</td><td>{valueText(item.candidate)}</td><td>{valueText(item.delta_candidate_minus_baseline)}</td><td>{valueText(counts?.improved)} / {valueText(counts?.regressed)}</td><td>{interval}</td><td><Button variant="secondary" disabled={!id} aria-label={`Inspect paired rows in segment ${index + 1}`} onClick={() => { setSegmentId(id); setTransition(""); setOffset(0); }}>Inspect rows</Button></td></tr>; })}</tbody></table></div></> : <p className="failure-note">Segment comparison is {valueText(segments.data.status)}: {valueText(segments.data.reason)}</p>}</section>}
        <details className="failure-limitations"><summary>Statistical method and limitations</summary><ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul><ul>{Object.values(report.metric_definitions ?? {}).map((item, index) => <li key={index}>{valueText(item)}</li>)}</ul></details>
      </>}
    </>}
  </section>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="failure-mini-metric"><span>{label}</span><strong>{value}</strong></div>;
}
