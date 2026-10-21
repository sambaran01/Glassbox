import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, type JobRecord, type JsonValue } from "../lib/api";
import { useJob } from "../hooks/useJob";
import { Button, EmptyState, ErrorNotice, Loading, StatusBadge } from "./ui";

type AdviceRecommendation = {
  recommendation_id: string;
  rule_id: string;
  category: string;
  rank: number;
  evidence_strength: string;
  observed_evidence: Record<string, JsonValue>[];
  hypothesis: string;
  proposed_experiment: {
    proposal_type: "investigative" | "executable";
    execution_status: string;
    supported_change: Record<string, JsonValue>;
    validation_metrics: string[];
    monitored_cohorts: string[];
    acceptance_criteria: string[];
    limitations: string[];
  };
  expected_trade_offs: string[];
  limitations: string[];
};

type AdviceReport = {
  status: "available" | "INSUFFICIENT_EVIDENCE";
  reason_codes: string[];
  recommendations: AdviceRecommendation[];
  evidence_identity: Record<string, JsonValue>;
  report_sha256: string;
  limitations: string[];
};

function record(value: JsonValue | undefined): Record<string, JsonValue> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value : null;
}

function reportFrom(value: JsonValue | undefined): AdviceReport | null {
  const result = record(value);
  return result && Array.isArray(result.recommendations) ? result as unknown as AdviceReport : null;
}

export function ImprovementAdvisor({ experimentId, trainingJobs }: { experimentId: string; trainingJobs: JobRecord[] }) {
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const trainingRuns = useMemo(() => trainingJobs.filter((job) => job.kind === "training" && job.status === "SUCCEEDED"), [trainingJobs]);
  const [trainingJobId, setTrainingJobId] = useState("");
  const selectedTrainingId = trainingRuns.some((job) => job.id === trainingJobId) ? trainingJobId : trainingRuns[0]?.id ?? "";
  const failureJobsQuery = useQuery({
    queryKey: ["failure-analysis-jobs", experimentId, selectedTrainingId],
    queryFn: ({ signal }) => api.failureAnalysisJobs(experimentId, selectedTrainingId, signal),
    enabled: Boolean(selectedTrainingId),
    retry: false,
  });
  const adviceJobsQuery = useQuery({
    queryKey: ["improvement-advice-jobs", experimentId, selectedTrainingId],
    queryFn: ({ signal }) => api.improvementAdviceJobs(experimentId, selectedTrainingId, signal),
    enabled: Boolean(selectedTrainingId),
    retry: false,
  });
  const failures = [...(failureJobsQuery.data?.items ?? [])]
    .filter((job) => job.status === "SUCCEEDED")
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const priorAdvice = [...(adviceJobsQuery.data?.items ?? [])]
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const [selectedFailureId, setSelectedFailureId] = useState("");
  const failureId = failures.some((job) => job.id === selectedFailureId) ? selectedFailureId : failures[0]?.id;
  const [selectedAdviceId, setSelectedAdviceId] = useState("");
  const adviceId = priorAdvice.some((job) => job.id === selectedAdviceId) ? selectedAdviceId : priorAdvice[0]?.id;
  const job = useJob(adviceId);
  const result = useQuery({
    queryKey: ["improvement-advice-report", adviceId],
    queryFn: ({ signal }) => api.result("improvement-advice", adviceId!, signal),
    enabled: Boolean(adviceId && job.data?.status === "SUCCEEDED"),
    retry: false,
  });
  const report = reportFrom(result.data?.artifact);
  const comparisonId = searchParams.get("comparison_job") ?? undefined;
  const submit = useMutation({
    mutationFn: () => api.submitImprovementAdvice(experimentId, {
      training_job_id: selectedTrainingId,
      ...(failureId ? { failure_analysis_job_id: failureId } : {}),
      ...(comparisonId ? { model_comparison_job_id: comparisonId } : {}),
    }),
    onSuccess: async (created) => {
      setSelectedAdviceId(created.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["improvement-advice-jobs", experimentId, selectedTrainingId] }),
        queryClient.invalidateQueries({ queryKey: ["job", created.id] }),
      ]);
    },
  });

  if (!trainingRuns.length) return <section className="failure-report-section"><EmptyState title="No verified training run" description="Improvement advice requires a successful run with verified F1-A evidence." /></section>;
  return <section className="failure-report-section improvement-advisor" aria-labelledby="improve-title">
    <div className="failure-section-heading"><div><span className="eyebrow">EVIDENCE-GROUNDED HYPOTHESES</span><h2 id="improve-title">Improve</h2></div><span className="failure-exploratory-label">Human review required</span></div>
    <p className="failure-note">Advice is deterministic and read-only. It does not change an approved plan or launch training. Repeated selection on validation evidence is exploratory; prefer an untouched final test set.</p>
    <div className="failure-control-grid">
      <label className="failure-control-field"><span>Baseline training run</span><select aria-label="Advisor baseline training run" value={selectedTrainingId} onChange={(event) => { setTrainingJobId(event.target.value); setSelectedFailureId(""); setSelectedAdviceId(""); }}>
        {trainingRuns.map((item) => <option key={item.id} value={item.id}>{item.id.slice(0, 12)}… · {new Date(item.updated_at).toLocaleString()}</option>)}
      </select></label>
      <label className="failure-control-field"><span>Verified F1-B report</span><select aria-label="Advisor failure analysis report" value={failureId ?? ""} onChange={(event) => setSelectedFailureId(event.target.value)}>
        <option value="">F1-A only · allow zero recommendations</option>
        {failures.map((item) => <option key={item.id} value={item.id}>{item.id.slice(0, 12)}… · verified</option>)}
      </select></label>
      <p className="failure-note">F1-D source: {comparisonId ? `${comparisonId.slice(0, 12)}… from Compare Models` : "no comparison selected; open a verified comparison to include its trade-offs"}</p>
      <Button onClick={() => submit.mutate()} disabled={submit.isPending || failureJobsQuery.isPending || !selectedTrainingId}>
        {submit.isPending ? "Queueing advice…" : "Generate evidence review"}
      </Button>
    </div>
    {(failureJobsQuery.error || adviceJobsQuery.error) && <ErrorNotice message="Earlier evidence or advice could not be loaded. Retry the affected request." onRetry={() => { void failureJobsQuery.refetch(); void adviceJobsQuery.refetch(); }} />}
    {submit.error && <ErrorNotice message={submit.error instanceof Error ? submit.error.message : "Advice could not be queued."} />}
    {adviceId && job.data && <div className="failure-run-strip"><StatusBadge status={job.data.status} /><span>{job.data.progress?.message ?? job.data.failure_reason ?? "Durable advisor job"}</span></div>}
    {adviceJobsQuery.isPending && <Loading label="Loading saved advice reports…" />}
    {result.isPending && adviceId && job.data?.status === "SUCCEEDED" && <Loading label="Verifying saved advice report…" />}
    {result.error && <ErrorNotice message="The persisted advice report failed verification or is stale." onRetry={() => void result.refetch()} />}
    {report && <>
      <div className="failure-safe-policy" role="status"><strong>{report.status === "available" ? `${report.recommendations.length} supported hypothesis(es)` : "INSUFFICIENT_EVIDENCE"}</strong><span>Report SHA-256 {report.report_sha256} · verified by the API on retrieval. No training was started.</span></div>
      {report.reason_codes.length > 0 && <p className="failure-note">Evidence status: {report.reason_codes.join(", ")}</p>}
      {report.recommendations.length === 0 ? <EmptyState title="No recommendation met its evidence rule" description="The advisor will return zero recommendations when the verified evidence does not support a hypothesis." /> : <ol className="improvement-recommendations">{report.recommendations.map((item) => <li key={item.recommendation_id}>
        <article className="failure-cohort-card"><div className="failure-section-heading"><div><span className="eyebrow">#{item.rank} · {item.rule_id}</span><h3>{item.category.replaceAll("_", " ")}</h3></div><span className="failure-evidence-tag">{item.evidence_strength.replaceAll("_", " ")}</span></div>
          <h4>Observed evidence</h4><pre>{JSON.stringify(item.observed_evidence, null, 2)}</pre>
          <h4>Hypothesis</h4><p>{item.hypothesis}</p>
          <h4>Proposed experiment · {item.proposed_experiment.proposal_type}</h4><p>{JSON.stringify(item.proposed_experiment.supported_change)}</p>
          <h4>Validation</h4><ul>{item.proposed_experiment.validation_metrics.map((metric) => <li key={metric}>{metric}</li>)}{item.proposed_experiment.acceptance_criteria.map((criteria) => <li key={criteria}>{criteria}</li>)}</ul>
          <h4>Trade-offs and limitations</h4><ul>{[...item.expected_trade_offs, ...item.limitations].map((limitation, index) => <li key={`${index}-${limitation}`}>{limitation}</li>)}</ul>
        </article>
      </li>)}</ol>}
      <details className="failure-limitations"><summary>Provenance and report limitations</summary><pre>{JSON.stringify(report.evidence_identity, null, 2)}</pre><ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul></details>
    </>}
  </section>;
}
