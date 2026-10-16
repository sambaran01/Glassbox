import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "../lib/api";
import { AppShell } from "../components/ui";
import { DashboardPage, DatasetDetailPage, DatasetsPage, ExperimentDetailPage, ExperimentsPage, JobPage, JobsPage, NotFoundPage, PlanPage, PredictionsPage, UploadPage } from "../pages/pages";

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
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <Routes>
          <Route element={<AppShell />}>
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
      </BrowserRouter>
    </QueryClientProvider>
  );
}
