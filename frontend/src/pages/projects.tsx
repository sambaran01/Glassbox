import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Database, FileCode2, FolderKanban, Package, Play, Save } from "lucide-react";
import { toast } from "sonner";
import { EdaReport, LedgerRecords } from "../components/EdaReport";
import { JobProgress } from "../components/JobProgress";
import { MagicBentoCard } from "../components/effects/MagicBentoCard";
import { useJob } from "../hooks/useJob";
import { api, type ExperimentRun, type JobRecord } from "../lib/api";
import { formatDate, humanize } from "../lib/format";
import { Button, DataTable, EmptyState, ErrorNotice, Input, Loading, StatusBadge } from "../components/ui";

const ACTIVE = new Set<JobRecord["status"]>(["QUEUED", "RUNNING"]);

function objectValue(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function parseJson(value: string | unknown): unknown {
  if (typeof value !== "string") return value;
  try { return JSON.parse(value) as unknown; } catch { return null; }
}

function Metric({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="workspace-metric"><span>{label}</span><strong className={mono ? "mono" : ""}>{value}</strong></div>;
}

function WorkspaceCard({ title, eyebrow, action, children, className = "" }: {
  title: string;
  eyebrow?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return <MagicBentoCard className={`project-card ${className}`}>
    <section aria-label={title}>
      <header className="project-card-header">
        <div>{eyebrow && <span className="project-eyebrow">{eyebrow}</span>}<h2>{title}</h2></div>
        {action}
      </header>
      <div className="project-card-body">{children}</div>
    </section>
  </MagicBentoCard>;
}

export function ProjectsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: ["projects"], queryFn: ({ signal }) => api.projects(signal) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const [name, setName] = useState("");
  const [datasetHash, setDatasetHash] = useState("");
  const [target, setTarget] = useState("");
  const create = useMutation({
    mutationFn: () => api.createProject({ name: name.trim(), dataset_hash: datasetHash, ...(target.trim() ? { target: target.trim() } : {}) }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Project created", { description: `${project.name} is linked to ${project.dataset_name}.` });
      void navigate(`/projects/${project.id}`);
    },
  });

  if (projects.isPending || datasets.isPending) return <Loading label="Loading projects and registered datasets…" />;
  if (projects.error || datasets.error) return <ErrorNotice message={(projects.error ?? datasets.error)?.message ?? "The workspace could not be loaded."} onRetry={() => { void projects.refetch(); void datasets.refetch(); }} />;
  const records = projects.data ?? [];
  const registeredDatasets = datasets.data ?? [];
  return <div className="projects-index">
    <div className="project-page-heading">
      <div><span className="project-eyebrow">GLASSBOX / WORKSPACE</span><h1>Projects</h1><p>Dataset-anchored workspaces for reviewable ML experiments.</p></div>
      <span className="project-count mono">{records.length.toString().padStart(2, "0")} WORKSPACES</span>
    </div>
    <div className="projects-index-grid">
      <WorkspaceCard title="Recent projects" eyebrow="WORKSPACES" className="projects-list-card">
        {records.length ? <div className="project-list">{records.map((project) => <Link className="project-list-row" key={project.id} to={`/projects/${project.id}`}>
          <span className="project-list-icon"><FolderKanban size={17} /></span>
          <span className="project-list-main"><strong>{project.name}</strong><small title={project.dataset_name}>{project.dataset_name} · {project.rows.toLocaleString()} rows · {project.columns} columns</small></span>
          <span className="project-list-target">{project.target ? `target ${project.target}` : "target not set"}</span>
          <ArrowUpRight size={15} aria-hidden="true" />
        </Link>)}</div> : <EmptyState title="No projects yet" description="Create a workspace from a registered dataset. Upload data first if your dataset list is empty." action={registeredDatasets.length === 0 ? <Link className="button button-primary" to="/datasets/upload">Upload dataset</Link> : undefined} />}
      </WorkspaceCard>
      <WorkspaceCard title="New project" eyebrow="START WITH REGISTERED DATA" className="project-create-card">
        {registeredDatasets.length === 0 ? <div className="project-create-empty"><Database size={19} /><p>Projects start from a dataset that has completed ingestion.</p><Link className="text-link" to="/datasets/upload">Upload a CSV or Parquet file →</Link></div> : <form className="project-create-form" onSubmit={(event) => { event.preventDefault(); create.mutate(); }}>
          <label htmlFor="project-name">Project name</label>
          <Input id="project-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Churn analysis" maxLength={200} required />
          <label htmlFor="project-dataset">Registered dataset</label>
          <select id="project-dataset" className="field-control" value={datasetHash} onChange={(event) => setDatasetHash(event.target.value)} required>
            <option value="">Select a dataset…</option>
            {registeredDatasets.map((dataset) => <option value={dataset.dataset_hash} key={dataset.id}>{dataset.name} · {dataset.rows.toLocaleString()} rows</option>)}
          </select>
          <label htmlFor="project-target">Target column <span>optional</span></label>
          <Input id="project-target" value={target} onChange={(event) => setTarget(event.target.value)} placeholder="Choose after reviewing EDA" maxLength={256} />
          <p className="project-form-note">The dataset identity is immutable. Target-aware EDA and the approved plan remain separate review steps.</p>
          <Button disabled={create.isPending || !name.trim() || !datasetHash}><FolderKanban size={15} />{create.isPending ? "Creating…" : "Create project"}</Button>
          {create.error && <p className="form-error" role="alert">{create.error.message}</p>}
        </form>}
      </WorkspaceCard>
    </div>
  </div>;
}

export function ProjectWorkspacePage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const projectQuery = useQuery({ queryKey: ["project", projectId], queryFn: ({ signal }) => api.project(projectId, signal) });
  const jobsQuery = useQuery({
    queryKey: ["project-jobs", projectId],
    queryFn: ({ signal }) => api.projectJobs(projectId, signal),
    enabled: projectQuery.isSuccess,
    refetchInterval: (query) => (query.state.data ?? []).some((job) => ACTIVE.has(job.status)) ? 4_000 : false,
  });
  const experimentsQuery = useQuery({ queryKey: ["experiments"], queryFn: ({ signal }) => api.experiments(signal), enabled: projectQuery.isSuccess });
  const datasetQuery = useQuery({ queryKey: ["dataset", projectQuery.data?.dataset_hash], queryFn: ({ signal }) => api.dataset(projectQuery.data!.dataset_hash, signal), enabled: projectQuery.isSuccess });
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [scriptOpen, setScriptOpen] = useState(false);
  const update = useMutation({
    mutationFn: () => api.updateProject(projectId, { name: name.trim(), target: target.trim() || null }),
    onSuccess: (project) => {
      queryClient.setQueryData(["project", projectId], project);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Project settings saved");
    },
  });
  const project = projectQuery.data;
  useEffect(() => {
    if (!project) return;
    setName(project.name);
    setTarget(project.target ?? "");
  }, [project]);
  const dataset = datasetQuery.data;
  const relatedExperiments = useMemo(
    () => (experimentsQuery.data ?? []).filter((item) => item.dataset_version_id === project?.dataset_version_id),
    [experimentsQuery.data, project?.dataset_version_id],
  );
  const experimentKey = relatedExperiments.map((item) => item.id).join(",");
  const experimentJobsQuery = useQuery({
    queryKey: ["project-experiment-jobs", projectId, experimentKey],
    queryFn: async ({ signal }) => (await Promise.all(relatedExperiments.slice(0, 12).map((item) => api.experimentJobs(item.id, signal)))).flat(),
    enabled: experimentsQuery.isSuccess && relatedExperiments.length > 0,
  });
  const runKey = relatedExperiments.map((item) => item.id).join(",");
  const runsQuery = useQuery({
    queryKey: ["project-runs", projectId, runKey],
    queryFn: async ({ signal }) => (await Promise.all(relatedExperiments.slice(0, 12).map((item) => api.experimentRuns(item.id, signal)))).flat(),
    enabled: experimentsQuery.isSuccess && relatedExperiments.length > 0,
  });
  const relatedJobs = Array.from(new Map([...(jobsQuery.data ?? []), ...(experimentJobsQuery.data ?? [])].map((job) => [job.id, job])).values())
    .sort((first, second) => second.created_at.localeCompare(first.created_at) || second.id.localeCompare(first.id));
  const latestEda = relatedJobs.find((job) => job.kind === "eda");
  const latestSuccessfulEda = relatedJobs.find((job) => job.kind === "eda" && job.status === "SUCCEEDED");
  const latestPlan = relatedJobs.find((job) => job.kind === "plan");
  const trainingJob = relatedJobs.find((job) => job.kind === "training");
  const successfulTraining = relatedJobs.find((job) => job.kind === "training" && job.status === "SUCCEEDED");
  const verificationJob = relatedJobs.find((job) => job.kind === "verification");
  const predictionJob = relatedJobs.find((job) => job.kind === "prediction");
  const activeJobState = useJob(trainingJob?.id);
  const currentTraining = activeJobState.data ?? trainingJob;
  const edaResult = useQuery({ queryKey: ["project-eda-result", latestSuccessfulEda?.id], queryFn: ({ signal }) => api.result("eda", latestSuccessfulEda!.id, signal), enabled: latestSuccessfulEda?.status === "SUCCEEDED" });
  const planQuery = useQuery({ queryKey: ["plan", latestPlan?.id], queryFn: ({ signal }) => api.plan(latestPlan!.id, signal), enabled: latestPlan?.status === "SUCCEEDED" });
  const trainingResult = useQuery({ queryKey: ["result", "training", successfulTraining?.id], queryFn: ({ signal }) => api.result("training", successfulTraining!.id, signal), enabled: successfulTraining?.status === "SUCCEEDED" });
  const artifactsQuery = useQuery({ queryKey: ["job-artifacts", successfulTraining?.id], queryFn: ({ signal }) => api.artifacts(successfulTraining!.id, signal), enabled: successfulTraining?.status === "SUCCEEDED" });
  const artifactIds = new Set((artifactsQuery.data?.artifacts ?? []).filter((item) => item.available !== false).map((item) => item.id));
  const configurationQuery = useQuery({ queryKey: ["artifact-json", successfulTraining?.id, "configuration"], queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "configuration", signal), enabled: Boolean(successfulTraining && artifactIds.has("configuration")) });
  const preprocessingQuery = useQuery({ queryKey: ["artifact-json", successfulTraining?.id, "preprocessing"], queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "preprocessing", signal), enabled: Boolean(successfulTraining && artifactIds.has("preprocessing")) });
  const ledgerQuery = useQuery({ queryKey: ["artifact-json", successfulTraining?.id, "decision-ledger"], queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "decision-ledger", signal), enabled: Boolean(successfulTraining && artifactIds.has("decision-ledger")) });
  const scriptQuery = useQuery({ queryKey: ["artifact-text", successfulTraining?.id, "training-script"], queryFn: ({ signal }) => api.artifactText(successfulTraining!.id, "training-script", signal), enabled: scriptOpen && Boolean(successfulTraining && artifactIds.has("training-script")), staleTime: 60_000 });
  const verificationResult = useQuery({ queryKey: ["result", "verification", verificationJob?.id], queryFn: ({ signal }) => api.result("verification", verificationJob!.id, signal), enabled: verificationJob?.status === "SUCCEEDED" });
  const predictionResult = useQuery({ queryKey: ["result", "prediction", predictionJob?.id], queryFn: ({ signal }) => api.result("prediction", predictionJob!.id, signal), enabled: predictionJob?.status === "SUCCEEDED" });
  if (projectQuery.isPending) return <Loading label="Loading project workspace…" />;
  if (projectQuery.error) return <ErrorNotice message={projectQuery.error.message} onRetry={() => void projectQuery.refetch()} />;
  if (!project) return <EmptyState title="Project unavailable" description="This project no longer exists or is not accessible." action={<Link className="text-link" to="/projects">Back to projects →</Link>} />;
  if (datasetQuery.error || jobsQuery.error || experimentsQuery.error) return <ErrorNotice message={(datasetQuery.error ?? jobsQuery.error ?? experimentsQuery.error)?.message ?? "Project records could not be loaded."} onRetry={() => { void datasetQuery.refetch(); void jobsQuery.refetch(); void experimentsQuery.refetch(); }} />;
  if (datasetQuery.isPending || jobsQuery.isPending || experimentsQuery.isPending) return <Loading label="Loading dataset and project records…" />;

  const datasetUrl = `/datasets/${project.dataset_hash}?project=${encodeURIComponent(project.id)}&target=${encodeURIComponent(project.target ?? "")}${latestEda ? `&eda=${encodeURIComponent(latestEda.id)}` : ""}`;
  const edaArtifact = objectValue(edaResult.data?.artifact);
  const targetName = project.target ?? (typeof edaArtifact?.target === "string" ? edaArtifact.target : null);
  const projectConfiguration = objectValue(configurationQuery.data);
  const problem = objectValue(projectConfiguration?.problem);
  const primaryMetric = typeof problem?.primary_metric === "string" ? problem.primary_metric : null;
  const selectedModel = objectValue(projectConfiguration?.model)?.name;
  const runRows = runsQuery.data ?? [];
  const successfulRuns = runRows.filter((run) => run.status.toLowerCase() === "succeeded");
  const metricsLedger = Array.isArray(edaArtifact?.ledger) ? edaArtifact.ledger : ledgerQuery.data;
  const dataStats = summarizeEda(edaArtifact);
  const pipeline = makePipeline(Boolean(dataset), latestEda, currentTraining, verificationJob, artifactsQuery.data?.artifacts.some((item) => item.id === "model-package" && item.available !== false) ?? false);
  const modelJob = successfulTraining ?? trainingJob;

  return <div className="project-workspace" data-testid="project-workspace">
    <div className="project-workspace-heading">
      <div className="project-title-row">
        <span className="project-cube" aria-hidden="true"><FolderKanban size={20} /></span>
        <div><span className="project-eyebrow">PROJECT WORKSPACE</span><h1>{project.name}</h1><p>{project.dataset_name} · {humanize(String(problem?.task ?? relatedExperiments[0]?.task ?? "task not configured"))}</p></div>
      </div>
      <div className="project-heading-actions">
        <Link className="button button-primary" to={latestPlan?.status === "SUCCEEDED" ? `/plans/${latestPlan.id}` : datasetUrl}>
          {latestPlan?.status === "SUCCEEDED" ? <FileCode2 size={15} /> : <Play size={15} fill="currentColor" />}
          {latestPlan?.status === "SUCCEEDED" ? "Review latest plan" : "Continue pipeline"}
        </Link>
      </div>
    </div>
    <div className="project-identity-strip" aria-label="Project dataset identity">
      <span><Database size={14} />{project.dataset_name}</span><span>{project.rows.toLocaleString()} rows</span><span>{project.columns.toLocaleString()} columns</span><span>{formatBytes(project.size_bytes)}</span><code title={project.dataset_hash}>{project.dataset_hash.slice(0, 16)}…</code>
    </div>
    <div className="pipeline-track" aria-label="Pipeline stage status">
      {pipeline.map((stage, index) => <Link key={stage.name} to={stage.to ?? datasetUrl} className={`pipeline-stage pipeline-${stage.status}`} title={`${stage.name}: ${stage.detail}`}>
        <span className="pipeline-marker">{stage.status === "completed" ? "✓" : stage.status === "failed" ? "!" : String(index + 1)}</span><span><strong>{stage.name}</strong><small>{stage.detail}</small></span>{index < pipeline.length - 1 && <i aria-hidden="true" />}
      </Link>)}
    </div>

    <div className="project-dashboard-grid">
      <WorkspaceCard title="Dataset overview" eyebrow="REGISTERED INPUT" className="project-overview-card">
        <div className="workspace-metric-strip">
          <Metric label="Rows" value={project.rows.toLocaleString()} /><Metric label="Columns" value={String(project.columns)} /><Metric label="Numeric" value={String(dataStats.numeric ?? "Not analyzed")} /><Metric label="Categorical" value={String(dataStats.categorical ?? "Not analyzed")} /><Metric label="Missing cells" value={dataStats.missing === null ? "Not analyzed" : dataStats.missing.toLocaleString()} />
        </div>
        <div className="dataset-summary-foot"><span>Target</span><strong>{targetName ?? "Not selected"}</strong><span>Task</span><strong>{humanize(String(problem?.task ?? relatedExperiments[0]?.task ?? "Not configured"))}</strong></div>
        {!edaArtifact && <p className="workspace-note">Column roles and missing-value totals appear after an EDA report is persisted.</p>}
      </WorkspaceCard>

      <WorkspaceCard title="Decision Ledger" eyebrow="RECORDED EVIDENCE" className="project-ledger-card" action={<Link className="project-card-link" to={successfulTraining && relatedExperiments[0] ? `/experiments/${relatedExperiments[0].id}#decisions` : datasetUrl}>Full record <ArrowUpRight size={13} /></Link>}>
        {Array.isArray(metricsLedger) && metricsLedger.length > 0 ? <LedgerRecords value={metricsLedger} /> : <EmptyState title="No ledger entries linked yet" description="Run target-aware EDA or generate a plan to record dataset and feature decisions." action={<Link className="text-link" to={datasetUrl}>Open data review →</Link>} />}
      </WorkspaceCard>

      <WorkspaceCard title="Data insights" eyebrow="PERSISTED EDA" className="project-eda-card" action={latestEda && <Link className="project-card-link" to={`/jobs/${latestEda.id}`}>EDA job <ArrowUpRight size={13} /></Link>}>
        {latestEda && <div className="workspace-job-state"><StatusBadge status={latestEda.status} /><span>{latestEda.progress?.stage ? humanize(latestEda.progress.stage) : "Durable job snapshot"}</span>{latestEda.status !== "SUCCEEDED" && <Link className="text-link" to={`/jobs/${latestEda.id}`}>View execution</Link>}</div>}
        {edaResult.isPending && latestSuccessfulEda && <Loading label="Loading persisted EDA report…" />}
        {edaResult.error && <ErrorNotice message={edaResult.error.message} onRetry={() => void edaResult.refetch()} />}
        {edaArtifact ? <EdaReport value={edaArtifact} showLedger={false} /> : !latestEda ? <EmptyState title="EDA has not run" description="Run an analysis from the dataset view. Target-aware EDA records target, correlation, and leakage evidence." action={<Link className="button button-secondary" to={datasetUrl}>Review dataset</Link>} /> : latestEda.status === "FAILED" ? <p className="workspace-note">The latest EDA job failed. Open its job record to inspect the stable error category.</p> : latestEda.status !== "SUCCEEDED" ? <p className="workspace-note">EDA is {latestEda.status.toLowerCase()}. This panel will load its persisted report after the worker completes.</p> : <EmptyState title="EDA completed without a structured report" description="The job is successful, but no EDA report is available from its result endpoint." />}
      </WorkspaceCard>

      <WorkspaceCard title="Model comparison" eyebrow="RECORDED EXPERIMENT RUNS" className="project-model-card" action={relatedExperiments[0] && <Link className="project-card-link" to={`/experiments/${relatedExperiments[0].id}?tab=diagnostics`}>Diagnostics <ArrowUpRight size={13} /></Link>}>
        {runsQuery.isPending && relatedExperiments.length > 0 ? <Loading label="Loading recorded experiment runs…" /> : runsQuery.error ? <ErrorNotice message={runsQuery.error.message} onRetry={() => void runsQuery.refetch()} /> : successfulRuns.length && primaryMetric ? <RunComparison runs={successfulRuns} metric={primaryMetric} /> : relatedExperiments.length ? <div className="workspace-note">No comparable successful run scores are recorded for this dataset yet. {runsQuery.data?.length ? "The run records do not expose the selected primary metric." : "Complete an approved training job to add run results."}</div> : <EmptyState title="No experiments yet" description="Experiments appear after a validated and approved plan has been executed by a worker." action={<Link className="text-link" to={datasetUrl}>Review data and create a plan →</Link>} />}
        {typeof selectedModel === "string" && <div className="selected-model-line"><span>Configured model</span><strong>{humanize(selectedModel)}</strong><span className="workspace-evidence-tag">approved configuration</span></div>}
        {relatedExperiments.length > 0 && <div className="experiment-links">{relatedExperiments.slice(0, 4).map((experiment) => <Link key={experiment.id} to={`/experiments/${experiment.id}`}><span className="mono">{experiment.id}</span><StatusBadge status={experiment.status} /></Link>)}</div>}
      </WorkspaceCard>

      <WorkspaceCard title="Execution console" eyebrow="DURABLE WORKER SNAPSHOT" className="project-console-card" action={currentTraining && <Link className="project-card-link" to={`/jobs/${currentTraining.id}`}>Job details <ArrowUpRight size={13} /></Link>}>
        {currentTraining ? <JobProgress job={currentTraining} live={activeJobState.streamConnected} /> : latestPlan ? <div className="workspace-job-state"><StatusBadge status={latestPlan.status} /><span>Plan generation {latestPlan.status.toLowerCase()}</span><Link className="text-link" to={`/plans/${latestPlan.id}`}>Review plan →</Link></div> : <EmptyState title="No execution recorded" description="Glassbox stores the latest worker progress snapshot; it does not reconstruct historical console output." />}
        {trainingResult.isPending && successfulTraining && <Loading label="Loading persisted training result…" />}
        {trainingResult.error && <ErrorNotice message={trainingResult.error.message} onRetry={() => void trainingResult.refetch()} />}
        {trainingResult.data && <details className="project-result-details"><summary>Recorded training result</summary><JsonTreeSafe value={trainingResult.data.artifact} /></details>}
        {latestPlan?.status === "SUCCEEDED" && <div className="project-plan-state"><div><span>Generated plan</span><strong>{planQuery.data?.approval_status ?? "Loading approval state"}</strong></div>{planQuery.data && <code title={planQuery.data.plan_identity}>{planQuery.data.plan_identity}</code>}<Link className="project-inline-action" to={`/plans/${latestPlan.id}`}>Inspect frozen plan and approval state <ArrowUpRight size={14} /></Link></div>}
        {preprocessingQuery.data !== undefined && <details className="project-result-details"><summary>Executed preprocessing record</summary><JsonTreeSafe value={preprocessingQuery.data} /></details>}
      </WorkspaceCard>

      <WorkspaceCard title="Generated training.py" eyebrow="EXACT EXECUTED ARTIFACT" className="project-script-card" action={modelJob && artifactIds.has("training-script") && <a className="project-card-link" href={api.artifactUrl(modelJob.id, "training-script")} download="training.py">Download <ArrowUpRight size={13} /></a>}>
        {successfulTraining && artifactIds.has("training-script") ? <>
          <div className="script-toolbar"><span><FileCode2 size={14} /> training.py</span>{scriptQuery.data?.identitySha256 && <code title={scriptQuery.data.identitySha256}>{scriptQuery.data.identitySha256.slice(0, 12)}…</code>}<Button variant="quiet" className="script-toggle" onClick={() => setScriptOpen((open) => !open)}>{scriptOpen ? "Hide source" : "View source"}</Button></div>
          {scriptOpen && (scriptQuery.isPending ? <Loading label="Loading manifest-verified script…" /> : scriptQuery.error ? <ErrorNotice message={scriptQuery.error.message} onRetry={() => void scriptQuery.refetch()} /> : <pre className="training-source"><code>{scriptQuery.data?.text ?? "The generated script is unavailable."}</code></pre>)}
          <p className="workspace-note">Source is returned from the completed package after manifest verification; this is the stored script artifact.</p>
        </> : <EmptyState title="Training script not available" description="A completed, verified training package is required. Ingestion and EDA jobs do not produce training.py." />}
      </WorkspaceCard>

      <WorkspaceCard title="Model package" eyebrow="PORTABLE ARTIFACT" className="project-package-card" action={successfulTraining && artifactIds.has("model-package") && <a className="project-card-link" href={api.artifactUrl(successfulTraining.id, "model-package")} download="glassbox-model-package.zip">Download package <ArrowUpRight size={13} /></a>}>
        {successfulTraining ? artifactsQuery.isPending ? <Loading label="Checking package manifest…" /> : artifactsQuery.error ? <ErrorNotice message={artifactsQuery.error.message} onRetry={() => void artifactsQuery.refetch()} /> : <>
          <div className="package-result"><Package size={18} /><div><strong>{artifactsQuery.data?.artifacts.find((item) => item.id === "model-package")?.filename ?? "Portable package"}</strong><small>Manifest-backed package · {artifactsQuery.data?.artifacts.find((item) => item.id === "model-package")?.size_bytes.toLocaleString() ?? "—"} bytes</small></div></div>
          <ArtifactLinks jobId={successfulTraining.id} artifacts={artifactsQuery.data?.artifacts ?? []} />
          {verificationJob && <div className="verification-result"><span>Latest verification</span><StatusBadge status={verificationJob.status} />{verificationResult.data && <div><strong>{String(verificationResult.data.achieved_tier ?? "Integrity check")}</strong><JsonTreeSafe value={verificationResult.data.artifact} /></div>}</div>}
          {!verificationJob && <p className="workspace-note">No verification job is linked yet. Use the training job page to select an explicit verification tier.</p>}
          {predictionJob && <div className="verification-result"><span>Latest prediction</span><StatusBadge status={predictionJob.status} />{predictionResult.data && <JsonTreeSafe value={predictionResult.data.artifact} />}</div>}
          {artifactsQuery.data?.pickle_export && <p className="workspace-note">{artifactsQuery.data.pickle_export.message}</p>}
        </> : <EmptyState title="No model package published" description="An approved training job must complete before a portable model package is available." />}
      </WorkspaceCard>

      <WorkspaceCard title="Project settings" eyebrow="PERSISTED WORKSPACE" className="project-settings-card">
        <form className="project-settings-form" onSubmit={(event) => { event.preventDefault(); update.mutate(); }}>
          <label htmlFor="edit-project-name">Project name</label><Input id="edit-project-name" value={name} onChange={(event) => setName(event.target.value)} maxLength={200} required />
          <label htmlFor="edit-project-target">Target column</label><Input id="edit-project-target" value={target} onChange={(event) => setTarget(event.target.value)} placeholder="Not selected" maxLength={256} />
          <Button variant="secondary" disabled={update.isPending}><Save size={14} />{update.isPending ? "Saving…" : "Save project"}</Button>
          {update.error && <span role="alert" className="form-error">{update.error.message}</span>}
        </form>
        <div className="project-provenance"><span>Created {formatDate(project.created_at)}</span><code title={project.id}>Project {project.id.slice(0, 12)}…</code></div>
      </WorkspaceCard>

      <WorkspaceCard title="Execution history" eyebrow="RELATED DURABLE JOBS" className="project-history-card">
        {jobsQuery.isPending ? <Loading label="Loading linked jobs…" /> : <DataTable headers={["Operation", "Job", "State", "Updated", ""]} rows={relatedJobs.slice(0, 8)} renderRow={(job) => <tr key={job.id}><td>{humanize(job.kind)}</td><td><Link className="mono" to={`/jobs/${job.id}`} title={job.id}>{job.id.slice(0, 12)}…</Link></td><td><StatusBadge status={job.status} /></td><td>{formatDate(job.updated_at)}</td><td><Link className="project-card-link" to={job.kind === "plan" ? `/plans/${job.id}` : `/jobs/${job.id}`}>Open</Link></td></tr>} empty={<EmptyState title="No linked jobs yet" description="EDA, plans, and approved training jobs for this dataset will appear here." />} />}
      </WorkspaceCard>
    </div>
  </div>;
}

export function ModelRegistryPage() {
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal) });
  const candidates = (jobs.data ?? []).filter((job) => job.kind === "training" && job.status === "SUCCEEDED").slice(0, 20);
  const ids = candidates.map((job) => job.id).join(",");
  const packages = useQuery({
    queryKey: ["model-registry-packages", ids],
    queryFn: async ({ signal }) => Promise.all(candidates.map(async (job) => {
      try {
        const listing = await api.artifacts(job.id, signal);
        return { job, package: listing.artifacts.find((item) => item.id === "model-package" && item.available !== false) ?? null };
      } catch {
        return { job, package: null };
      }
    })),
    enabled: jobs.isSuccess && candidates.length > 0,
  });
  return <div className="projects-index">
    <div className="project-page-heading"><div><span className="project-eyebrow">ARTIFACTS / VERIFIED PACKAGES</span><h1>Model Registry</h1><p>Completed training packages discoverable through the existing manifest-checked artifact API.</p></div></div>
    {jobs.isPending ? <Loading label="Loading completed training jobs…" /> : jobs.error ? <ErrorNotice message={jobs.error.message} onRetry={() => void jobs.refetch()} /> : packages.isPending && candidates.length > 0 ? <Loading label="Checking package manifests…" /> : packages.error ? <ErrorNotice message={packages.error.message} onRetry={() => void packages.refetch()} /> : <section className="registry-table-wrap">
      <DataTable headers={["Training job", "Package", "Manifest SHA-256", "Updated", ""]} rows={packages.data ?? []} renderRow={(entry) => <tr key={entry.job.id}>
        <td><Link className="mono" title={entry.job.id} to={`/jobs/${entry.job.id}`}>{entry.job.id.slice(0, 16)}…</Link></td>
        <td>{entry.package?.filename ?? "Unavailable"}</td>
        <td><code title={entry.package?.identity_sha256 ?? "No manifest identity returned"}>{entry.package?.identity_sha256?.slice(0, 16) ?? "—"}</code></td>
        <td>{formatDate(entry.job.updated_at)}</td>
        <td>{entry.package ? <a className="button button-secondary" href={api.artifactUrl(entry.job.id, entry.package.id)} download={entry.package.filename}>Download</a> : <Link className="table-link" to={`/jobs/${entry.job.id}`}>Inspect job →</Link>}</td>
      </tr>} empty={<EmptyState title="No completed model packages" description="A package appears here after a successful approved training job with an intact manifest." />} />
      {candidates.length === 20 && <p className="workspace-note">Showing the 20 most recent completed training jobs returned by the service.</p>}
    </section>}
  </div>;
}

export function ReportsPage() {
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal) });
  const reportJobs = (jobs.data ?? []).filter((job) => ["eda", "training", "verification", "prediction"].includes(job.kind)).slice(0, 100);
  return <div className="projects-index">
    <div className="project-page-heading"><div><span className="project-eyebrow">RECORDED OUTPUTS</span><h1>Reports</h1><p>EDA, training, verification, and prediction outputs linked to durable job results.</p></div></div>
    {jobs.isPending ? <Loading label="Loading report-producing jobs…" /> : jobs.error ? <ErrorNotice message={jobs.error.message} onRetry={() => void jobs.refetch()} /> : <section className="registry-table-wrap">
      <DataTable headers={["Report type", "Job ID", "State", "Progress stage", "Updated", ""]} rows={reportJobs} renderRow={(job) => <tr key={job.id}><td>{humanize(job.kind)}</td><td><Link className="mono" title={job.id} to={`/jobs/${job.id}`}>{job.id.slice(0, 16)}…</Link></td><td><StatusBadge status={job.status} /></td><td>{job.progress?.stage ? humanize(job.progress.stage) : "No stage snapshot"}</td><td>{formatDate(job.updated_at)}</td><td><Link className="table-link" to={`/jobs/${job.id}#result`}>Open result →</Link></td></tr>} empty={<EmptyState title="No report-producing jobs" description="EDA and model workflow results will appear after their worker jobs complete." />} />
    </section>}
  </div>;
}

export function SettingsPage({ dark, onToggleTheme }: { dark: boolean; onToggleTheme: () => void }) {
  const ready = useQuery({ queryKey: ["ready"], queryFn: ({ signal }) => api.ready(signal), retry: false });
  return <div className="projects-index">
    <div className="project-page-heading"><div><span className="project-eyebrow">WORKSPACE CONFIGURATION</span><h1>Settings</h1><p>Local interface preference and service readiness.</p></div></div>
    <div className="settings-grid">
      <section className="settings-row"><div><strong>Appearance</strong><p>Choose the workspace color theme. Preference is saved in this browser.</p></div><Button variant="secondary" aria-pressed={dark} onClick={onToggleTheme}>{dark ? "Dark theme" : "Light theme"} · Switch</Button></section>
      <section className="settings-row"><div><strong>Job backend</strong><p>Readiness is reported by the configured Glassbox API. Database credentials are not exposed here.</p></div>{ready.isPending ? <span>Checking…</span> : ready.isSuccess ? <span className="workspace-ready">{ready.data.queue} · ready</span> : <span className="workspace-error">Unavailable</span>}</section>
    </div>
  </div>;
}

export function DocumentationPage() {
  const links = [
    ["Architecture", "/docs/architecture.md", "Core layers, storage boundaries, and worker execution."],
    ["HTTP API", "/docs/api.md", "Versioned request and result contracts."],
    ["Durable jobs", "/docs/jobs.md", "Job types, progress snapshots, leases, and recovery."],
    ["Frontend and Compose", "/docs/frontend-and-compose.md", "Local UI, API, worker, and shared artifact storage."],
  ];
  return <div className="projects-index"><div className="project-page-heading"><div><span className="project-eyebrow">GLASSBOX / REFERENCE</span><h1>Documentation</h1><p>Project documentation is maintained in the repository.</p></div></div><div className="documentation-list">{links.map(([title, path, description]) => <div key={path}><strong>{title}</strong><code>{path}</code><p>{description}</p></div>)}</div><p className="workspace-note">These paths are repository references and are not served by the local browser application.</p></div>;
}

function summarizeEda(artifact: Record<string, unknown> | null): { numeric: number | null; categorical: number | null; missing: number | null } {
  if (!artifact) return { numeric: null, categorical: null, missing: null };
  const classifications = objectValue(artifact.classifications);
  const results = Array.isArray(artifact.results) ? artifact.results.map(objectValue).filter((item): item is Record<string, unknown> => item !== null) : [];
  let numeric: number | null = null;
  let categorical: number | null = null;
  if (classifications) {
    numeric = Object.values(classifications).filter((value) => objectValue(value)?.role === "NUMERICAL").length;
    categorical = Object.values(classifications).filter((value) => objectValue(value)?.role === "CATEGORICAL").length;
  }
  const quality = results.find((item) => item.analyzer === "quality");
  const qualityColumns = objectValue(quality?.columns);
  const missing = qualityColumns ? Object.entries(qualityColumns).filter(([key]) => key !== "__dataset__").reduce((total, [, value]) => total + (typeof objectValue(value)?.null_count === "number" ? Number(objectValue(value)?.null_count) : 0), 0) : null;
  return { numeric, categorical, missing };
}

type PipelineItem = { name: string; detail: string; status: "completed" | "running" | "waiting" | "failed" | "pending"; to?: string };
function makePipeline(
  hasDataset: boolean,
  eda: JobRecord | undefined,
  training: JobRecord | undefined,
  verification: JobRecord | undefined,
  packageAvailable: boolean,
): PipelineItem[] {
  return [
    { name: "Data profile", detail: hasDataset ? "Ingestion schema registered" : "Not available", status: hasDataset ? "completed" : "pending" },
    jobStage("EDA", eda),
    { name: "Cleaning & features", detail: packageAvailable ? "Recorded in executed package" : "Not separately recorded", status: packageAvailable ? "completed" : "pending" },
    jobStage("Model training", training),
    jobStage("Evaluation", training?.status === "SUCCEEDED" ? training : verification),
    { name: "Export", detail: packageAvailable ? "Portable package available" : "No package", status: packageAvailable ? "completed" : "pending" },
  ];
}

function jobStage(name: string, job: JobRecord | undefined): PipelineItem {
  if (!job) return { name, detail: "Not started", status: "pending" };
  const stage = job.progress?.stage ? ` · ${humanize(job.progress.stage)}` : "";
  const status = job.status === "SUCCEEDED" ? "completed" : job.status === "FAILED" || job.status === "TIMED_OUT" ? "failed" : ACTIVE.has(job.status) ? job.status === "RUNNING" ? "running" : "waiting" : "pending";
  return { name, detail: `${humanize(job.status)}${stage}`, status, to: job.kind === "plan" ? `/plans/${job.id}` : `/jobs/${job.id}` };
}

function RunComparison({ runs, metric }: { runs: ExperimentRun[]; metric: string }) {
  const scores = runs.map((run) => {
    const record = objectValue(parseJson(run.metrics_json));
    const validation = objectValue(record?.validation_metrics);
    const score = validation?.[metric];
    return { run, score: typeof score === "number" && Number.isFinite(score) ? score : null };
  }).filter((item): item is { run: ExperimentRun; score: number } => item.score !== null);
  if (!scores.length) return <div className="workspace-note">The recorded runs do not contain a finite validation value for <code>{metric}</code>.</div>;
  const minimum = Math.min(...scores.map((item) => item.score));
  const maximum = Math.max(...scores.map((item) => item.score));
  return <>
    <div className="run-comparison-heading"><span>Validation {humanize(metric)}</span><small>Relative range · recorded values only</small></div>
    <div className="run-comparison-list">{scores.slice(0, 8).map(({ run, score }) => {
      const range = maximum === minimum ? 58 : 24 + ((score - minimum) / (maximum - minimum)) * 68;
      return <div className="run-comparison-row" key={run.id} title={`${run.model}: ${score}`}><span>{humanize(run.model)}</span><span className="run-comparison-track"><i style={{ width: `${range}%` }} /></span><strong>{score.toPrecision(4)}</strong></div>;
    })}</div>
  </>;
}

function ArtifactLinks({ jobId, artifacts }: { jobId: string; artifacts: { id: string; filename: string; size_bytes: number; identity_sha256: string | null; available?: boolean }[] }) {
  const visible = artifacts.filter((artifact) => artifact.available !== false);
  return <div className="artifact-link-list">{visible.slice(0, 8).map((artifact) => <a key={artifact.id} href={api.artifactUrl(jobId, artifact.id)} download={artifact.filename} title={`${artifact.filename} · ${artifact.identity_sha256 ?? "identity unavailable"}`}>
    <span>{artifact.filename}</span><small>{artifact.size_bytes.toLocaleString()} bytes</small>
  </a>)}{visible.length === 0 && <span className="workspace-note">No manifest-verified package files are available.</span>}</div>;
}

function JsonTreeSafe({ value }: { value: unknown }) {
  if (value === undefined || value === null) return <span className="workspace-note">No structured result details are recorded.</span>;
  const content = JSON.stringify(value, null, 2) ?? String(value);
  return <pre className="result-json">{content.slice(0, 16_000)}{content.length > 16_000 ? "\n… result display bounded to 16 KiB" : ""}</pre>;
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let size = value / 1024;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${units[index]}`;
}
