import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, eventStreamUrl, type JobRecord, type ProgressSnapshot } from "../lib/api";

interface JobEvent {
  schema_version: number;
  job: JobRecord;
  progress: ProgressSnapshot | null;
}

const TERMINAL = new Set<JobRecord["status"]>(["SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"]);

export function useJob(jobId: string | undefined) {
  const queryClient = useQueryClient();
  const [streamConnected, setStreamConnected] = useState(false);
  const query = useQuery({
    queryKey: ["job", jobId],
    queryFn: ({ signal }) => api.job(jobId!, signal),
    enabled: Boolean(jobId),
    refetchInterval: (current) => {
      const job = current.state.data;
      return !job || (!streamConnected && !TERMINAL.has(job.status)) ? 4_000 : false;
    },
  });
  const terminal = query.data ? TERMINAL.has(query.data.status) : false;

  useEffect(() => {
    if (!jobId || terminal) {
      setStreamConnected(false);
      return;
    }
    const stream = new EventSource(eventStreamUrl(jobId));
    const receive = (event: Event) => {
      const message = event as MessageEvent<string>;
      try {
        const snapshot = JSON.parse(message.data) as JobEvent;
        if (snapshot.schema_version !== 1 || snapshot.job.id !== jobId) return;
        queryClient.setQueryData<JobRecord>(["job", jobId], snapshot.job);
        setStreamConnected(true);
      } catch {
        setStreamConnected(false);
      }
    };
    const open = () => setStreamConnected(true);
    const failed = () => setStreamConnected(false);
    stream.addEventListener("open", open);
    for (const eventName of ["snapshot", "succeeded", "failed", "cancelled", "timed_out"]) {
      stream.addEventListener(eventName, receive);
    }
    stream.addEventListener("error", failed);
    return () => {
      stream.close();
      setStreamConnected(false);
    };
  }, [jobId, terminal, queryClient]);

  return { ...query, streamConnected };
}
