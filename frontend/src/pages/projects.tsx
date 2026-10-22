import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight, Award, Box, Boxes, Check, CircleAlert, Database, FileCode2, FolderKanban, ListTodo, Package, Play, Save, ShieldAlert } from "../components/icons";
import { toast } from "sonner";
import { EdaReport, LedgerRecords } from "../components/EdaReport";
import { JobProgress } from "../components/JobProgress";
import { MagicBentoCard } from "../components/effects/MagicBentoCard";
import { useJob } from "../hooks/useJob";
import { ApiError, api, type ExperimentRun, type JobRecord, type ProjectRecord } from "../lib/api";
import { formatDate, formatProjectDatasetName, formatProjectName, formatProjectRowDate, humanize } from "../lib/format";
import { projectWorkflowSummary, type ProjectWorkflowJobStatus, type ProjectWorkflowSummary } from "../lib/project-workflow";
import { Button, DataTable, EmptyState, ErrorNotice, Input, Loading, StatusBadge, Tabs, TabsContent, TabsList, TabsTrigger } from "../components/ui";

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

function workspaceTitle(value: string): string {
  return value.replace(/\s+20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?$/, "").trim();
}

function createdLabel(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "UTC",
  }).format(date);
}

function relativeDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return value;
  const seconds = Math.round((date.valueOf() - Date.now()) / 1000);
  const intervals: [Intl.RelativeTimeFormatUnit, number][] = [["year", 31_536_000], ["month", 2_592_000], ["week", 604_800], ["day", 86_400], ["hour", 3_600], ["minute", 60]];
  const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  for (const [unit, length] of intervals) if (Math.abs(seconds) >= length) return formatter.format(Math.round(seconds / length), unit);
  return formatter.format(seconds, "second");
}

async function copyValue(value: string, label: string) {
  try {
    await navigator.clipboard.writeText(value);
    toast.success(`${label} copied`);
  } catch {
    toast.error(`Could not copy ${label.toLowerCase()}`);
  }
}

function Metric({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  const isZero = value === "0";
  return <div className="workspace-metric"><span>{label}</span><strong className={`${mono ? "mono" : ""}${isZero ? " is-zero" : ""}`}>{value}</strong></div>;
}

function WorkspaceCard(props: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const { title, action, children, className = "" } = props;
  return <MagicBentoCard className={`project-card ${className}`}>
    <section aria-label={title}>
      <header className="project-card-header">
        <div><h2>{title}</h2></div>
        {action}
      </header>
      <div className="project-card-body">{children}</div>
    </section>
  </MagicBentoCard>;
}

type ProjectFilter = "All" | "Draft" | "In review" | "Approved";
type ProjectSort = "recent" | "name" | "rows";
type ProjectRowRecord = ProjectRecord;

function ProjectListSkeleton() {
  return <div className="projects-index">
    <div className="project-page-heading"><div><h1>Projects</h1><p>Dataset-anchored workspaces for reviewable ML experiments.</p></div></div>
    <section className="project-card projects-list-card" aria-label="Loading projects" aria-busy="true">
      <header className="project-card-header"><h2>Recent projects</h2></header>
      <div className="project-card-body project-list-skeleton">{Array.from({ length: 5 }, (_, index) => <div className="project-skeleton-row" key={index}><i /><span><i /><i /></span><i /></div>)}</div>
    </section>
  </div>;
}

function ProjectProgress({ steps }: { steps: ProjectWorkflowSummary["steps"] }) {
  const labels = ["EDA", "Plan", "Train"] as const;
  return <span className="project-progress" role="img" aria-label={`Workflow: ${labels.map((label) => `${label} ${steps[label.toLowerCase() as keyof typeof steps]}`).join(", ")}`}>
    {labels.map((label) => {
      const state = steps[label.toLowerCase() as keyof typeof steps];
      return <i key={label} className={`project-progress-step is-${state}`} title={`${label}: ${state}`} />;
    })}
  </span>;
}

function ProjectRow({ project, workflow }: { project: ProjectRowRecord; workflow: ProjectWorkflowSummary | "checking" | "unavailable" }) {
  const status = workflow === "checking" ? "Checking workflow" : workflow === "unavailable" ? "Status unavailable" : workflow.status;
  const steps = workflow === "checking" || workflow === "unavailable"
    ? { eda: "pending", plan: "pending", training: "pending" } as const
    : workflow.steps;
  const initial = formatProjectName(project.name).trim().charAt(0).toUpperCase() || "P";
  const statusClass = status.toLowerCase().replaceAll(" ", "-");
  return <Link className="project-list-row" to={`/projects/${project.id}`}>
    <span className={`project-list-icon project-list-icon-${statusClass}`} aria-hidden="true">{initial}</span>
    <span className="project-list-main">
      <span className="project-list-title">{formatProjectName(project.name)}</span>
      <span className="project-list-meta" title={project.dataset_name}>{formatProjectDatasetName(project.dataset_name)} · {project.rows.toLocaleString()} rows · {project.columns} cols</span>
    </span>
    <span className="project-list-status"><span className={`project-workflow-badge project-workflow-${statusClass}`}>{status}</span><ProjectProgress steps={steps} /></span>
    <span className="project-list-target"><span>Target</span><code className="project-target-value">{project.target ?? "Not set"}</code></span>
    <time className="project-list-date" dateTime={project.updated_at}>{formatProjectRowDate(project.updated_at)}</time>
    <ArrowRight className="project-list-arrow" size={16} aria-hidden="true" />
  </Link>;
}

export function ProjectsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: ["projects"], queryFn: ({ signal }) => api.projects(signal) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const workflowStatuses = useQueries({
    queries: (projects.data ?? []).map((project) => ({
      queryKey: ["project-workflow-status", project.id, project.updated_at, project.target, project.current_plan_identity],
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const [jobs, currentPlan] = await Promise.all([
          api.projectJobs(project.id, signal),
          project.current_plan_id
            ? api.currentProjectPlan(project.id, signal).catch((error: unknown) => {
              if (error instanceof ApiError && error.code === "stale_project_plan") return null;
              throw error;
            })
            : Promise.resolve(null),
        ]);
        const newestFirst = [...jobs].sort((first, second) => second.updated_at.localeCompare(first.updated_at));
        const newestOfKind = (kind: string) => newestFirst.find((job) => job.kind === kind);
        const successfulEda = newestFirst.find((job) => job.kind === "eda" && job.status === "SUCCEEDED");
        const edaResult = successfulEda
          ? await api.result("eda", successfulEda.id, signal)
          : null;
        const edaArtifact = objectValue(edaResult?.artifact);
        const edaTarget = edaArtifact && Object.hasOwn(edaArtifact, "target")
          ? typeof edaArtifact.target === "string" ? edaArtifact.target : null
          : undefined;
        const selectedPlan = currentPlan?.selected ? currentPlan : null;
        const latestWorkflowJob = newestFirst.find((job) => ["eda", "plan", "training"].includes(job.kind));
        const trainingJob = newestFirst.find((job) => job.kind === "training" && job.status === "SUCCEEDED");
        const trainingIsVerifiedForCurrentPlan = Boolean(trainingJob?.artifact_trust?.status === "Verified"
          && trainingJob.artifact_trust.eligible_for_analysis
          && trainingJob.artifact_trust.events.some((event) => event.training_job_id === trainingJob.id
            && event.status === "Verified"
            && event.project_id === project.id
            && event.dataset_fingerprint === project.dataset_hash
            && event.plan_identity === project.current_plan_identity));
        return projectWorkflowSummary({
          currentTarget: project.target,
          successfulEdaTarget: successfulEda ? edaTarget : undefined,
          currentPlanApproval: selectedPlan?.approval_status ?? null,
          currentPlanTarget: selectedPlan?.target ?? null,
          planIsCurrent: Boolean(selectedPlan && selectedPlan.plan_identity === project.current_plan_identity),
          hasActiveWorkflowJob: jobs.some((job) => ["eda", "plan", "training"].includes(job.kind) && ACTIVE.has(job.status)),
          latestWorkflowJobStatus: latestWorkflowJob?.status as ProjectWorkflowJobStatus | undefined,
          edaJobStatus: newestOfKind("eda")?.status as ProjectWorkflowJobStatus | undefined,
          planJobStatus: newestOfKind("plan")?.status as ProjectWorkflowJobStatus | undefined,
          trainingJobStatus: newestOfKind("training")?.status as ProjectWorkflowJobStatus | undefined,
          trainingIsVerifiedForCurrentPlan,
        });
      },
      enabled: projects.isSuccess,
    })),
  });
  const [name, setName] = useState("");
  const [datasetHash, setDatasetHash] = useState("");
  const [target, setTarget] = useState("");
  const [validationMessage, setValidationMessage] = useState("");
  const [filter, setFilter] = useState<ProjectFilter>("All");
  const [sort, setSort] = useState<ProjectSort>("recent");
  const [view, setView] = useState<"list" | "grid">("list");
  const create = useMutation({
    mutationFn: () => api.createProject({ name: name.trim(), dataset_hash: datasetHash, ...(target.trim() ? { target: target.trim() } : {}) }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      toast.success("Project created", { description: `${project.name} is linked to ${project.dataset_name}.` });
      void navigate(`/projects/${project.id}`);
    },
  });

  if (projects.isPending || datasets.isPending) return <ProjectListSkeleton />;
  if (projects.error || datasets.error) return <ErrorNotice message={(projects.error ?? datasets.error)?.message ?? "The workspace could not be loaded."} onRetry={() => { void projects.refetch(); void datasets.refetch(); }} />;
  const records = projects.data ?? [];
  const registeredDatasets = datasets.data ?? [];
  const workflows = new Map(records.map((project, index) => [project.id, workflowStatuses[index]]));
  const visibleProjects = records.filter((project) => {
    const workflow = workflows.get(project.id);
    const status = workflow?.data?.status ?? (workflow?.error ? "Status unavailable" : "Checking workflow");
    if (filter === "Draft") return status === "Draft";
    if (filter === "Approved") return status === "Plan approved";
    if (filter === "In review") return status === "EDA reviewed" || status === "Running" || status === "Failed" || status === "Status unavailable";
    return true;
  }).sort((first, second) => sort === "name"
    ? formatProjectName(first.name).localeCompare(formatProjectName(second.name))
    : sort === "rows" ? second.rows - first.rows : second.updated_at.localeCompare(first.updated_at));
  return <div className="projects-index">
    <div className="project-page-heading">
      <div><h1>Projects</h1><p>Dataset-anchored workspaces for reviewable ML experiments.</p></div>
    </div>
    <div className="projects-index-grid">
      <WorkspaceCard title="Recent projects" action={<div className="project-list-toolbar">
        <div className="project-filter-tabs" role="group" aria-label="Filter projects">{(["All", "Draft", "In review", "Approved"] as const).map((option) => <button key={option} type="button" className={filter === option ? "active" : ""} aria-pressed={filter === option} onClick={() => setFilter(option)}>{option}</button>)}</div>
        <label className="project-sort-label"><span className="sr-only">Sort projects</span><select className="field-control project-sort" value={sort} onChange={(event) => setSort(event.target.value as ProjectSort)}><option value="recent">Recently updated</option><option value="name">Name A–Z</option><option value="rows">Most rows</option></select></label>
        <div className="project-view-toggle" role="group" aria-label="Project layout"><button type="button" aria-label="List view" aria-pressed={view === "list"} className={view === "list" ? "active" : ""} onClick={() => setView("list")}><ListTodo size={15} /></button><button type="button" aria-label="Grid view" aria-pressed={view === "grid"} className={view === "grid" ? "active" : ""} onClick={() => setView("grid")}><Boxes size={15} /></button></div>
      </div>} className={`projects-list-card project-view-${view}`}>
        <div className="project-card-list-heading"><span className="project-count"><strong className="mono">{visibleProjects.length.toLocaleString()}</strong> of {records.length.toLocaleString()} projects</span></div>
        {records.length ? visibleProjects.length ? <div className={`project-list project-list-${view}`}>{visibleProjects.map((project) => {
          const workflow = workflows.get(project.id);
          const result = workflow?.isPending ? "checking" as const : workflow?.error ? "unavailable" as const : workflow?.data ?? projectWorkflowSummary({ currentTarget: project.target });
          return <ProjectRow project={project} workflow={result} key={project.id} />;
        })}</div> : <EmptyState title="No projects match this view" description="Choose another status filter or clear the current sort to see your workspaces." action={<Button variant="secondary" onClick={() => setFilter("All")}>Show all projects</Button>} /> : <EmptyState title="Your project list is clear" description="Create a workspace from a registered dataset. The review steps and their evidence will appear here as you work." action={registeredDatasets.length === 0 ? <Link className="button button-primary" to="/datasets/upload">Upload dataset</Link> : undefined} />}
      </WorkspaceCard>
      <WorkspaceCard title="Create a project" className="project-create-card">
        {registeredDatasets.length === 0 ? <div className="project-create-empty"><Database size={19} /><p>Projects start from a dataset that has completed ingestion.</p><Link className="text-link" to="/datasets/upload">Upload a CSV or Parquet file →</Link></div> : <form className="project-create-form" onSubmit={(event) => {
          event.preventDefault();
          if (!name.trim() || !datasetHash) {
            setValidationMessage(!name.trim() ? "Enter a project name to continue." : "Choose a registered dataset to continue.");
            return;
          }
          create.mutate();
        }}>
          <label htmlFor="project-name">Project name</label>
          <Input id="project-name" value={name} onChange={(event) => { setName(event.target.value); setValidationMessage(""); }} placeholder="e.g. Churn analysis" maxLength={200} aria-invalid={Boolean(validationMessage && !name.trim())} />
          <label htmlFor="project-dataset">Registered dataset</label>
          <select id="project-dataset" className="field-control" value={datasetHash} onChange={(event) => { setDatasetHash(event.target.value); setValidationMessage(""); }} aria-invalid={Boolean(validationMessage && !datasetHash)}>
            <option value="">Select a dataset…</option>
            {registeredDatasets.map((dataset) => <option value={dataset.dataset_hash} key={dataset.id}>{dataset.name} · {dataset.rows.toLocaleString()} rows</option>)}
          </select>
          <label htmlFor="project-target">Target column <span>optional</span></label>
          <Input id="project-target" value={target} onChange={(event) => setTarget(event.target.value)} placeholder="Choose after reviewing EDA" maxLength={256} />
          <p className="project-form-note">The dataset identity is immutable. Target-aware EDA and the approved plan remain separate review steps.</p>
          <Button disabled={create.isPending}><FolderKanban size={15} />{create.isPending ? "Creating…" : "Create project"}</Button>
          {validationMessage && <p className="form-error" role="alert">{validationMessage}</p>}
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
  const [runTab, setRunTab] = useState("result");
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
    () => (experimentsQuery.data ?? [])
      .filter((item) => item.dataset_version_id === project?.dataset_version_id)
      .sort((first, second) => second.created_at.localeCompare(first.created_at)),
    [experimentsQuery.data, project?.dataset_version_id],
  );
  const recentExperiments = relatedExperiments.slice(0, 12);
  const experimentKey = recentExperiments.map((item) => item.id).join(",");
  const experimentJobsQuery = useQuery({
    queryKey: ["project-experiment-jobs", projectId, experimentKey],
    queryFn: async ({ signal }) => Promise.all(recentExperiments.map(async (item) => ({
      experimentId: item.id,
      jobs: await api.experimentJobs(item.id, signal),
    }))),
    enabled: experimentsQuery.isSuccess && recentExperiments.length > 0,
  });
  const experimentJobGroups = experimentJobsQuery.data ?? [];
  const relatedJobs = Array.from(new Map([
    ...(jobsQuery.data ?? []),
    ...experimentJobGroups.flatMap((group) => group.jobs),
  ].map((job) => [job.id, job])).values())
    .sort((first, second) => second.created_at.localeCompare(first.created_at) || second.id.localeCompare(first.id));
  const trainingJob = relatedJobs.find((job) => job.kind === "training");
  const successfulTraining = relatedJobs.find((job) => job.kind === "training" && job.status === "SUCCEEDED");
  const trainingExperimentId = experimentJobGroups.find((group) => group.jobs.some((job) => job.id === (successfulTraining?.id ?? trainingJob?.id)))?.experimentId;
  const activeExperiment = relatedExperiments.find((experiment) => experiment.id === trainingExperimentId);
  const runKey = activeExperiment?.id ?? "none";
  const runsQuery = useQuery({
    queryKey: ["project-runs", projectId, runKey],
    queryFn: ({ signal }) => activeExperiment ? api.experimentRuns(activeExperiment.id, signal) : Promise.resolve([]),
    enabled: Boolean(activeExperiment),
  });
  const latestEda = relatedJobs.find((job) => job.kind === "eda");
  const latestSuccessfulEda = relatedJobs.find((job) => job.kind === "eda" && job.status === "SUCCEEDED");
  const latestPlan = relatedJobs.find((job) => job.kind === "plan");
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
  const projectConfiguration = objectValue(configurationQuery.data);
  const problem = objectValue(projectConfiguration?.problem);
  const recordedTrainingTarget = typeof problem?.target === "string" ? problem.target : null;
  const preprocessingQuery = useQuery({ queryKey: ["artifact-json", successfulTraining?.id, "preprocessing"], queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "preprocessing", signal), enabled: Boolean(successfulTraining && artifactIds.has("preprocessing")) });
  const persistedEdaLedger = objectValue(edaResult.data?.artifact)?.ledger;
  const hasPersistedEdaLedger = Array.isArray(persistedEdaLedger) && persistedEdaLedger.length > 0;
  const ledgerQuery = useQuery({
    queryKey: ["artifact-json", successfulTraining?.id, "decision-ledger"],
    queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "decision-ledger", signal),
    enabled: Boolean(successfulTraining && artifactIds.has("decision-ledger") && (!latestSuccessfulEda || edaResult.isError || (edaResult.isSuccess && !hasPersistedEdaLedger))),
  });
  const diagnosticsQuery = useQuery({
    queryKey: ["artifact-json", successfulTraining?.id, "diagnostics"],
    queryFn: ({ signal }) => api.artifactJson(successfulTraining!.id, "diagnostics", signal),
    enabled: Boolean(successfulTraining && artifactIds.has("diagnostics") && project?.target && recordedTrainingTarget === project?.target),
  });
  const scriptQuery = useQuery({ queryKey: ["artifact-text", successfulTraining?.id, "training-script"], queryFn: ({ signal }) => api.artifactText(successfulTraining!.id, "training-script", signal), enabled: runTab === "script" && Boolean(successfulTraining && artifactIds.has("training-script")), staleTime: 60_000 });
  const verificationResult = useQuery({ queryKey: ["result", "verification", verificationJob?.id], queryFn: ({ signal }) => api.result("verification", verificationJob!.id, signal), enabled: verificationJob?.status === "SUCCEEDED" });
  const predictionResult = useQuery({ queryKey: ["result", "prediction", predictionJob?.id], queryFn: ({ signal }) => api.result("prediction", predictionJob!.id, signal), enabled: predictionJob?.status === "SUCCEEDED" });
  if (projectQuery.isPending) return <Loading label="Loading project workspace…" />;
  if (projectQuery.error) return <ErrorNotice message={projectQuery.error.message} onRetry={() => void projectQuery.refetch()} />;
  if (!project) return <EmptyState title="Project unavailable" description="This project no longer exists or is not accessible." action={<Link className="text-link" to="/projects">Back to projects →</Link>} />;
  if (datasetQuery.error || jobsQuery.error || experimentsQuery.error) return <ErrorNotice message={(datasetQuery.error ?? jobsQuery.error ?? experimentsQuery.error)?.message ?? "Project records could not be loaded."} onRetry={() => { void datasetQuery.refetch(); void jobsQuery.refetch(); void experimentsQuery.refetch(); }} />;
  if (datasetQuery.isPending || jobsQuery.isPending || experimentsQuery.isPending) return <Loading label="Loading dataset and project records…" />;

  const edaArtifact = objectValue(edaResult.data?.artifact);
  const edaTarget = typeof edaArtifact?.target === "string" ? edaArtifact.target : null;
  const trainingTarget = typeof problem?.target === "string" ? problem.target : null;
  const planConfiguration = planQuery.data ? Object.values(planQuery.data.plan.configurations)[0] : undefined;
  const planTarget = planConfiguration?.problem.target ?? null;
  const recordedTarget = trainingTarget ?? planTarget ?? edaTarget;
  const trainingMatchesTarget = Boolean(project.target && trainingTarget === project.target);
  const edaMatchesTarget = Boolean(project.target && edaTarget === project.target);
  const targetContextMismatch = Boolean(project.target && recordedTarget && project.target !== recordedTarget);
  const targetColumns = columnsFor(edaArtifact ?? {}, "target");
  const targetProfile = project.target && edaMatchesTarget ? objectValue(targetColumns[project.target]) : null;
  const selectedTargetTask = trainingMatchesTarget
    ? String(problem?.task ?? "") || null
    : planTarget === project.target
      ? planConfiguration?.problem.task ?? null
      : typeof targetProfile?.task === "string" ? targetProfile.task : null;
  const taskLabel = selectedTargetTask ? humanize(selectedTargetTask) : project.target ? "Target-aware EDA required" : "Target not selected";
  const datasetUrl = `/datasets/${project.dataset_hash}?project=${encodeURIComponent(project.id)}&target=${encodeURIComponent(project.target ?? "")}${latestEda && (!project.target || edaMatchesTarget) ? `&eda=${encodeURIComponent(latestEda.id)}` : ""}`;
  const currentPlanAvailable = Boolean(latestPlan?.status === "SUCCEEDED" && planTarget === project.target);
  const primaryMetric = typeof problem?.primary_metric === "string" ? problem.primary_metric : null;
  const selectedModel = objectValue(projectConfiguration?.model)?.name;
  const runRows = runsQuery.data ?? [];
  const successfulRuns = runRows.filter((run) => run.status.toLowerCase() === "succeeded");
  const metricsLedger = Array.isArray(edaArtifact?.ledger) && edaArtifact.ledger.length > 0 ? edaArtifact.ledger : ledgerQuery.data;
  const dataStats = summarizeEda(edaArtifact);
  const executedFeatureSchema = objectValue(preprocessingQuery.data);
  const hasExecutedFeatureSchema = Array.isArray(executedFeatureSchema?.input) && Array.isArray(executedFeatureSchema.output);
  const packageArtifact = artifactsQuery.data?.artifacts.find((item) => item.id === "model-package" && item.available !== false);
  const packageAvailable = Boolean(packageArtifact);
  const pipeline = makePipeline(Boolean(dataset), latestEda, edaMatchesTarget, hasExecutedFeatureSchema, currentTraining, trainingResult.data, packageAvailable, trainingMatchesTarget);
  const direction = typeof problem?.metric_direction === "string" ? problem.metric_direction : null;
  const bestRun = trainingMatchesTarget && primaryMetric && direction ? findBestRun(successfulRuns, primaryMetric, direction) : null;

  const isHistoricalRun = Boolean(successfulTraining && !trainingMatchesTarget);
  const currentRun = currentTraining ?? successfulTraining;
  const findingsCount = edaArtifact ? getFindings(edaArtifact).length : 0;
  const leakageCount = edaArtifact ? getFindings(edaArtifact).filter((finding) => {
    const severity = String(finding.severity ?? "info").toLowerCase();
    const category = `${String(finding.analyzer ?? "")} ${String(finding.code ?? "")}`.toLowerCase();
    return ["critical", "error", "warning"].includes(severity) && /leak|target_arithmetic/.test(category);
  }).length : 0;
  const settingsDirty = name !== project.name || target !== (project.target ?? "");

  return <div className="project-workspace" data-testid="project-workspace">
    <div className="project-workspace-heading">
      <div className="project-title-row">
        <span className="project-cube" aria-hidden="true"><Box size={25} strokeWidth={1.5} /></span>
        <div><div className="project-title-meta"><h1 title={project.name}>{workspaceTitle(project.name)}</h1><span>Created {createdLabel(project.created_at)}</span></div></div>
      </div>
      <div className="project-heading-actions">
        <Link className="button button-secondary" to={`/projects/${project.id}/leakage`}><span className={leakageCount > 0 ? "leakage-warning-dot is-active" : "leakage-warning-dot"} aria-hidden="true" /> <ShieldAlert size={15} />Leakage &amp; shortcuts{leakageCount > 0 && <span className="leakage-warning-count">{leakageCount}</span>}</Link>
        <Link className="button button-primary" to={currentPlanAvailable ? `/plans/${latestPlan!.id}` : datasetUrl}>
          {currentPlanAvailable ? <FileCode2 size={15} /> : <Play size={15} fill="currentColor" />}
          {currentPlanAvailable ? "Review current-target plan" : "Continue pipeline"}
        </Link>
      </div>
    </div>
    <div className="project-identity-strip" aria-label="Project dataset identity">
      <Database size={14} aria-hidden="true" /><span>Dataset <code title={project.dataset_hash}>{project.dataset_hash.slice(0, 8)}</code> · {project.rows.toLocaleString()} rows · {project.columns.toLocaleString()} cols · {formatBytes(project.size_bytes)} · {taskLabel}</span>
    </div>
    <div className="pipeline-track" aria-label="Pipeline stage status">
      {pipeline.map((stage) => <Link key={stage.name} to={stage.to ?? datasetUrl} className={`pipeline-stage pipeline-${stage.status}`} title={`${stage.name}: ${stage.detail}`}>
        <span className="pipeline-marker" aria-hidden="true">{stage.status === "completed" ? <Check size={13} strokeWidth={2} /> : stage.status === "failed" || stage.status === "unavailable" ? <CircleAlert size={13} /> : stage.status === "running" ? "•" : "—"}</span><span><strong>{stage.name}</strong><small>{pipelineStatusLabel(stage)}</small></span>
      </Link>)}
    </div>
    {targetContextMismatch && <aside className="project-target-warning" role="note" aria-label="Historical target caution">
      <CircleAlert size={17} aria-hidden="true" /><div><strong>Historical results use a different target</strong><p>This project targets <code>{project.target}</code>; its latest saved workflow used <code>{recordedTarget}</code>. Review fresh EDA before using results for this target.</p></div>
      <Link className="project-warning-link" to={datasetUrl}>Review {project.target} data <ArrowRight size={14} /></Link>
    </aside>}

    <div className="project-dashboard-grid">
      <div className="project-primary-column">
      <WorkspaceCard title="Dataset overview" className="project-overview-card" action={<div className="dataset-context-chips"><span>Target <code>{project.target ?? edaTarget ?? "Not selected"}</code></span><span>Task <strong>{taskLabel}</strong></span></div>}>
        <div className="workspace-metric-strip">
          <Metric label="Rows" value={project.rows.toLocaleString()} /><Metric label="Columns" value={String(project.columns)} /><Metric label="Numeric" value={String(dataStats.numeric ?? "Not analyzed")} /><Metric label="Categorical" value={String(dataStats.categorical ?? "Not analyzed")} /><Metric label="Missing cells" value={dataStats.missing === null ? "Not analyzed" : dataStats.missing.toLocaleString()} />
        </div>
        {!edaArtifact && <p className="workspace-note">Column roles and missing-value totals appear after an EDA report is persisted.</p>}
      </WorkspaceCard>

      <WorkspaceCard title="Data insights" className="project-eda-card" action={latestEda && <Link className="project-card-link" to={`/jobs/${latestEda.id}`}>EDA job <ArrowUpRight size={13} /></Link>}>
        {edaTarget && <p className="eda-target-provenance">Target-aware EDA recorded for <code>{edaTarget}</code></p>}
        {latestEda && <div className="workspace-job-state"><StatusBadge status={latestEda.status} /><span>{latestEda.progress?.stage ? humanize(latestEda.progress.stage).replace(/\bEda\b/g, "EDA") : "Durable job snapshot"}</span>{latestEda.status !== "SUCCEEDED" && <Link className="text-link" to={`/jobs/${latestEda.id}`}>View execution</Link>}</div>}
        {edaResult.isPending && latestSuccessfulEda && <Loading label="Loading persisted EDA report…" />}
        {edaResult.error && <ErrorNotice message={edaResult.error.message} onRetry={() => void edaResult.refetch()} />}
        {edaArtifact ? <EdaDashboard artifact={edaArtifact} /> : !latestEda ? <EmptyState title="EDA has not run" description="Run an analysis from the dataset view. Target-aware EDA records target, correlation, and leakage evidence." action={<Link className="button button-secondary" to={datasetUrl}>Review dataset</Link>} /> : latestEda.status === "FAILED" ? <p className="workspace-note">The latest EDA job failed. Open its job record to inspect the stable error category.</p> : latestEda.status !== "SUCCEEDED" ? <p className="workspace-note">EDA is {latestEda.status.toLowerCase()}. This panel will load its persisted report after the worker completes.</p> : <EmptyState title="EDA completed without a structured report" description="The job is successful, but no EDA report is available from its result endpoint." />}
      </WorkspaceCard>

      <WorkspaceCard title="Model comparison" className="project-model-card" action={relatedExperiments[0] && <Link className="project-card-link" to={`/experiments/${relatedExperiments[0].id}?tab=diagnostics`}>Diagnostics <ArrowUpRight size={13} /></Link>}>
        {successfulTraining && !trainingMatchesTarget ? <EmptyState title="No comparable runs for this target" description={`A run for ${trainingTarget ?? "another column"} is available in history. Target-aware training is needed for this comparison.`} action={activeExperiment && <Link className="text-link" to={`/experiments/${activeExperiment.id}?tab=diagnostics`}>Inspect run →</Link>} /> : runsQuery.isPending && Boolean(activeExperiment) ? <Loading label="Loading runs for the selected experiment…" /> : runsQuery.error ? <ErrorNotice message={runsQuery.error.message} onRetry={() => void runsQuery.refetch()} /> : successfulRuns.length && primaryMetric ? <RunComparison runs={successfulRuns} metric={primaryMetric} /> : activeExperiment ? <div className="workspace-note">No comparable successful run scores are recorded for the selected experiment. {runsQuery.data?.length ? "The run records do not expose the selected primary metric." : "Complete an approved training job to add run results."}</div> : <EmptyState title="No experiment for this target" description="Training metrics appear after an approved plan for the selected target has completed." action={<Link className="text-link" to={datasetUrl}>Review data and create a plan →</Link>} />}
        {trainingMatchesTarget && typeof selectedModel === "string" && <div className="selected-model-line"><span>Configured model</span><strong>{humanize(selectedModel)}</strong><span className="workspace-evidence-tag">approved configuration</span></div>}
        {relatedExperiments.length > 0 && <div className="experiment-links">{relatedExperiments.slice(0, 4).map((experiment) => <Link key={experiment.id} to={`/experiments/${experiment.id}`}><span className="mono">{experiment.id}</span><StatusBadge status={experiment.status} /></Link>)}</div>}
      </WorkspaceCard>

      <WorkspaceCard title="Best model" className="project-best-model-card">
        {successfulTraining && !trainingMatchesTarget ? <EmptyState title="No model ranked for this target" description="The available validation metrics do not match this project target." /> : bestRun ? <>
          <div className="best-model-title"><span><Award size={19} /></span><div><strong>{humanize(bestRun.run.model)}</strong><small>Selected by recorded {humanize(primaryMetric ?? "metric")}</small></div></div>
          <div className="best-model-score"><span>{humanize(primaryMetric ?? "primary metric")}</span><strong>{bestRun.score.toPrecision(4)}</strong></div>
          {typeof selectedModel === "string" && <p className="workspace-note">Approved configuration: {humanize(selectedModel)}. Validation ranking is shown separately from approval.</p>}
        </> : selectedModel ? <div className="best-model-empty"><div className="best-model-title"><span><Award size={19} /></span><div><strong>{humanize(String(selectedModel))}</strong><small>Approved model configuration</small></div></div><p className="workspace-note">No finite validation score with a recorded metric direction is available to rank this model.</p></div> : <EmptyState title="No ranked model available" description="A model can be ranked after a successful run records its selected validation metric and direction." />}
        {trainingMatchesTarget && diagnosticsQuery.isPending && successfulTraining && <p className="workspace-note">Loading recorded feature importance…</p>}
        {trainingMatchesTarget && diagnosticsQuery.error && <ErrorNotice message={diagnosticsQuery.error.message} onRetry={() => void diagnosticsQuery.refetch()} />}
        {trainingMatchesTarget && diagnosticsQuery.data !== undefined && diagnosticsQuery.data !== null && <FeatureImportanceSummary value={diagnosticsQuery.data} />}
      </WorkspaceCard>

      <WorkspaceCard title="Latest run" className="project-latest-run-card" action={currentRun && <Link className="project-card-link" to={`/jobs/${currentRun.id}#result`}>View result <ArrowUpRight size={14} /></Link>}>
        <div className="latest-run-heading"><strong>Training</strong>{currentRun ? <StatusBadge status={currentRun.status} /> : <span className="status-badge">Not started</span>}{trainingTarget && <span className={`latest-run-target${isHistoricalRun ? " is-historical" : ""}`}>Target: <code>{trainingTarget}</code>{isHistoricalRun && <span>historical</span>}</span>}</div>
        {currentRun && <div className="latest-run-meta" aria-label="Latest training run metadata">
          <div><span>Job</span><strong><Link className="mono" to={`/jobs/${currentRun.id}`} title={currentRun.id}>{currentRun.id.slice(0, 8)}…</Link><button type="button" className="copy-value-button" aria-label="Copy job ID" onClick={() => void copyValue(currentRun.id, "Job ID")}>Copy</button></strong></div>
          <div><span>Created</span><strong title={formatDate(currentRun.created_at)}>{createdLabel(currentRun.created_at)}</strong></div>
          <div><span>Attempts</span><strong>{currentRun.progress?.attempt ?? currentRun.attempts}</strong></div>
          <div><span>Updated</span><strong title={formatDate(currentRun.updated_at)}>{createdLabel(currentRun.updated_at)}</strong></div>
        </div>}
        <Tabs value={runTab} onValueChange={setRunTab} className="latest-run-tabs">
          <TabsList aria-label="Latest run details"><TabsTrigger value="result">Result</TabsTrigger><TabsTrigger value="script">training.py</TabsTrigger><TabsTrigger value="package">Model package</TabsTrigger><TabsTrigger value="plan">Plan</TabsTrigger></TabsList>
          <TabsContent value="result">
            {currentTraining ? <JobProgress job={currentTraining} live={activeJobState.streamConnected} compact /> : !currentRun ? <EmptyState title="No training run recorded" description="Approve a plan and submit training to create the first run." /> : <p className="workspace-note">The latest training job is {currentRun.status.toLowerCase()}. Open the job to inspect its recorded result.</p>}
            {trainingResult.isPending && successfulTraining && <Loading label="Loading persisted training result…" />}
            {trainingResult.error && <ErrorNotice message={trainingResult.error.message} onRetry={() => void trainingResult.refetch()} />}
            {trainingResult.data && <details className="project-result-details"><summary>Recorded metrics · {trainingTarget ?? "target not recorded"}</summary><JsonTreeSafe value={trainingResult.data.artifact} /></details>}
          </TabsContent>
          <TabsContent value="script">
            {successfulTraining && artifactsQuery.isPending ? <Loading label="Checking the package manifest for training.py…" /> : successfulTraining && artifactsQuery.error ? <ErrorNotice message={artifactsQuery.error.message} onRetry={() => void artifactsQuery.refetch()} /> : successfulTraining && artifactIds.has("training-script") ? scriptQuery.isPending ? <Loading label="Loading manifest-verified training.py…" /> : scriptQuery.error ? <ErrorNotice message={scriptQuery.error.message} onRetry={() => void scriptQuery.refetch()} /> : <TrainingScriptPreview source={scriptQuery.data?.text ?? "The generated script is unavailable."} identity={scriptQuery.data?.identitySha256 ?? null} expanded={scriptOpen} onToggle={() => setScriptOpen((open) => !open)} onCopy={() => void copyValue(scriptQuery.data?.text ?? "", "training.py")} /> : <EmptyState title="Training script not available" description="A completed training package is required. Ingestion and EDA jobs do not produce training.py." />}
          </TabsContent>
          <TabsContent value="package">
            {successfulTraining ? artifactsQuery.isPending ? <Loading label="Checking package manifest…" /> : artifactsQuery.error ? <ErrorNotice message={artifactsQuery.error.message} onRetry={() => void artifactsQuery.refetch()} /> : <>
              <div className="package-tab-heading"><strong>Model package</strong>{trainingTarget && <span className="latest-run-target"><code>{trainingTarget}</code></span>}{artifactIds.has("model-package") && <a className="project-card-link" href={api.artifactUrl(successfulTraining.id, "model-package")} download="glassbox-model-package.zip">Download <ArrowUpRight size={14} /></a>}</div>
              <div className="package-result"><Package size={18} /><div><strong>{packageArtifact?.filename ?? "Portable package"}</strong><small>Manifest-backed · {packageArtifact ? formatBytes(packageArtifact.size_bytes) : "Size unavailable"}</small></div></div>
              <ArtifactLinks jobId={successfulTraining.id} artifacts={artifactsQuery.data?.artifacts ?? []} />
              {verificationJob ? <div className="verification-result"><span>Latest verification</span><StatusBadge status={verificationJob.status} />{verificationResult.data && <div><strong>{String(verificationResult.data.achieved_tier ?? "Integrity check")}</strong><JsonTreeSafe value={verificationResult.data.artifact} /></div>}</div> : <p className="workspace-note">No verification job linked yet. <Link className="text-link" to={`/jobs/${successfulTraining.id}`}>Choose a tier</Link></p>}
              {predictionJob && <div className="verification-result"><span>Latest prediction</span><StatusBadge status={predictionJob.status} />{predictionResult.data && <JsonTreeSafe value={predictionResult.data.artifact} />}</div>}
              {artifactsQuery.data?.pickle_export && <p className="workspace-note">Pickle export is not created here. Use the CLI to export.</p>}
            </> : <EmptyState title="No model package published" description="An approved training job must complete before a portable model package is available." />}
          </TabsContent>
          <TabsContent value="plan">
            {currentPlanAvailable && planQuery.data ? <div className="project-plan-summary"><div><span>Approval</span><StatusBadge status={planQuery.data.approval_status} /></div><div><span>Plan identity</span><code title={planQuery.data.plan_identity}>{planQuery.data.plan_identity.slice(0, 16)}…</code></div><Link className="text-link" to={`/plans/${latestPlan!.id}`}>Inspect approved plan <ArrowUpRight size={14} /></Link></div> : latestPlan ? <div className="project-plan-summary"><span>Latest plan status</span><StatusBadge status={latestPlan.status} /><Link className="text-link" to={`/plans/${latestPlan.id}`}>Open plan <ArrowUpRight size={14} /></Link></div> : <EmptyState title="No plan recorded" description="Create a target-aware plan after reviewing EDA." action={<Link className="text-link" to={datasetUrl}>Review dataset →</Link>} />}
            {preprocessingQuery.data !== undefined && <details className="project-result-details"><summary>Executed feature schema</summary><JsonTreeSafe value={preprocessingQuery.data} /></details>}
          </TabsContent>
        </Tabs>
      </WorkspaceCard>

      <WorkspaceCard title="Project settings" className="project-settings-card">
        <form className="project-settings-form" onSubmit={(event) => { event.preventDefault(); update.mutate(); }}>
          <div><label htmlFor="edit-project-name">Project name</label><Input id="edit-project-name" title={name} value={name} onChange={(event) => setName(event.target.value)} maxLength={200} required /></div>
          <div><label htmlFor="edit-project-target">Target column</label><Input id="edit-project-target" title={target} value={target} onChange={(event) => setTarget(event.target.value)} placeholder="Not selected" maxLength={256} /></div>
          <Button variant="secondary" disabled={!settingsDirty || update.isPending}><Save size={14} />{update.isPending ? "Saving…" : "Save project"}</Button>
          {update.error && <span role="alert" className="form-error">{update.error.message}</span>}
        </form>
        <div className="project-provenance"><span>Created {formatDate(project.created_at)}</span><code title={project.id}>Project {project.id.slice(0, 12)}…</code></div>
      </WorkspaceCard>

      <WorkspaceCard title="Execution history" className="project-history-card">
        {jobsQuery.isPending ? <Loading label="Loading linked jobs…" /> : <DataTable headers={["Operation", "Job", "State", "Updated", ""]} rows={relatedJobs.slice(0, 8)} renderRow={(job) => <tr key={job.id}><td>{humanize(job.kind).replace(/\bEda\b/g, "EDA")}</td><td><Link className="mono" to={`/jobs/${job.id}`} title={job.id}>{job.id.slice(0, 8)}…</Link></td><td><StatusBadge status={job.status} /></td><td><time title={formatDate(job.updated_at)} dateTime={job.updated_at}>{relativeDate(job.updated_at)}</time></td><td><Link className="project-card-link" to={job.kind === "plan" ? `/plans/${job.id}` : `/jobs/${job.id}`}>Open</Link></td></tr>} empty={<EmptyState title="No linked jobs yet" description="EDA, plans, and approved training jobs for this dataset will appear here." />} />}
      </WorkspaceCard>
      </div>

      <aside className="project-context-column" aria-label="Decision and quality evidence">
        <WorkspaceCard title="Decision Ledger" className="project-ledger-card" action={<Link className="project-card-link" to={activeExperiment ? `/experiments/${activeExperiment.id}#decisions` : datasetUrl}>Full record <ArrowUpRight size={13} /></Link>}>
          {Array.isArray(metricsLedger) && metricsLedger.length > 0 ? <LedgerRecords value={metricsLedger} limit={6} prioritizeTarget={project.target} humanizeDecisions /> : ledgerQuery.isPending && (latestSuccessfulEda || successfulTraining) ? <Loading label="Loading persisted Decision Ledger…" /> : <EmptyState title="No ledger entries linked yet" description="Run target-aware EDA or generate a plan to record dataset and feature decisions." action={<Link className="text-link" to={datasetUrl}>Open data review →</Link>} />}
        </WorkspaceCard>

        <WorkspaceCard title="Critical findings" className="project-findings-card" action={<span className="findings-header-action">{Math.min(3, findingsCount)} of {findingsCount} · {latestSuccessfulEda && <Link className="project-card-link" to={`/jobs/${latestSuccessfulEda.id}`}>View all <ArrowUpRight size={13} /></Link>}</span>}>
          {edaArtifact ? <FindingSummary artifact={edaArtifact} /> : <EmptyState title="No findings recorded" description="Data quality and leakage findings appear here after Glassbox persists an EDA report." />}
        </WorkspaceCard>
      </aside>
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
    <div className="project-page-heading"><div><span className="project-eyebrow">Verified packages</span><h1>Model Registry</h1><p>Completed training packages discoverable through the existing manifest-checked artifact API.</p></div></div>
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
    <div className="project-page-heading"><div><span className="project-eyebrow">Recorded outputs</span><h1>Reports</h1><p>EDA, training, verification, and prediction outputs linked to durable job results.</p></div></div>
    {jobs.isPending ? <Loading label="Loading report-producing jobs…" /> : jobs.error ? <ErrorNotice message={jobs.error.message} onRetry={() => void jobs.refetch()} /> : <section className="registry-table-wrap">
      <DataTable headers={["Report type", "Job ID", "State", "Progress stage", "Updated", ""]} rows={reportJobs} renderRow={(job) => <tr key={job.id}><td>{humanize(job.kind)}</td><td><Link className="mono" title={job.id} to={`/jobs/${job.id}`}>{job.id.slice(0, 16)}…</Link></td><td><StatusBadge status={job.status} /></td><td>{job.progress?.stage ? humanize(job.progress.stage) : "No stage snapshot"}</td><td>{formatDate(job.updated_at)}</td><td><Link className="table-link" to={`/jobs/${job.id}#result`}>Open result →</Link></td></tr>} empty={<EmptyState title="No report-producing jobs" description="EDA and model workflow results will appear after their worker jobs complete." />} />
    </section>}
  </div>;
}

export function SettingsPage({ dark, onToggleTheme }: { dark: boolean; onToggleTheme: () => void }) {
  const ready = useQuery({ queryKey: ["ready"], queryFn: ({ signal }) => api.ready(signal), retry: false });
  return <div className="projects-index">
    <div className="project-page-heading"><div><span className="project-eyebrow">Workspace configuration</span><h1>Settings</h1><p>Local interface preference and service readiness.</p></div></div>
    <div className="settings-grid">
      <section className="settings-row"><div><strong>Appearance</strong><p>Choose the workspace color theme. Preference is saved in this browser.</p></div><Button variant="secondary" aria-pressed={dark} onClick={onToggleTheme}>{dark ? "Dark theme" : "Light theme"} · Switch</Button></section>
      <section className="settings-row"><div><strong>Job backend</strong><p>Readiness is reported by the configured Glassbox API. Database credentials are not exposed here.</p></div>{ready.isPending ? <span>Checking…</span> : ready.isSuccess ? <span className="workspace-ready">{ready.data.queue} · ready</span> : <span className="workspace-error">Unavailable</span>}</section>
      <section className="settings-row"><div><strong>About Glassbox</strong><p>Icon set attribution: <a href="https://www.flaticon.com/uicons">Uicons by Flaticon</a>.</p></div><Link className="text-link" to="/welcome">Project overview <ArrowUpRight size={14} /></Link></section>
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
  return <div className="projects-index"><div className="project-page-heading"><div><span className="project-eyebrow">Reference</span><h1>Documentation</h1><p>Project documentation is maintained in the repository.</p></div></div><div className="documentation-list">{links.map(([title, path, description]) => <div key={path}><strong>{title}</strong><code>{path}</code><p>{description}</p></div>)}</div><p className="workspace-note">These paths are repository references and are not served by the local browser application.</p></div>;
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

function columnsFor(artifact: Record<string, unknown>, analyzerName: string): Record<string, unknown> {
  const results = Array.isArray(artifact.results) ? artifact.results : [];
  const analyzer = results.map(objectValue).find((item) => item?.analyzer === analyzerName);
  return objectValue(analyzer?.columns) ?? {};
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function EdaDashboard({ artifact }: { artifact: Record<string, unknown> }) {
  const numeric = columnsFor(artifact, "numerical");
  const categorical = columnsFor(artifact, "categorical");
  const quality = columnsFor(artifact, "quality");
  const correlations = objectValue(columnsFor(artifact, "correlation").associations);
  const associationItems = Array.isArray(correlations?.items) ? correlations.items.map(objectValue).filter((item): item is Record<string, unknown> => item !== null) : [];
  const targetColumns = columnsFor(artifact, "target");
  const targetName = typeof artifact.target === "string" ? artifact.target : Object.keys(targetColumns)[0];
  const targetValues = objectValue(targetColumns[targetName ?? ""]);

  return <div className="eda-dashboard" data-testid="project-eda-dashboard">
    <Tabs defaultValue="distributions" aria-label="Persisted EDA insights">
      <TabsList className="insight-tabs">
        <TabsTrigger value="distributions">Distributions</TabsTrigger>
        <TabsTrigger value="correlations">Correlations</TabsTrigger>
        <TabsTrigger value="missing">Missing values</TabsTrigger>
        <TabsTrigger value="target">Target analysis</TabsTrigger>
      </TabsList>
      <TabsContent value="distributions">
        <div className="insight-chart-grid">
          {Object.entries(numeric).filter(([, raw]) => Array.isArray(objectValue(objectValue(raw)?.histogram)?.counts)).slice(0, 2).map(([name, raw]) => <HistogramCard key={name} name={name} value={objectValue(raw) ?? {}} />)}
          {Object.entries(categorical).filter(([, raw]) => Array.isArray(objectValue(raw)?.top_values)).slice(0, 1).map(([name, raw]) => <CategoryCard key={name} name={name} value={objectValue(raw) ?? {}} />)}
          {Object.keys(numeric).length === 0 && Object.keys(categorical).length === 0 && <EmptyState title="No distributions recorded" description="The persisted EDA report has no numeric histogram or categorical frequency summary." />}
        </div>
      </TabsContent>
      <TabsContent value="correlations">
        {associationItems.length ? <DataTable headers={["Column A", "Measure", "Column B", "Association", "Rows"]} rows={associationItems.slice(0, 12)} renderRow={(item) => <tr key={`${String(item.left)}-${String(item.measure)}-${String(item.right)}-${String(item.value)}`}><td title={String(item.left ?? "")}>{String(item.left ?? "Not recorded")}</td><td>{humanize(String(item.measure ?? "association"))}</td><td title={String(item.right ?? "")}>{String(item.right ?? "Not recorded")}</td><td className="mono">{numberValue(item.value)?.toPrecision(3) ?? "Not recorded"}</td><td>{numberValue(item.pairwise_rows)?.toLocaleString() ?? "Not recorded"}</td></tr>} empty={<EmptyState title="No associations recorded" description="The correlation analyzer did not produce pairwise associations for this report." />} /> : <EmptyState title="No associations recorded" description="The persisted correlation analyzer did not return pairwise associations." />}
      </TabsContent>
      <TabsContent value="missing">
        <MissingValueSummary columns={quality} />
      </TabsContent>
      <TabsContent value="target">
        {targetValues ? <div className="target-summary"><div className="target-summary-heading"><span>Target column</span><strong>{targetName ?? "Not recorded"}</strong></div><JsonTreeSafe value={targetValues} /></div> : <EmptyState title="Target analysis unavailable" description="No target-specific summary was persisted for this EDA run." />}
      </TabsContent>
    </Tabs>
    <details className="eda-full-report"><summary>Inspect full persisted EDA evidence</summary><EdaReport value={artifact} showLedger={false} /></details>
  </div>;
}

function HistogramCard({ name, value }: { name: string; value: Record<string, unknown> }) {
  const histogram = objectValue(value.histogram);
  const counts = Array.isArray(histogram?.counts) ? histogram.counts.map(numberValue).filter((item): item is number => item !== null) : [];
  const maximumCount = Math.max(0, ...counts);
  const scaleMaximum = Math.max(1, maximumCount);
  const quantiles = objectValue(value.quantiles);
  const edges = Array.isArray(histogram?.edges) ? histogram.edges.map(numberValue).filter((item): item is number => item !== null) : [];
  const lowerBound = edges[0] ?? numberValue(quantiles?.["0.01"]);
  const upperBound = edges.at(-1) ?? numberValue(quantiles?.["0.99"]);
  if (counts.length === 0) return <div className="insight-chart"><h3>{name}</h3><p className="workspace-note">No histogram bins were persisted.</p></div>;
  return <div className="insight-chart"><h3 title={name}>{name}</h3>
    <div className="insight-histogram-layout">
      <div className="insight-histogram-y" aria-hidden="true"><span>{maximumCount.toLocaleString()}</span><span>0</span></div>
      <div className="insight-histogram" role="img" aria-label={`Persisted histogram for ${name}; ${counts.length} bins; counts range from zero to ${maximumCount.toLocaleString()} rows`}>
        {counts.map((count, index) => {
          const binStart = edges[index];
          const binEnd = edges[index + 1];
          const binRange = binStart !== undefined && binEnd !== undefined ? `, ${binStart.toPrecision(4)} to ${binEnd.toPrecision(4)}` : "";
          return <span key={index} title={`Bin ${index + 1}${binRange}: ${count.toLocaleString()} rows`} style={{ height: `${Math.max(2, count / scaleMaximum * 100)}%` }} />;
        })}
      </div>
    </div>
    <div className="insight-chart-range"><span>{lowerBound === null ? "Lower range unavailable" : lowerBound.toPrecision(4)}</span><small>1st–99th percentile · {counts.length} bins</small><span>{upperBound === null ? "Upper range unavailable" : upperBound.toPrecision(4)}</span></div>
    {numberValue(histogram?.underflow) !== null || numberValue(histogram?.overflow) !== null ? <small className="insight-method">Outside plotted range: {numberValue(histogram?.underflow)?.toLocaleString() ?? "—"} below · {numberValue(histogram?.overflow)?.toLocaleString() ?? "—"} above</small> : null}
  </div>;
}

function CategoryCard({ name, value }: { name: string; value: Record<string, unknown> }) {
  const values = Array.isArray(value.top_values) ? value.top_values.map(objectValue).filter((item): item is Record<string, unknown> => item !== null).slice(0, 5) : [];
  const maximum = Math.max(1, ...values.map((item) => numberValue(item.count) ?? 0));
  if (values.length === 0) return <div className="insight-chart"><h3>{name}</h3><p className="workspace-note">No categorical values were persisted.</p></div>;
  return <div className="insight-chart"><h3 title={name}>{name}</h3><div className="insight-category-list">{values.map((item, index) => { const count = numberValue(item.count) ?? 0; const label = item.value == null ? "Missing" : String(item.value); return <div key={`${label}-${index}`}><span title={label}>{label}</span><i aria-hidden="true"><b style={{ width: `${count / maximum * 100}%` }} /></i><strong>{count.toLocaleString()}</strong></div>; })}</div><small className="insight-method">Top recorded values · {numberValue(value.distinct_count)?.toLocaleString() ?? "Distinct count unavailable"} distinct</small></div>;
}

function MissingValueSummary({ columns }: { columns: Record<string, unknown> }) {
  const records = Object.entries(columns).filter(([name]) => name !== "__dataset__").map(([name, raw]) => {
    const value = objectValue(raw) ?? {};
    return { name, count: numberValue(value.null_count), pct: numberValue(value.null_pct), dtype: String(value.dtype ?? "Not recorded") };
  }).filter((item) => item.count !== null || item.pct !== null).sort((first, second) => (second.count ?? -1) - (first.count ?? -1));
  if (!records.length || records.every((item) => (item.count ?? 0) === 0 && (item.pct ?? 0) === 0)) return <EmptyState title="No missing values recorded" description="The quality analyzer found no missing values, or did not persist a per-column missing-value summary." />;
  return <DataTable headers={["Column", "Missing rows", "Missing share", "Detected type"]} rows={records.slice(0, 14)} renderRow={(item) => <tr key={item.name}><td>{item.name}</td><td className="mono">{item.count?.toLocaleString() ?? "Not recorded"}</td><td className="mono">{item.pct === null ? "Not recorded" : `${(item.pct * 100).toFixed(2)}%`}</td><td>{item.dtype}</td></tr>} empty={<EmptyState title="No missing-value records" description="No quality summaries were persisted." />} />;
}

function FindingSummary({ artifact }: { artifact: Record<string, unknown> }) {
  const findings = getFindings(artifact);
  return findings.length ? <div className="recorded-findings-list">
    <p className="recorded-findings-note">No features are removed automatically. Use <code>--exclude</code> to apply a deliberate exclusion.</p>
    {findings.slice(0, 3).map((finding) => {
      const evidence = objectValue(finding.evidence);
      const analyzer = String(finding.analyzer);
      const columns = Array.isArray(finding.columns) ? finding.columns.filter((name): name is string => typeof name === "string") : [];
      return <article key={String(finding.key)}>
        <span className={`eda-severity eda-severity-${String(finding.severity ?? "info").toLowerCase()}`}>{humanize(String(finding.severity ?? "finding"))}</span>
        <div>
          <strong>{String(finding.message ?? "No finding message recorded")}</strong>
          <small>{analyzerLabel(analyzer)}{columns.length ? ` · ${columns.join(", ")}` : ""}</small>
          {evidence && <details className="recorded-finding-evidence"><summary>Evidence</summary><dl>
            {Object.entries(evidence).slice(0, 10).map(([key, value]) => <div key={key}><dt>{humanize(key)}</dt><dd>{typeof value === "object" && value !== null ? <code>{JSON.stringify(value)}</code> : value === null ? "Not recorded" : String(value)}</dd></div>)}
          </dl></details>}
        </div>
      </article>;
    })}
    {findings.length > 3 && <p className="small-note">Showing the three highest-priority findings of {findings.length} recorded findings.</p>}
  </div> : <EmptyState title="No findings recorded" description="The persisted EDA report contains no quality or leakage findings." />;
}

function getFindings(artifact: Record<string, unknown>): Record<string, unknown>[] {
  const results = Array.isArray(artifact.results) ? artifact.results : [];
  const findings: Record<string, unknown>[] = [];
  for (const raw of results) {
    const analyzer = objectValue(raw);
    if (!Array.isArray(analyzer?.findings)) continue;
    for (const [index, rawFinding] of analyzer.findings.entries()) {
      const finding = objectValue(rawFinding);
      if (finding) findings.push({ ...finding, analyzer: analyzer.analyzer ?? "analysis", key: `${String(analyzer.analyzer ?? "analysis")}-${index}` });
    }
  }
  const severityRank: Record<string, number> = { critical: 0, error: 1, warning: 2, info: 3 };
  findings.sort((first, second) => {
    const arithmeticRisk = (finding: Record<string, unknown>) => String(finding.code ?? "").toLowerCase() === "target_arithmetic_identity" ? -1 : severityRank[String(finding.severity ?? "info").toLowerCase()] ?? 4;
    return arithmeticRisk(first) - arithmeticRisk(second);
  });
  return findings;
}

function analyzerLabel(value: string): string {
  return humanize(value).replace(/\bEda\b/g, "EDA");
}

function pipelineStatusLabel(stage: PipelineItem): string {
  if (stage.status === "completed") return "Done";
  if (stage.status === "failed") return "Blocked";
  if (stage.status === "unavailable") return /different|another target|belongs to another/i.test(stage.detail) ? "Different target" : "Needs review";
  if (stage.status === "running") return "Running";
  if (stage.status === "waiting") return "Queued";
  return "Not started";
}

function FeatureImportanceSummary({ value }: { value: unknown }) {
  const report = objectValue(value);
  const importance = objectValue(report?.feature_importance);
  const entries = Array.isArray(importance?.entries) ? importance.entries.map(objectValue).filter((item): item is Record<string, unknown> => item !== null).slice(0, 5) : [];
  if (importance?.status !== "available" || entries.length === 0) return <p className="workspace-note">{typeof importance?.reason === "string" ? importance.reason : "Native feature importance was not recorded for this estimator."}</p>;
  const maximum = Math.max(0, ...entries.map((item) => numberValue(item.value) ?? 0));
  return <div className="best-model-importance"><span>Native feature importance</span>{entries.map((item, index) => { const score = numberValue(item.value) ?? 0; return <div key={`${String(item.feature)}-${index}`}><code title={String(item.feature)}>{String(item.feature)}</code><i aria-hidden="true"><b style={{ width: `${maximum > 0 ? score / maximum * 100 : 0}%` }} /></i><strong>{score.toPrecision(3)}</strong></div>; })}<small>Estimator-reported values · transformed feature space</small></div>;
}

function findBestRun(runs: ExperimentRun[], metric: string, direction: string): { run: ExperimentRun; score: number } | null {
  if (direction !== "maximize" && direction !== "minimize") return null;
  const candidates = runs.flatMap((run) => {
    const metrics = objectValue(parseJson(run.metrics_json));
    const validation = objectValue(metrics?.validation_metrics);
    const score = numberValue(validation?.[metric]);
    return run.status.toLowerCase() === "succeeded" && score !== null ? [{ run, score }] : [];
  });
  candidates.sort((first, second) => direction === "maximize" ? second.score - first.score : first.score - second.score);
  return candidates[0] ?? null;
}

type PipelineItem = { name: string; detail: string; status: "completed" | "running" | "waiting" | "failed" | "pending" | "unavailable"; to?: string };
function makePipeline(
  hasDataset: boolean,
  eda: JobRecord | undefined,
  edaMatchesTarget: boolean,
  hasExecutedFeatureSchema: boolean,
  training: JobRecord | undefined,
  trainingResult: { artifact?: unknown } | undefined,
  packageAvailable: boolean,
  trainingMatchesTarget: boolean,
): PipelineItem[] {
  const resultArtifact = objectValue(trainingResult?.artifact);
  const metrics = [
    objectValue(resultArtifact?.validation),
    objectValue(resultArtifact?.test),
    objectValue(resultArtifact?.validation_metrics),
    objectValue(resultArtifact?.test_metrics),
    objectValue(resultArtifact?.metrics),
  ].filter((value): value is Record<string, unknown> => value !== null);
  const evaluationRecorded = metrics.some((record) => [
    "accuracy", "precision", "recall", "f1", "f1_macro", "f1_weighted",
    "roc_auc", "roc_auc_ovr", "average_precision", "log_loss", "mae", "rmse", "r2",
  ].some((key) => numberValue(record[key]) !== null));
  const edaStage = eda?.status === "SUCCEEDED" && !edaMatchesTarget
    ? { name: "EDA", detail: "Latest EDA targets another column", status: "unavailable" as const, to: `/jobs/${eda.id}` }
    : jobStage("EDA", eda);
  const trainingStage = training?.status === "SUCCEEDED" && !trainingMatchesTarget
    ? { name: "Model training", detail: "Successful historical run · different target", status: "unavailable" as const, to: `/jobs/${training.id}` }
    : jobStage("Model training", training);
  const evaluationStage: PipelineItem = training?.status === "FAILED" || training?.status === "TIMED_OUT"
    ? { name: "Evaluation", detail: "Training did not complete", status: "failed", to: `/jobs/${training.id}` }
    : training?.status === "SUCCEEDED" && !trainingMatchesTarget
      ? { name: "Evaluation", detail: "Metrics belong to another target", status: "unavailable", to: `/jobs/${training.id}` }
      : training?.status === "SUCCEEDED" && evaluationRecorded
        ? { name: "Evaluation", detail: "Validation and test metrics recorded", status: "completed", to: `/jobs/${training.id}` }
        : training?.status === "SUCCEEDED"
          ? { name: "Evaluation", detail: "No valid metric values recorded", status: "unavailable", to: `/jobs/${training.id}` }
          : { name: "Evaluation", detail: "Waiting for a completed training result", status: "pending", to: training ? `/jobs/${training.id}` : undefined };
  const exportStage: PipelineItem = packageAvailable && trainingMatchesTarget
    ? { name: "Export", detail: "Portable package available", status: "completed" }
    : packageAvailable
      ? { name: "Export", detail: "Package belongs to another target", status: "unavailable" }
      : { name: "Export", detail: "No package recorded", status: "pending" };
  return [
    { name: "Data profiling", detail: hasDataset ? "Schema registered" : "Not available", status: hasDataset ? "completed" : "pending" },
    edaStage,
    { name: "Cleaning", detail: "No separate cleaning result persisted", status: "unavailable" },
    training?.status === "SUCCEEDED" && !trainingMatchesTarget
      ? { name: "Feature engineering", detail: "Schema belongs to another target run", status: "unavailable" }
      : { name: "Feature engineering", detail: hasExecutedFeatureSchema ? "Executed input/output schema" : "No executed schema recorded", status: hasExecutedFeatureSchema && trainingMatchesTarget ? "completed" : "pending" },
    trainingStage,
    evaluationStage,
    exportStage,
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
  const [showAll, setShowAll] = useState(false);
  const visible = artifacts.filter((artifact) => artifact.available !== false);
  const shown = showAll ? visible : visible.slice(0, 5);
  if (!visible.length) return <p className="workspace-note">No manifest-verified package files are available.</p>;
  return <div className="artifact-file-list"><table><thead><tr><th>File</th><th>Size</th></tr></thead><tbody>{shown.map((artifact) => <tr key={artifact.id}>
    <td><a href={api.artifactUrl(jobId, artifact.id)} download={artifact.filename} title={`${artifact.filename} · ${artifact.identity_sha256 ?? "identity unavailable"}`}>{artifact.filename}</a></td><td>{formatBytes(artifact.size_bytes)}</td>
  </tr>)}</tbody></table>{visible.length > 5 && <button type="button" className="text-link" onClick={() => setShowAll((value) => !value)}>{showAll ? "Show fewer" : `Show all ${visible.length} files`}</button>}</div>;
}

function TrainingScriptPreview({ source, identity, expanded, onToggle, onCopy }: { source: string; identity: string | null; expanded: boolean; onToggle: () => void; onCopy: () => void }) {
  const lines = source.split("\n");
  const preview = expanded ? source : lines.slice(0, 10).join("\n");
  return <div className="training-script-preview">
    <div className="script-toolbar"><span><FileCode2 size={15} /> training.py</span>{identity && <code title={identity}>SHA-256 {identity.slice(0, 12)}…</code>}<button className="quiet-action" type="button" onClick={onCopy}>Copy</button></div>
    <pre className="training-source training-source-preview"><code>{highlightPython(preview)}</code></pre>
    {lines.length > 10 && <button className="text-link" type="button" onClick={onToggle}>{expanded ? "Show first 10 lines" : `Show all ${lines.length} lines`}</button>}
  </div>;
}

function highlightPython(source: string): ReactNode[] {
  const tokenPattern = /#.*$|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield)\b|\b\d+(?:\.\d+)?\b/gm;
  const keywords = new Set(["and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif", "else", "except", "False", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass", "raise", "return", "True", "try", "while", "with", "yield"]);
  const rendered: ReactNode[] = [];
  let cursor = 0;
  for (const match of source.matchAll(tokenPattern)) {
    const token = match[0];
    const start = match.index ?? cursor;
    if (start > cursor) rendered.push(source.slice(cursor, start));
    const className = token.startsWith("#") ? "python-comment" : token.startsWith("\"") || token.startsWith("'") ? "python-string" : keywords.has(token) ? "python-keyword" : /^\d/.test(token) ? "python-number" : null;
    rendered.push(className ? <span className={className} key={start}>{token}</span> : token);
    cursor = start + token.length;
  }
  if (cursor < source.length) rendered.push(source.slice(cursor));
  return rendered;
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
