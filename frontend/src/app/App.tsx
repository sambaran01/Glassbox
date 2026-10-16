import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "../lib/api";
import { AppShell, TooltipProvider } from "../components/ui";
import { DashboardPage, DatasetDetailPage, DatasetsPage, ExperimentDetailPage, ExperimentsPage, JobPage, JobsPage, NotFoundPage, PlanPage, PredictionsPage, UploadPage } from "../pages/pages";
import { Toaster } from "sonner";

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
            <Route element={<AppShell dark={dark} onToggleTheme={() => setDark((value) => !value)} />}>
              <Route index element={<DashboardPage />} />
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
