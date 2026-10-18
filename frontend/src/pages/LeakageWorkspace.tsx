import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, CircleAlert, Database, FileCheck2, Fingerprint, Play, ShieldAlert } from "../components/icons";
import { toast } from "sonner";
import { Button, EmptyState, ErrorNotice, Input, Loading, StatusBadge } from "../components/ui";
import { useJob } from "../hooks/useJob";
import { api, type LeakageDecision, type LeakageFinding, type LeakagePlanRevision, type ProjectPlanOption } from "../lib/api";
import { formatDate, humanize } from "../lib/format";
import "./leakage.css";

const ACTIVE = new Set(["QUEUED", "RUNNING"]);
const ACTIONS: { value: LeakageDecision["decision"]; label: string; help: string }[] = [
  { value: "exclude_features", label: "Exclude selected features", help: "Create a new pending plan revision with only the columns you choose removed." },
  { value: "dismiss", label: "Dismiss finding", help: "Record that this evidence is not relevant to the intended prediction setting." },
  { value: "acknowledge", label: "Acknowledge risk", help: "Record that you reviewed the risk and intend to continue with the current plan." },
  { value: "expected", label: "Mark as expected", help: "Record that this relationship is intentional for the experiment." },
];

function display(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not recorded";
  if (typeof value === "number") return value.toLocaleString();
  if (typeof value === "string" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function summarizePlanChange(change: Record<string, unknown>): string {
  const before = change.before;
  const after = change.after;
  if (!Array.isArray(before) || !Array.isArray(after)) {
    return `Before: ${display(before)} · After: ${display(after)}`;
  }
  const names = (values: unknown[]) => values.map((value) => {
    if (typeof value === "string") return value;
    if (typeof value === "object" && value !== null && "name" in value && typeof value.name === "string") return value.name;
    return JSON.stringify(value);
  });
  const beforeNames = names(before);
  const afterNames = names(after);
  const removed = beforeNames.filter((name) => !afterNames.includes(name));
  const added = afterNames.filter((name) => !beforeNames.includes(name));
  const changes = [
    ...(removed.length ? [`Removed: ${removed.join(", ")}`] : []),
    ...(added.length ? [`Added: ${added.join(", ")}`] : []),
  ];
  return changes.length ? changes.join(" · ") : "List values changed";
}

function FindingCard({ finding, selected, onSelect }: { finding: LeakageFinding; selected: boolean; onSelect: () => void }) {
  return <button type="button" className={`leak-finding${selected ? " is-selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
    <span className="leak-finding-top"><span className={`leak-pill leak-${finding.status}`}>{humanize(finding.status)}</span><span className={`leak-severity leak-severity-${finding.severity}`}>{humanize(finding.severity)}</span></span>
    <strong>{humanize(finding.detector)}</strong>
    <span className="leak-expression">{finding.explanation}</span>
    <span className="leak-column-list">{finding.columns.map((column) => <code key={column}>{column}</code>)}</span>
    <small>{finding.verification_scope.replaceAll("_", " ")} · {finding.rows_checked.toLocaleString()} rows checked</small>
  </button>;
}

function CoverageStatus({ status }: { status: string }) {
  const passed = status === "passed" || status === "findings";
  return <span className={`leak-coverage-status${passed ? " is-complete" : " is-limited"}`}><i aria-hidden="true" />{humanize(status)}</span>;
}

export function LeakageWorkspacePage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [selectedPlanId, setSelectedPlanId] = useState("");
  const [selectedTrainingJobId, setSelectedTrainingJobId] = useState("");
  const [selectedScanId, setSelectedScanId] = useState("");
  const [selectedFindingId, setSelectedFindingId] = useState("");
  const [decisionType, setDecisionType] = useState<LeakageDecision["decision"]>("exclude_features");
  const [selectedColumns, setSelectedColumns] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [decisionId, setDecisionId] = useState("");
  const [approvalJobId, setApprovalJobId] = useState("");
  const [scanIdempotencyKey, setScanIdempotencyKey] = useState(() => crypto.randomUUID());
  const [decisionIdempotencyKey, setDecisionIdempotencyKey] = useState(() => crypto.randomUUID());

  const projectQuery = useQuery({ queryKey: ["project", projectId], queryFn: ({ signal }) => api.project(projectId, signal) });
  const plansQuery = useQuery({ queryKey: ["project-plans", projectId], queryFn: ({ signal }) => api.projectPlans(projectId, signal), enabled: projectQuery.isSuccess });
  const currentPlanQuery = useQuery({ queryKey: ["current-project-plan", projectId], queryFn: ({ signal }) => api.currentProjectPlan(projectId, signal), enabled: projectQuery.isSuccess });
  const selectedPlanIdentity = currentPlanQuery.data?.selected ? currentPlanQuery.data.plan_identity : undefined;
  const trainingRunsQuery = useQuery({
    queryKey: ["leakage-training-runs", projectId, selectedPlanIdentity],
    queryFn: ({ signal }) => api.leakageTrainingRuns(projectId, signal),
    enabled: Boolean(currentPlanQuery.data?.selected),
  });
  const scanListQuery = useQuery({
    queryKey: ["leakage-scans", projectId],
    queryFn: ({ signal }) => api.leakageScans(projectId, signal),
    enabled: projectQuery.isSuccess,
    refetchInterval: (query) => (query.state.data?.items ?? []).some((item) => ACTIVE.has(item.status)) ? 3_000 : false,
  });
  const scanId = selectedScanId || scanListQuery.data?.items[0]?.id || "";
  const scanJob = useJob(scanId || undefined);
  const selectedJob = scanJob.data ?? scanListQuery.data?.items.find((item) => item.id === scanId);
  const scanQuery = useQuery({
    queryKey: ["leakage-scan", projectId, scanId],
    queryFn: ({ signal }) => api.leakageScan(projectId, scanId, signal),
    enabled: Boolean(scanId && selectedJob?.status === "SUCCEEDED"),
    refetchInterval: selectedJob?.status === "SUCCEEDED" ? false : 3_000,
  });
  const findingsQuery = useQuery({
    queryKey: ["leakage-findings", projectId, scanId],
    queryFn: ({ signal }) => api.leakageFindings(projectId, scanId, signal),
    enabled: Boolean(scanId && selectedJob?.status === "SUCCEEDED"),
  });
  const coverageQuery = useQuery({
    queryKey: ["leakage-coverage", projectId, scanId],
    queryFn: ({ signal }) => api.leakageCoverage(projectId, scanId, signal),
    enabled: Boolean(scanId && selectedJob?.status === "SUCCEEDED"),
  });
  const decisionsQuery = useQuery({
    queryKey: ["leakage-decisions", projectId],
    queryFn: ({ signal }) => api.leakageDecisions(projectId, signal),
    enabled: projectQuery.isSuccess,
  });
  const currentPlan = currentPlanQuery.data;
  const trainingRuns = trainingRunsQuery.data?.items ?? [];
  const planOptions = useMemo(() => plansQuery.data?.items ?? [], [plansQuery.data]);
  const selectedFinding = useMemo(
    () => (findingsQuery.data?.items ?? []).find((finding) => finding.finding_id === selectedFindingId) ?? findingsQuery.data?.items[0],
    [findingsQuery.data, selectedFindingId],
  );
  const activePredictors = new Set(currentPlan?.selected
    ? Object.values(currentPlan.plan.configurations).flatMap((config) => config.preprocessing.included_columns)
    : []);
  const eligibleExclusions = (selectedFinding?.columns ?? []).filter((column) => activePredictors.has(column) && column !== selectedFinding?.target);
  const previewMutation = useMutation({
    mutationFn: () => api.previewLeakageRevision(projectId, scanId, {
      finding_id: selectedFinding!.finding_id,
      decision: "exclude_features",
      selected_columns: selectedColumns,
      ...(reason.trim() ? { reason: reason.trim() } : {}),
    }),
  });
  const decisionMutation = useMutation({
    mutationFn: () => api.recordLeakageDecision(
      projectId,
      scanId,
      {
        finding_id: selectedFinding!.finding_id,
        decision: decisionType,
        ...(decisionType === "exclude_features" ? { selected_columns: selectedColumns } : {}),
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      },
      decisionIdempotencyKey,
    ),
    onSuccess: async (decision) => {
      setDecisionId(decision.decision_id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["leakage-decisions", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["current-project-plan", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["project-plans", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["project", projectId] }),
      ]);
      toast.success("Decision recorded", { description: decision.requires_approval ? "A pending plan revision is ready for review." : "The review is now part of the Decision Ledger." });
      setReason("");
      setSelectedColumns([]);
      setDecisionIdempotencyKey(crypto.randomUUID());
      previewMutation.reset();
    },
  });
  const revisionQuery = useQuery({
    queryKey: ["leakage-plan-revision", projectId, decisionId],
    queryFn: ({ signal }) => api.leakagePlanRevision(projectId, decisionId, signal),
    enabled: Boolean(decisionId),
  });
  const approvalJobState = useJob(approvalJobId || undefined);
  const approveMutation = useMutation({
    mutationFn: (revision: LeakagePlanRevision) => api.approveLeakageRevision(projectId, revision.decision.decision_id, revision.plan_identity),
    onSuccess: async (job) => {
      setApprovalJobId(job.id);
      toast.success("Approval submitted", { description: "The existing approval worker is processing this plan revision." });
      await queryClient.invalidateQueries({ queryKey: ["project-plans", projectId] });
    },
  });
  const selectPlanMutation = useMutation({
    mutationFn: (option: ProjectPlanOption) => api.selectProjectPlan(projectId, {
      plan_id: option.plan_id,
      plan_identity: option.plan_identity,
      expected_current_identity: currentPlan?.selected ? currentPlan.plan_identity : null,
    }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["current-project-plan", projectId] }),
        queryClient.invalidateQueries({ queryKey: ["project", projectId] }),
      ]);
      toast.success("Project plan selected", { description: "Leakage scans will be bound to this exact plan identity." });
    },
  });
  const scanMutation = useMutation({
    mutationFn: () => api.submitLeakageScan(projectId, scanIdempotencyKey, selectedTrainingJobId || undefined),
    onSuccess: async (job) => {
      setSelectedScanId(job.id);
      setScanIdempotencyKey(crypto.randomUUID());
      await queryClient.invalidateQueries({ queryKey: ["leakage-scans", projectId] });
      toast.success("Leakage scan queued", { description: "The durable worker will publish verified evidence when it completes." });
    },
  });
  const project = projectQuery.data;
  useEffect(() => {
    const firstPlanOption = planOptions[0];
    if (!selectedPlanId && firstPlanOption) {
      setSelectedPlanId(currentPlan?.selected ? currentPlan.plan_id : firstPlanOption.plan_id);
    }
  }, [planOptions, selectedPlanId, currentPlan]);
  useEffect(() => {
    setSelectedTrainingJobId("");
  }, [selectedPlanIdentity]);
  useEffect(() => {
    const firstFinding = findingsQuery.data?.items[0];
    if (!selectedFindingId && firstFinding) {
      setSelectedFindingId(firstFinding.finding_id);
    }
  }, [findingsQuery.data, selectedFindingId]);
  useEffect(() => {
    if (selectedJob?.status === "SUCCEEDED") {
      void queryClient.invalidateQueries({ queryKey: ["leakage-scan", projectId, scanId] });
    }
  }, [selectedJob?.status, queryClient, projectId, scanId]);
  useEffect(() => {
    if (approvalJobState.data?.status === "SUCCEEDED") {
      void queryClient.invalidateQueries({ queryKey: ["leakage-plan-revision", projectId, decisionId] });
      void queryClient.invalidateQueries({ queryKey: ["current-project-plan", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["project-plans", projectId] });
    }
  }, [approvalJobState.data?.status, queryClient, projectId, decisionId]);

  if (projectQuery.isPending) return <Loading label="Loading leakage workspace…" />;
  if (projectQuery.error || !project) return <ErrorNotice message={projectQuery.error?.message ?? "Project is unavailable."} onRetry={() => void projectQuery.refetch()} />;
  if (plansQuery.isPending || currentPlanQuery.isPending || scanListQuery.isPending) return <Loading label="Loading plans and leakage history…" />;
  if (plansQuery.error || currentPlanQuery.error || scanListQuery.error) return <ErrorNotice message={(plansQuery.error ?? currentPlanQuery.error ?? scanListQuery.error)?.message ?? "Leakage workspace records could not be loaded."} onRetry={() => { void plansQuery.refetch(); void currentPlanQuery.refetch(); void scanListQuery.refetch(); }} />;
  const latest = scanListQuery.data?.items[0];
  const summary = scanQuery.data;
  const revision = revisionQuery.data;
  const preview = previewMutation.data;
  const previewMatches = Boolean(
    preview
    && selectedFinding
    && preview.finding_id === selectedFinding.finding_id
    && preview.selected_columns.join("\u0000") === selectedColumns.join("\u0000"),
  );
  const executionEvidence = coverageQuery.data?.execution_evidence;
  const executionRecord = typeof executionEvidence === "object" && executionEvidence !== null && !Array.isArray(executionEvidence)
    ? executionEvidence as Record<string, unknown>
    : null;

  return <main className="leak-workspace" data-testid="leakage-workspace">
    <div className="leak-breadcrumb"><Link to={`/projects/${projectId}`}><ArrowLeft size={14} />{project.name}</Link><span>/</span><span>Leakage &amp; shortcuts</span></div>
    <header className="leak-header">
      <div className="leak-title">
        <span className="leak-icon"><ShieldAlert size={21} /></span>
        <div><span className="project-eyebrow">DETECTION WORKSPACE</span><h1>Leakage &amp; shortcuts</h1><p>Review evidence against the registered dataset and selected plan.</p></div>
      </div>
      <Button disabled={!currentPlan?.selected || selectedPlanId !== currentPlan.plan_id || scanMutation.isPending} onClick={() => scanMutation.mutate()}><Play size={15} />{scanMutation.isPending ? "Submitting…" : "Run leakage scan"}</Button>
    </header>
    <section className="leak-context" aria-label="Current scan context">
      <div><Database size={15} /><span><small>Dataset</small><strong>{project.dataset_name}</strong><code title={project.dataset_hash}>{project.dataset_hash.slice(0, 14)}…</code></span></div>
      <div><span className="leak-context-mark">T</span><span><small>Target / task</small><strong>{currentPlan?.selected ? `${currentPlan.target} · ${humanize(currentPlan.task ?? "")}` : project.target ?? "Target not selected"}</strong></span></div>
      <div><FileCheck2 size={15} /><span><small>Selected plan</small><strong>{currentPlan?.selected ? currentPlan.plan_id.slice(0, 12) + "…" : "No plan selected"}</strong><em className={currentPlan?.selected ? `leak-approval leak-${currentPlan.approval_status}` : ""}>{currentPlan?.selected ? currentPlan.approval_status : "Select a plan"}</em></span></div>
      <div><Fingerprint size={15} /><span><small>Last scan</small><strong>{latest ? <StatusBadge status={latest.status} /> : "Not run"}</strong><code>{latest ? formatDate(latest.updated_at) : "No scan recorded"}</code></span></div>
    </section>

    <div className="leak-plan-bar">
      <label htmlFor="leak-plan-select">Plan revision</label>
      <select id="leak-plan-select" value={selectedPlanId} onChange={(event) => setSelectedPlanId(event.target.value)} disabled={!planOptions.length}>
        {planOptions.length === 0 && <option value="">No compatible plan available</option>}
        {planOptions.map((option) => <option value={option.plan_id} key={option.plan_id}>{option.plan_id.slice(0, 12)}… · {humanize(option.task)} · {option.approval_status}{option.source === "leakage_revision" ? " · correction" : ""}</option>)}
      </select>
      <Button variant="secondary" disabled={!selectedPlanId || selectPlanMutation.isPending || planOptions.find((item) => item.plan_id === selectedPlanId)?.plan_id === (currentPlan?.selected ? currentPlan.plan_id : null)} onClick={() => {
        const option = planOptions.find((item) => item.plan_id === selectedPlanId);
        if (option) selectPlanMutation.mutate(option);
      }}>{selectPlanMutation.isPending ? "Selecting…" : "Select plan"}</Button>
      {currentPlan?.selected && <span className="leak-plan-identity"><code title={currentPlan.plan_identity}>{currentPlan.plan_identity.slice(0, 16)}…</code><span className={`leak-approval leak-${currentPlan.approval_status}`}>{currentPlan.approval_status}</span></span>}
    </div>
    {currentPlan?.selected && <div className="leak-provenance-source">
      <div><label htmlFor="leak-training-run">Training execution evidence <span>optional</span></label><p>Choose a verified run from this exact plan to check partition contamination and recorded preprocessing fit boundaries. Leave it empty for a pre-training scan.</p></div>
      <select id="leak-training-run" value={selectedTrainingJobId} onChange={(event) => setSelectedTrainingJobId(event.target.value)} disabled={trainingRunsQuery.isPending}>
        <option value="">Pre-training scan · no authenticated run</option>
        {trainingRuns.map((run) => <option key={run.training_job_id} value={run.training_job_id}>{formatDate(run.created_at)} · {run.generator_backend} · {run.training_job_id.slice(0, 12)}…</option>)}
      </select>
      <Button variant="secondary" disabled={trainingRunsQuery.isFetching} onClick={() => void trainingRunsQuery.refetch()}>{trainingRunsQuery.isFetching ? "Checking…" : "Refresh runs"}</Button>
      {trainingRunsQuery.error && <ErrorNotice message={trainingRunsQuery.error.message} onRetry={() => void trainingRunsQuery.refetch()} />}
      {(trainingRunsQuery.data?.unsupported_successful_runs ?? 0) > 0 && <p className="leak-limitation"><CircleAlert size={15} />{trainingRunsQuery.data?.unsupported_successful_runs} successful historical run(s) do not contain verifiable split and pipeline artifacts.</p>}
      {trainingRunsQuery.data?.results_limited && <p className="leak-limitation"><CircleAlert size={15} />Run lookup reached its cap of {trainingRunsQuery.data.candidate_limit} jobs; older training executions were not checked.</p>}
    </div>}
    {selectPlanMutation.error && <ErrorNotice message={selectPlanMutation.error.message} onRetry={() => void plansQuery.refetch()} />}
    {!currentPlan?.selected && <div className="leak-notice"><CircleAlert size={17} /><span><strong>Select a plan revision before scanning.</strong> Historical or ambiguous plans are never selected automatically.</span></div>}
    {planOptions.length === 0 && <div className="leak-notice"><CircleAlert size={17} /><span><strong>No compatible plan is registered for this project.</strong> Choose a target and generate a plan from the registered dataset first. <Link className="text-link" to={`/datasets/${project.dataset_hash}?project=${encodeURIComponent(project.id)}&target=${encodeURIComponent(project.target ?? "")}`}>Open dataset review</Link></span></div>}
    {scanMutation.error && <ErrorNotice message={scanMutation.error.message} onRetry={() => scanMutation.reset()} />}

    {selectedJob && <section className="leak-scan-state" aria-label="Selected scan status">
      <div className="leak-scan-state-title"><div><span className="project-eyebrow">DURABLE SCAN JOB</span><h2>Scan execution</h2></div><StatusBadge status={selectedJob.status} /></div>
      <div className="leak-job-progress"><span>{selectedJob.progress?.stage ? humanize(selectedJob.progress.stage) : selectedJob.status === "SUCCEEDED" ? "Verified evidence available" : "Waiting for worker progress"}</span><span>{selectedJob.progress?.message ?? selectedJob.failure_reason ?? selectedJob.id}</span>{selectedJob.events_url && <Link className="text-link" to={`/jobs/${selectedJob.id}`}>Open job record <ArrowRight size={13} /></Link>}</div>
      {selectedJob.status === "FAILED" && <div className="leak-error">The scan failed. Existing evidence was not replaced. Review the job record and retry with a new scan.</div>}
      {selectedJob.status === "CANCELLED" && <div className="leak-error">The scan was cancelled. No completed verified result is shown.</div>}
      {scanQuery.error && <ErrorNotice message={scanQuery.error.message} onRetry={() => void scanQuery.refetch()} />}
    </section>}

    {summary && <section className="leak-summary" aria-label="Verified scan summary">
      <div className="leak-summary-heading"><div><span className="project-eyebrow">VERIFIED RESULT</span><h2>{summary.coverage_complete ? "Applicable checks completed" : "Coverage has limitations"}</h2><p>Scanner v{summary.scanner_version ?? "unknown"} · target {summary.target} · task {summary.task}</p></div><span className={summary.coverage_complete ? "leak-coverage-complete" : "leak-coverage-incomplete"}>{summary.coverage_complete ? "Coverage complete" : "Incomplete coverage"}</span></div>
      <div className="leak-metrics">
        <div><strong>{summary.confirmed_count ?? 0}</strong><span>Confirmed relationships</span></div>
        <div><strong>{summary.suspected_count ?? 0}</strong><span>Suspected risks</span></div>
        <div><strong>{summary.checks_passed ?? 0}</strong><span>Checks passed</span></div>
        <div><strong>{summary.checks_incomplete ?? 0}</strong><span>Incomplete</span></div>
        <div><strong>{summary.checks_unsupported ?? 0}</strong><span>Unsupported</span></div>
        <div><strong>{summary.inconclusive_count ?? 0}</strong><span>Inconclusive findings</span></div>
      </div>
      {!summary.coverage_complete && <p className="leak-limitation"><CircleAlert size={15} />No-finding results do not establish a clean dataset when checks were skipped, unsupported, failed, or incomplete.</p>}
    </section>}

    <div className="leak-main-grid">
      <section className="leak-panel leak-findings-panel">
        <header className="leak-panel-heading"><div><span className="project-eyebrow">ARTIFACT FINDINGS</span><h2>Findings</h2></div>{findingsQuery.data && <span>{findingsQuery.data.total} total</span>}</header>
        {!scanId ? <EmptyState title="No scan performed" description="Select a plan and run a leakage scan to create evidence for this project." /> : selectedJob?.status !== "SUCCEEDED" ? <p className="leak-muted">Findings become available only after the durable job completes and its artifact passes checksum verification.</p> : findingsQuery.isPending ? <Loading label="Verifying finding artifact…" /> : findingsQuery.error ? <ErrorNotice message={findingsQuery.error.message} onRetry={() => void findingsQuery.refetch()} /> : (findingsQuery.data?.items.length ?? 0) === 0 ? <EmptyState title={summary?.coverage_complete ? "No findings in completed checks" : "No findings in this scan"} description={summary?.coverage_complete ? "Applicable checks completed without emitting a finding." : "The scan did not emit findings, but coverage is incomplete. Review detector limitations before drawing conclusions."} /> : <div className="leak-finding-list">{findingsQuery.data!.items.map((finding) => <FindingCard key={finding.finding_id} finding={finding} selected={finding.finding_id === selectedFinding?.finding_id} onSelect={() => { setSelectedFindingId(finding.finding_id); setSelectedColumns([]); setDecisionIdempotencyKey(crypto.randomUUID()); previewMutation.reset(); }} />)}</div>}
      </section>

      <div className="leak-detail-column">
        {selectedFinding && <section className="leak-panel leak-evidence-panel" id="finding-evidence">
          <header className="leak-panel-heading"><div><span className="project-eyebrow">EVIDENCE INSPECTOR</span><h2>{humanize(selectedFinding.detector)}</h2></div><span className={`leak-pill leak-${selectedFinding.status}`}>{humanize(selectedFinding.status)}</span></header>
          <p className="leak-explanation">{selectedFinding.explanation}</p>
          <div className="leak-evidence-columns">{selectedFinding.columns.map((column) => <code key={column}>{column}</code>)}</div>
          <dl className="leak-evidence-grid">
            <div><dt>Detector</dt><dd>{selectedFinding.detector} · v{selectedFinding.detector_version}</dd></div>
            <div><dt>Verification scope</dt><dd>{selectedFinding.verification_scope.replaceAll("_", " ")}</dd></div>
            <div><dt>Rows checked</dt><dd>{selectedFinding.rows_checked.toLocaleString()}</dd></div>
            <div><dt>Sample size</dt><dd>{selectedFinding.sample_size.toLocaleString()}</dd></div>
          </dl>
          <div className="leak-evidence-stats">{Object.entries(selectedFinding.evidence).slice(0, 8).map(([key, value]) => <div key={key}><span>{humanize(key.replaceAll("_", " "))}</span><strong>{display(value)}</strong></div>)}</div>
          {selectedFinding.limitations.length > 0 && <div className="leak-limitations"><strong>Limitations</strong><ul>{selectedFinding.limitations.map((item) => <li key={item}>{item}</li>)}</ul></div>}
          <details className="leak-raw-evidence"><summary>Raw evidence, resource limits, and provenance</summary><pre>{JSON.stringify({ evidence: selectedFinding.evidence, resource_usage: selectedFinding.resource_usage, sampling_strategy: selectedFinding.sampling_strategy, resource_limits: summary?.verification_provenance?.limits, detector_versions: summary?.verification_provenance?.detector_versions, dataset_fingerprint: summary?.dataset_fingerprint, schema_fingerprint: summary?.schema_fingerprint }, null, 2)}</pre></details>
        </section>}

        {coverageQuery.data && <section className="leak-panel">
          <header className="leak-panel-heading"><div><span className="project-eyebrow">ANALYSIS SCOPE</span><h2>Detector coverage</h2></div></header>
          <div className="leak-coverage-list">{coverageQuery.data.coverage.map((item) => <div key={item.detector} className="leak-coverage-row"><div><strong>{humanize(item.detector)}</strong><small>{item.detector} · v{item.detector_version}</small>{item.reason && <p>{item.reason}</p>}</div><CoverageStatus status={item.status} /></div>)}</div>
          {executionRecord?.status === "verified_execution" ? <div className="leak-execution-provenance"><strong>Verified training execution</strong><span>Run <code>{String(executionRecord.training_job_id)}</code> · split <code>{String(executionRecord.split_identity)}</code></span><span>{String(executionRecord.generator_backend)} · {display(executionRecord.pipeline_event_count)} verified pipeline events</span></div> : <p className="leak-limitation"><CircleAlert size={15} />{typeof executionRecord?.reason === "string" ? executionRecord.reason : "No authenticated training execution was selected; partition contamination and pipeline execution checks remain unsupported."}</p>}
          {coverageQuery.data.split_identity && <p className="leak-provenance-note">Cross-partition checks used the verified assignment artifact bound to this split identity.</p>}
        </section>}
      </div>
    </div>

    {selectedFinding && <section className="leak-panel leak-review-panel">
      <header className="leak-panel-heading"><div><span className="project-eyebrow">REVIEW ACTION</span><h2>Record a decision</h2></div><span className="leak-domain-note">Mathematical evidence and deployment-time availability are separate questions.</span></header>
      <div className="leak-review-grid">
        <div className="leak-review-form">
          <label htmlFor="leak-action">Decision</label>
          <select id="leak-action" value={decisionType} onChange={(event) => { setDecisionType(event.target.value as LeakageDecision["decision"]); setSelectedColumns([]); setDecisionIdempotencyKey(crypto.randomUUID()); previewMutation.reset(); }}>
            {ACTIONS.map((action) => <option key={action.value} value={action.value}>{action.label}</option>)}
          </select>
          <p className="leak-muted">{ACTIONS.find((action) => action.value === decisionType)?.help}</p>
          {decisionType === "exclude_features" && <fieldset className="leak-column-choices"><legend>Choose active predictors to exclude</legend>{eligibleExclusions.length ? eligibleExclusions.map((column) => <label key={column}><input type="checkbox" checked={selectedColumns.includes(column)} onChange={(event) => { setDecisionIdempotencyKey(crypto.randomUUID()); setSelectedColumns((current) => event.target.checked ? [...current, column] : current.filter((value) => value !== column)); }} /><code>{column}</code></label>) : <p className="leak-muted">This finding has no involved columns active in the selected plan.</p>}</fieldset>}
          <label htmlFor="leak-reason">Reason <span>optional</span></label>
          <Input id="leak-reason" value={reason} onChange={(event) => { setReason(event.target.value); setDecisionIdempotencyKey(crypto.randomUUID()); previewMutation.reset(); }} maxLength={4000} placeholder="Add context for the Decision Ledger" />
          {decisionType === "exclude_features" && <Button variant="secondary" disabled={!selectedColumns.length || previewMutation.isPending} onClick={() => previewMutation.mutate()}>{previewMutation.isPending ? "Validating plan…" : "Preview plan changes"}</Button>}
          {decisionType !== "exclude_features" && <Button disabled={decisionMutation.isPending} onClick={() => decisionMutation.mutate()}>{decisionMutation.isPending ? "Recording…" : "Confirm decision"}</Button>}
          {(previewMutation.error || decisionMutation.error || approveMutation.error) && <p className="leak-error" role="alert">{(previewMutation.error ?? decisionMutation.error ?? approveMutation.error)?.message}</p>}
          {decisionMutation.error && <Button variant="secondary" onClick={() => decisionMutation.mutate()}>Retry decision</Button>}
        </div>
        {decisionType === "exclude_features" && <div className="leak-diff-preview" aria-live="polite">
          <span className="project-eyebrow">PROPOSED PLAN DIFF</span>
          {!previewMatches || !preview ? <div className="leak-diff-empty"><Fingerprint size={19} /><p>Choose explicit columns and preview the validated revision. No plan is changed until you confirm.</p></div> : <>
            <div className="leak-diff-identities"><span><small>Base plan</small><code>{preview.base_plan_identity}</code></span><ArrowRight size={15} /><span><small>Proposed plan</small><code>{preview.proposed_plan_identity}</code></span></div>
            <div className="leak-change-summary"><strong>Selected exclusions</strong><span>{preview.selected_columns.map((column) => <code key={column}>{column}</code>)}</span></div>
            <ul className="leak-change-list">{preview.changes.map((change, index) => <li key={index}><code>{String(change.path ?? "plan")}</code><span>{humanize(String(change.operation ?? "change"))}</span><strong>{summarizePlanChange(change)}</strong></li>)}</ul>
            <p className="leak-approval-note"><FileCheck2 size={15} />This proposed revision remains pending until the existing approval workflow accepts it.</p>
            <Button disabled={decisionMutation.isPending} onClick={() => decisionMutation.mutate()}>{decisionMutation.isPending ? "Saving revision…" : "Confirm exclusion decision"}</Button>
          </>}
        </div>}
      </div>
    </section>}

    {revision && <section className="leak-panel leak-revision-panel">
      <header className="leak-panel-heading"><div><span className="project-eyebrow">CORRECTIVE ACTION</span><h2>Proposed plan revision</h2></div><span className={`leak-approval leak-${revision.approval_status}`}>{revision.approval_status}</span></header>
      <div className="leak-revision-summary"><span>Decision <code>{revision.decision.decision_id.slice(0, 16)}…</code></span><span>Ledger event {revision.decision.ledger_run_id.slice(0, 12)}… · {revision.decision.ledger_sequence}</span><span>Removed predictors {revision.decision.removed_predictors.map((name) => <code key={name}>{name}</code>)}</span></div>
      {revision.approval_status === "pending" && <div className="leak-approve-actions"><p>Review the diff above. Approval creates the existing immutable approval record; training is not started.</p><Button disabled={approveMutation.isPending || approvalJobState.data?.status === "RUNNING"} onClick={() => approveMutation.mutate(revision)}><Check size={15} />{approveMutation.isPending ? "Submitting approval…" : "Approve revised plan"}</Button></div>}
      {approvalJobState.data && <div className="leak-job-progress"><StatusBadge status={approvalJobState.data.status} /><span>{approvalJobState.data.progress?.stage ?? "Approval job"}</span><span>{approvalJobState.data.progress?.message ?? approvalJobState.data.id}</span></div>}
      {revision.approval_status === "approved" && <p className="leak-success"><Check size={15} />Approved through the existing plan approval workflow. The original plan remains unchanged.</p>}
    </section>}

    <section className="leak-panel leak-ledger-panel">
      <header className="leak-panel-heading"><div><span className="project-eyebrow">APPEND-ONLY REVIEW HISTORY</span><h2>Decision Ledger</h2></div><span>{decisionsQuery.data?.items.length ?? 0} records</span></header>
      {decisionsQuery.isPending ? <Loading label="Loading project decision history…" /> : decisionsQuery.error ? <ErrorNotice message={decisionsQuery.error.message} onRetry={() => void decisionsQuery.refetch()} /> : decisionsQuery.data?.items.length ? <div className="leak-ledger-list">{[...decisionsQuery.data.items].reverse().map((decision) => <article key={decision.decision_id}><span className="leak-ledger-mark"><Check size={13} /></span><div><strong>{humanize(decision.decision)}</strong><p>{decision.reason ?? `Reviewed finding ${decision.finding_id.slice(0, 12)}…`}</p><small>Scan <code>{decision.scan_id.slice(0, 12)}…</code> · finding <code>{decision.finding_id.slice(0, 12)}…</code> · sequence {decision.ledger_sequence}</small>{decision.proposed_plan_identity && <p>Proposed plan <code>{decision.proposed_plan_identity.slice(0, 16)}…</code> · {decision.selected_columns.join(", ")}</p>}</div><a href={`#finding-evidence`} onClick={() => { setSelectedScanId(decision.scan_id); setSelectedFindingId(decision.finding_id); }}>Inspect evidence</a></article>)}</div> : <EmptyState title="No review decisions yet" description="Dismissals, acknowledgements, expected relationships, and feature exclusions appear here after they are persisted." />}
    </section>
  </main>;
}
