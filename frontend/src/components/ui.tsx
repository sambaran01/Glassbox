import * as React from "react";
import type { ButtonHTMLAttributes, HTMLAttributes, InputHTMLAttributes, LabelHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import * as AlertDialogPrimitive from "@radix-ui/react-alert-dialog";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import { useQuery } from "@tanstack/react-query";
import { LoaderCircle, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, X, Database, FlaskConical, ListTodo, WandSparkles, Boxes, FileText, Search, Settings2, BookOpen, FolderPlus, FolderKanban, Box, ChevronRight } from "./icons";
import { Logo } from "./Logo";
import { Link, NavLink, Outlet, useLocation, useMatch } from "react-router-dom";
import { api, type DatasetRecord, type ExperimentRecord, type JobRecord, type JobStatus } from "../lib/api";
import { formatDate, formatProjectDatasetName, formatProjectName, humanize } from "../lib/format";
import { cn } from "../lib/cn";

const buttonStyles = {
  primary: "button-primary",
  secondary: "button-secondary",
  quiet: "button-quiet",
  danger: "button-danger",
} as const;

export function Button({
  children,
  variant = "primary",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof buttonStyles }) {
  return (
    <button
      className={cn(
        "button inline-flex min-h-10 items-center justify-center gap-2 whitespace-nowrap rounded-md px-3.5 text-sm font-medium transition-colors",
        buttonStyles[variant],
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}

export function Panel({
  title,
  action,
  children,
  className,
}: {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("panel card rounded-lg border bg-card text-card-foreground shadow-soft", className)}>
      {(title || action) && (
        <div className="panel-header flex items-center justify-between gap-4 border-b px-5 py-3.5">
          {title && <h2 className="text-sm font-semibold tracking-tight">{title}</h2>}
          {action}
        </div>
      )}
      <div className="panel-content p-5">{children}</div>
    </section>
  );
}

export function PageHeading({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-heading flex items-end justify-between gap-6">
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-muted-foreground">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1.5 max-w-3xl text-sm leading-6 text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="heading-actions flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return (
    <div className="empty-state flex min-h-40 flex-col items-center justify-center px-5 py-8 text-center">
      <h3 className="text-sm font-medium">{title}</h3>
      <p className="mt-1 max-w-sm text-sm leading-6 text-muted-foreground">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Skeleton({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />;
}

export function Loading({ label = "Loading workspace data…" }: { label?: string }) {
  return (
    <div role="status" className="loading-state flex min-h-48 flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
      <div className="grid w-full max-w-2xl gap-3" aria-hidden="true"><Skeleton className="h-7 w-1/3" /><Skeleton className="h-24" /><Skeleton className="h-16" /></div>
      <span>{label}</span>
    </div>
  );
}

export function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="error-notice rounded-md border border-destructive/25 bg-destructive/5 p-4 text-sm">
      <strong className="font-medium text-destructive">Something needs attention</strong>
      <p className="my-2 leading-6 text-muted-foreground">{message}</p>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

const statusClass: Record<string, string> = {
  QUEUED: "queued",
  RUNNING: "running",
  SUCCEEDED: "succeeded",
  FAILED: "failed",
  CANCELLED: "cancelled",
  TIMED_OUT: "timed-out",
  VERIFIED: "succeeded",
  SUPERSEDED: "queued",
  INVALIDATED: "failed",
  UNVERIFIED: "unknown",
};

export function StatusBadge({ status }: { status: JobStatus | string }) {
  const normalized = status.toUpperCase() as JobStatus;
  return <span className={`status-badge status-${statusClass[normalized] ?? "unknown"}`}><span className="status-dot" />{status.replaceAll("_", " ")}</span>;
}

export function JobSummary({ job, compact = false }: { job: JobRecord; compact?: boolean }) {
  const progress = job.progress;
  const terminal = ["SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"].includes(job.status);
  return (
    <div className={`job-summary ${compact ? "job-summary-compact" : ""}`}>
      <div className="job-summary-top"><div><div className="job-type">{job.kind.replaceAll("_", " ")}</div><Link className="mono-link" to={`/jobs/${job.id}`}>{job.id.slice(0, 12)}…</Link></div><StatusBadge status={job.status} /></div>
      {!compact && <div className="job-summary-progress">{progress?.stage ? <><strong>{progress.stage.replaceAll("_", " ")}</strong><span>{progress.message || (terminal ? "Latest recorded stage" : "Working through the current stage")}</span></> : <span>{job.status === "QUEUED" ? "Waiting for an available worker" : "No progress snapshot has been reported yet"}</span>}</div>}
      <div className="job-summary-foot"><span>Updated {formatDate(job.updated_at)}</span>{job.failure_reason && <span className="failure-label">{job.failure_reason}</span>}</div>
    </div>
  );
}

export function JsonTree({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) return <span className="json-null">Not available</span>;
  if (typeof value !== "object") return <span className={`json-scalar json-${typeof value}`}>{String(value)}</span>;
  if (depth >= 4) return <span className="json-muted">Nested details</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="json-muted">None</span>;
    return <ul className="json-list">{value.slice(0, 30).map((item, index) => <li key={index}><JsonTree value={item} depth={depth + 1} /></li>)}{value.length > 30 && <li className="json-muted">{value.length - 30} more items</li>}</ul>;
  }
  const entries = Object.entries(value as Record<string, unknown>);
  if (!entries.length) return <span className="json-muted">None</span>;
  return <dl className={`json-grid ${depth > 0 ? "json-grid-nested" : ""}`}>{entries.slice(0, 50).map(([key, child]) => {
    const nested = typeof child === "object" && child !== null;
    const count = Array.isArray(child) ? child.length : nested ? Object.keys(child as Record<string, unknown>).length : 0;
    return <div className="json-field" key={key}><dt>{humanize(key)}</dt><dd>{nested ? <details className="json-nested"><summary>{Array.isArray(child) ? `${count} recorded items` : `${count} recorded fields`}</summary><JsonTree value={child} depth={depth + 1} /></details> : <JsonTree value={child} depth={depth + 1} />}</dd></div>;
  })}{entries.length > 50 && <div className="json-muted">{entries.length - 50} additional fields</div>}</dl>;
}

export function DataTable<T>({ headers, rows, renderRow, empty }: { headers: string[]; rows: T[]; renderRow: (row: T) => ReactNode; empty: ReactNode }) {
  if (!rows.length) return <>{empty}</>;
  return <div className="table-wrap w-full overflow-x-auto"><table className="w-full caption-bottom text-sm"><thead><tr>{headers.map((header) => <th className="h-10 border-b px-3 text-left align-middle text-xs font-medium text-muted-foreground" key={header}>{header}</th>)}</tr></thead><tbody>{rows.map(renderRow)}</tbody></table></div>;
}

export const Tabs = TabsPrimitive.Root;
export const TabsList = ({ className, ...props }: TabsPrimitive.TabsListProps) => <TabsPrimitive.List className={cn("tabs-list inline-flex h-9 items-center gap-1 rounded-md bg-muted p-1 text-muted-foreground", className)} {...props} />;
export const TabsTrigger = ({ className, ...props }: TabsPrimitive.TabsTriggerProps) => <TabsPrimitive.Trigger className={cn("tabs-trigger inline-flex items-center justify-center rounded-sm px-3 py-1.5 text-sm font-medium transition-all hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50 data-[state=active]:bg-background data-[state=active]:text-foreground data-[state=active]:shadow-sm", className)} {...props} />;
export const TabsContent = ({ className, ...props }: TabsPrimitive.TabsContentProps) => <TabsPrimitive.Content className={cn("tabs-content mt-4 focus-visible:outline-none", className)} {...props} />;

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogTitle = DialogPrimitive.Title;
export function DialogContent({ className, children, ...props }: DialogPrimitive.DialogContentProps) {
  return <DialogPrimitive.Portal><DialogPrimitive.Overlay className="dialog-overlay fixed inset-0 z-50 bg-black/45 backdrop-blur-[1px]" /><DialogPrimitive.Content className={cn("dialog-content fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-lg border bg-card p-6 shadow-lg focus:outline-none", className)} {...props}>{children}<DialogPrimitive.Close aria-label="Close dialog" className="absolute right-4 top-4 rounded-sm p-1 text-muted-foreground opacity-70 transition-opacity hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"><X size={16} /></DialogPrimitive.Close></DialogPrimitive.Content></DialogPrimitive.Portal>;
}

export const AlertDialog = AlertDialogPrimitive.Root;
export const AlertDialogTrigger = AlertDialogPrimitive.Trigger;
export const AlertDialogTitle = AlertDialogPrimitive.Title;
export const AlertDialogDescription = AlertDialogPrimitive.Description;
export function AlertDialogContent({ className, children, ...props }: AlertDialogPrimitive.AlertDialogContentProps) {
  return <AlertDialogPrimitive.Portal><AlertDialogPrimitive.Overlay className="dialog-overlay fixed inset-0 z-50 bg-black/45 backdrop-blur-[1px]" /><AlertDialogPrimitive.Content className={cn("dialog-content fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border bg-card p-6 shadow-lg focus:outline-none", className)} {...props}>{children}</AlertDialogPrimitive.Content></AlertDialogPrimitive.Portal>;
}
export function AlertDialogCancel({ className, ...props }: AlertDialogPrimitive.AlertDialogCancelProps) {
  return <AlertDialogPrimitive.Cancel className={cn("button button-secondary", className)} {...props} />;
}
export function AlertDialogAction({ className, ...props }: AlertDialogPrimitive.AlertDialogActionProps) {
  return <AlertDialogPrimitive.Action className={cn("button button-danger", className)} {...props} />;
}

export function TooltipProvider({ children }: { children: ReactNode }) { return <TooltipPrimitive.Provider delayDuration={350}>{children}</TooltipPrimitive.Provider>; }
export function Tooltip({ children, content }: { children: ReactNode; content: string }) {
  return <TooltipPrimitive.Root><TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger><TooltipPrimitive.Portal><TooltipPrimitive.Content sideOffset={6} className="tooltip-content z-50 rounded-md bg-foreground px-2.5 py-1.5 text-xs text-background shadow-md">{content}<TooltipPrimitive.Arrow className="fill-foreground" /></TooltipPrimitive.Content></TooltipPrimitive.Portal></TooltipPrimitive.Root>;
}

export function Breadcrumb({ items }: { items: { label: string; to?: string }[] }) {
  return <nav aria-label="Breadcrumb" className="breadcrumb-nav"><ol className="flex items-center gap-1.5 text-sm text-muted-foreground">{items.map((item, index) => <li key={`${item.label}-${index}`} className="flex min-w-0 items-center gap-1.5">{index > 0 && <ChevronRight size={13} aria-hidden="true" className="shrink-0 text-muted-foreground/60" />}{item.to ? <Link className="truncate transition-colors hover:text-foreground" to={item.to}>{item.label}</Link> : <span aria-current="page" className="truncate text-foreground">{item.label}</span>}</li>)}</ol></nav>;
}

const workspaceNavigation = [
  { to: "/workspace", label: "Overview", icon: Box },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/datasets", label: "Datasets", icon: Database },
];

const analysisNavigation = [
  { to: "/experiments", label: "Experiments", icon: FlaskConical },
  { to: "/models", label: "Model Registry", icon: Boxes },
  { to: "/reports", label: "Reports", icon: FileText },
];

const operationsNavigation = [
  { to: "/jobs", label: "Jobs", icon: ListTodo },
  { to: "/predictions", label: "Predictions", icon: WandSparkles },
];

const pageLabels: Record<string, string> = {
  projects: "Projects",
  datasets: "Datasets",
  upload: "Upload dataset",
  experiments: "Experiments",
  plans: "Plan review",
  jobs: "Jobs",
  predictions: "Predictions",
  models: "Model Registry",
  reports: "Reports",
  settings: "Settings",
  documentation: "Documentation",
};

function ThemeToggle({ dark, onToggle }: { dark: boolean; onToggle: () => void }) {
  return (
    <Button variant="quiet" className="icon-button size-9 px-0" aria-label={`Switch to ${dark ? "light" : "dark"} mode`} aria-pressed={dark} onClick={onToggle}>
      {dark ? <Sun size={16} /> : <Moon size={16} />}
    </Button>
  );
}

export function AppShell({ dark, onToggleTheme }: { dark: boolean; onToggleTheme: () => void }) {
  const location = useLocation();
  const projectMatch = useMatch("/projects/:projectId");
  const projectQuery = useQuery({
    queryKey: ["project", projectMatch?.params.projectId],
    queryFn: ({ signal }) => api.project(projectMatch!.params.projectId!, signal),
    enabled: Boolean(projectMatch?.params.projectId),
  });
  const [collapsed, setCollapsed] = React.useState(false);
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const navigationRef = React.useRef<HTMLElement>(null);
  const wasMobileOpen = React.useRef(false);
  const segments = location.pathname.split("/").filter(Boolean);
  const crumbs: { label: string; to?: string }[] = projectMatch
    ? [
        { label: "Projects", to: "/projects" },
        { label: projectQuery.data?.name ?? "Project workspace" },
      ]
    : [{ label: "Workspace", to: "/workspace" }];
  if (!projectMatch) {
    for (let index = 0; index < segments.length; index += 1) {
      const segment = segments[index]!;
      const previous = index > 0 ? segments[index - 1] : "";
      const label = pageLabels[segment] ?? (previous === "datasets" || previous === "experiments" || previous === "jobs" || previous === "plans" || previous === "projects" ? `${segment.slice(0, 10)}…` : segment);
      crumbs.push(index === segments.length - 1 ? { label } : { label, to: `/${segments.slice(0, index + 1).join("/")}` });
    }
  }
  const closeMobile = () => setMobileOpen(false);

  React.useEffect(() => {
    if (!mobileOpen) {
      if (wasMobileOpen.current) {
        wasMobileOpen.current = false;
        document.querySelector<HTMLButtonElement>(".nav-toggle")?.focus();
      }
      return;
    }

    wasMobileOpen.current = true;
    navigationRef.current?.querySelector<HTMLAnchorElement>("a[href]")?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMobileOpen(false);
      }
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [mobileOpen]);

  return (
    <div className={`app-frame${collapsed ? " sidebar-collapsed" : ""}`}>
      {mobileOpen && <button className="mobile-overlay" aria-label="Close navigation" onClick={closeMobile} />}
      <aside ref={navigationRef} id="workspace-navigation" className={`sidebar${mobileOpen ? " sidebar-mobile-open" : ""}`} aria-label="Workspace navigation">
        <Link className="brand" to="/workspace" aria-label="Glassbox workspace overview" onClick={closeMobile}>
          <Logo wordmark={false} />
          <span className="brand-copy"><strong>GLASSBOX</strong><small>See the Data. Understand the Decisions.</small></span>
        </Link>
        <Link className="sidebar-quick-action" to="/projects" title={collapsed ? "New Project" : undefined} onClick={closeMobile}>
          <FolderPlus size={16} strokeWidth={1.8} aria-hidden="true" /><span className="nav-label">New Project</span>
        </Link>
        <div className="nav-caption">Workspace</div>
        <nav aria-label="Workspace navigation" className="main-nav">
          {workspaceNavigation.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} title={collapsed ? label : undefined} onClick={closeMobile}>
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span className="nav-label">{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="nav-caption nav-caption-analysis">Analysis</div>
        <nav aria-label="Analysis navigation" className="main-nav main-nav-analysis">
          {analysisNavigation.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} title={collapsed ? label : undefined} onClick={closeMobile}>
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span className="nav-label">{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="nav-caption nav-caption-operations">Execution</div>
        <nav aria-label="Execution navigation" className="main-nav main-nav-operations">
          {operationsNavigation.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} title={collapsed ? label : undefined} onClick={closeMobile}>
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span className="nav-label">{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <NavLink to="/settings" title={collapsed ? "Settings" : undefined} onClick={closeMobile}><Settings2 size={16} aria-hidden="true" /><span className="nav-label">Settings</span></NavLink>
          <NavLink to="/documentation" title={collapsed ? "Documentation" : undefined} onClick={closeMobile}><BookOpen size={16} aria-hidden="true" /><span className="nav-label">Documentation</span></NavLink>
          <span className="icon-attribution">Uicons by <a href="https://www.flaticon.com/uicons">Flaticon</a> · <Link to="/welcome">About Glassbox</Link></span>
          <div className="sidebar-profile">
            <span className="sidebar-avatar" aria-hidden="true">G</span>
            <span className="sidebar-profile-copy"><strong>Demo workspace</strong><small>Single-user preview</small></span>
            <Button variant="quiet" className="icon-button collapse-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed((value) => !value)}>
              {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
            </Button>
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-leading">
            <Button variant="quiet" className="icon-button nav-toggle" aria-label={mobileOpen ? "Close navigation" : "Open navigation"} aria-expanded={mobileOpen} aria-controls="workspace-navigation" onClick={() => setMobileOpen((open) => !open)}>
              {mobileOpen ? <X size={17} /> : <Menu size={17} />}
            </Button>
            <Breadcrumb items={crumbs} />
          </div>
          <div className="topbar-right"><WorkspaceSearch /><ThemeToggle dark={dark} onToggle={onToggleTheme} /></div>
        </header>
        <main id="main-content" className="main-content"><Outlet /></main>
      </div>
    </div>
  );
}

function WorkspaceSearch() {
  const [open, setOpen] = React.useState(false);
  const [term, setTerm] = React.useState("");
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal), enabled: open });
  const projects = useQuery({ queryKey: ["projects"], queryFn: ({ signal }) => api.projects(signal), enabled: open });
  const experiments = useQuery({ queryKey: ["experiments"], queryFn: ({ signal }) => api.experiments(signal), enabled: open });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal), enabled: open });

  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const normalized = term.trim().toLowerCase();
  const matches = [
    ...(projects.data ?? []).map((item) => ({ label: formatProjectName(item.name), meta: `${formatProjectDatasetName(item.dataset_name)} · ${item.rows.toLocaleString()} rows · Project`, href: `/projects/${item.id}` })),
    ...(datasets.data ?? []).map((item: DatasetRecord) => ({ label: item.name || "Uploaded dataset", meta: `${item.rows.toLocaleString()} rows · ${item.dataset_hash.slice(0, 12)}…`, href: `/datasets/${item.dataset_hash}` })),
    ...(experiments.data ?? []).map((item: ExperimentRecord) => ({ label: item.id, meta: `${item.task} · ${item.status}`, href: `/experiments/${item.id}` })),
    ...(jobs.data ?? []).map((item: JobRecord) => ({ label: `${item.kind} · ${item.id.slice(0, 12)}…`, meta: item.status, href: `/jobs/${item.id}` })),
  ].filter((item) => !normalized || `${item.label} ${item.meta}`.toLowerCase().includes(normalized)).slice(0, 12);

  return <>
    <Button variant="secondary" className="workspace-search-trigger" aria-label="Search projects, datasets, experiments, and jobs" aria-keyshortcuts="Meta+K Control+K" onClick={() => setOpen(true)}><Search size={14} /><span>Search records…</span><kbd>⌘K</kbd></Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="workspace-search-dialog" aria-describedby="workspace-search-help">
        <DialogTitle className="workspace-search-title"><Search size={16} />Search Glassbox records</DialogTitle>
        <p id="workspace-search-help" className="workspace-search-help">Search recent projects, datasets, experiments, and jobs.</p>
        <Input autoFocus value={term} onChange={(event) => setTerm(event.target.value)} placeholder="Project, dataset, experiment ID, job type…" aria-label="Search recent Glassbox records" />
        <div className="workspace-search-results" aria-live="polite">
          {projects.isPending || datasets.isPending || experiments.isPending || jobs.isPending ? <p>Loading recent records…</p> : projects.error || datasets.error || experiments.error || jobs.error ? <p role="alert">The service could not load records for search. Close this dialog and try again.</p> : matches.length ? matches.map((item) => <Link key={`${item.href}-${item.label}`} to={item.href} onClick={() => setOpen(false)}><span><strong>{item.label}</strong><small>{item.meta}</small></span><span aria-hidden="true">↗</span></Link>) : <p>No matching records in the recent service results.</p>}
        </div>
      </DialogContent>
    </Dialog>
  </>;
}

export function Checkbox({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input type="checkbox" className={cn("checkbox size-4 rounded border-input accent-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2", className)} {...props} />;
}

export const Input = React.forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...props }, ref) {
  return <input ref={ref} className={cn("field-control", className)} {...props} />;
});

export const Select = React.forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function Select({ className, ...props }, ref) {
  return <select ref={ref} className={cn("field-control", className)} {...props} />;
});

export function FormLabel({ className, ...props }: LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn("form-label", className)} {...props} />;
}

export function SpinnerIcon() { return <LoaderCircle size={15} className="animate-spin" aria-hidden="true" />; }
