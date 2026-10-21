import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type JobRecord, type JsonValue } from "../lib/api";
import { ImprovementAdvisor } from "./ImprovementAdvisor";

const experimentId = "EXP-2026-00001";
const trainingId = "a".repeat(32);
const adviceId = "b".repeat(32);

const training: JobRecord = {
  id: trainingId,
  kind: "training",
  status: "SUCCEEDED",
  created_at: "2026-10-21T09:00:00Z",
  updated_at: "2026-10-21T09:01:00Z",
  attempts: 1,
  progress: null,
  failure_reason: null,
  cancel_requested: false,
};

const advice: JobRecord = { ...training, id: adviceId, kind: "improvement_advice" };

function renderAdvisor() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}><ImprovementAdvisor experimentId={experimentId} trainingJobs={[training]} /></QueryClientProvider></MemoryRouter>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ImprovementAdvisor", () => {
  it("renders a persisted insufficient-evidence report without fabricated recommendations", async () => {
    vi.spyOn(api, "failureAnalysisJobs").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "improvementAdviceJobs").mockResolvedValue({ items: [advice], total: 1 });
    vi.spyOn(api, "job").mockResolvedValue(advice);
    vi.spyOn(api, "result").mockResolvedValue({
      job_id: adviceId,
      artifact: {
        status: "INSUFFICIENT_EVIDENCE",
        reason_codes: ["NO_RULE_THRESHOLD_MET"],
        recommendations: [],
        evidence_identity: { training_job_id: trainingId },
        report_sha256: "c".repeat(64),
        limitations: ["No training was started."],
      } as unknown as JsonValue,
    });

    renderAdvisor();

    expect(await screen.findByText("INSUFFICIENT_EVIDENCE")).toBeInTheDocument();
    expect(screen.getByText("No recommendation met its evidence rule")).toBeInTheDocument();
    expect(screen.getByText(/Report SHA-256/)).toHaveTextContent("c".repeat(64));
    await waitFor(() => expect(api.result).toHaveBeenCalledWith("improvement-advice", adviceId, expect.anything()));
  });
});
