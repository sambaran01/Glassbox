import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "../lib/api";
import { AppShell, Loading, TooltipProvider } from "../components/ui";
import { DashboardPage, DatasetDetailPage, DatasetsPage, ExperimentDetailPage, ExperimentsPage, JobPage, JobsPage, NotFoundPage, PlanPage, PredictionsPage, UploadPage } from "../pages/pages";
import { Toaster } from "sonner";

const ProjectsPage = lazy(() => import("../pages/projects").then((module) => ({ default: module.ProjectsPage })));
const ProjectWorkspacePage = lazy(() => import("../pages/projects").then((module) => ({ default: module.ProjectWorkspacePage })));
const LeakageWorkspacePage = lazy(() => import("../pages/LeakageWorkspace").then((module) => ({ default: module.LeakageWorkspacePage })));
const ModelRegistryPage = lazy(() => import("../pages/projects").then((module) => ({ default: module.ModelRegistryPage })));
const ReportsPage = lazy(() => import("../pages/projects").then((module) => ({ default: module.ReportsPage })));
const SettingsPage = lazy(() => import("../pages/projects").then((module) => ({ default: module.SettingsPage })));
const DocumentationPage = lazy(() => import("../pages/projects").then((module) => ({ default: module.DocumentationPage })));
const LandingPage = lazy(() => import("../pages/LandingPage"));

function LazyRoute({ children }: { children: ReactNode }) {
  return <Suspense fallback={<Loading label="Loading workspace view…" />}>{children}</Suspense>;
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 3_000,
        retry: (failures, error) => error instanceof ApiError && (error.status === 0 || error.status === 503) && failures < 1,
        refetchOnWindowFocus: true,
      },
      mutations: { retry: false },
    },
  });
}

export function App() {
  const [queryClient] = useState(createQueryClient);
  const [dark, setDark] = useState(() => typeof window !== "undefined" && (window.localStorage.getItem("glassbox-theme") ?? "dark") === "dark");
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    window.localStorage.setItem("glassbox-theme", dark ? "dark" : "light");
  }, [dark]);
  return (
    <TooltipProvider>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <a className="skip-link" href="#main-content">Skip to content</a>
          <Routes>
            <Route path="/" element={<LazyRoute><LandingPage /></LazyRoute>} />
            <Route path="welcome" element={<LazyRoute><LandingPage /></LazyRoute>} />
            <Route element={<AppShell dark={dark} onToggleTheme={() => setDark((value) => !value)} />}>
              <Route path="workspace" element={<DashboardPage />} />
              <Route path="projects" element={<LazyRoute><ProjectsPage /></LazyRoute>} />
              <Route path="projects/:projectId" element={<LazyRoute><ProjectWorkspacePage /></LazyRoute>} />
              <Route path="projects/:projectId/leakage" element={<LazyRoute><LeakageWorkspacePage /></LazyRoute>} />
              <Route path="models" element={<LazyRoute><ModelRegistryPage /></LazyRoute>} />
              <Route path="reports" element={<LazyRoute><ReportsPage /></LazyRoute>} />
              <Route path="settings" element={<LazyRoute><SettingsPage dark={dark} onToggleTheme={() => setDark((value) => !value)} /></LazyRoute>} />
              <Route path="documentation" element={<LazyRoute><DocumentationPage /></LazyRoute>} />
              <Route path="datasets" element={<DatasetsPage />} />
              <Route path="datasets/upload" element={<UploadPage />} />
              <Route path="datasets/:datasetId" element={<DatasetDetailPage />} />
              <Route path="experiments" element={<ExperimentsPage />} />
              <Route path="experiments/:experimentId" element={<ExperimentDetailPage />} />
              <Route path="plans/:planJobId" element={<PlanPage />} />
              <Route path="jobs" element={<JobsPage />} />
              <Route path="jobs/:jobId" element={<JobPage />} />
              <Route path="predictions" element={<PredictionsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
          <Toaster position="top-right" richColors closeButton theme={dark ? "dark" : "light"} />
        </BrowserRouter>
      </QueryClientProvider>
    </TooltipProvider>
  );
}
