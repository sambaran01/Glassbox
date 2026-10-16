import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("job result request deadline", () => {
  it("times out while reading the result body and exposes a retryable error", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve({
        ok: true,
        json: () =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener(
              "abort",
              () => reject(new DOMException("Aborted", "AbortError")),
              { once: true },
            );
          }),
      } as Response),
    );
    vi.stubGlobal("fetch", fetchMock);

    const pending = api.jobResult("finished-job").then(
      () => null,
      (error: unknown) => error,
    );
    await vi.advanceTimersByTimeAsync(30_000);

    const rejection = await pending;
    expect(rejection).toBeInstanceOf(ApiError);
    expect(rejection).toMatchObject({
      code: "request_timeout",
      status: 0,
      message: "The job result request timed out after 30 seconds.",
    });
  });
});

describe("safe JSON artifact preview", () => {
  it("fetches JSON only through an encoded job and fixed artifact identity", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response('{"validation":{"r2":0.81}}', {
        headers: { "Content-Type": "application/json; charset=utf-8" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(api.artifactJson("job/one", "metrics")).resolves.toEqual({ validation: { r2: 0.81 } });
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/jobs/job%2Fone/artifacts/metrics", {
      headers: { Accept: "application/json" },
      signal: undefined,
    });
  });

  it("rejects non-JSON and over-limit artifact previews clearly", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response("not json", { headers: { "Content-Type": "text/plain" } }))
      .mockResolvedValueOnce(new Response("{}", { headers: { "Content-Type": "application/json", "Content-Length": "1048577" } }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(api.artifactJson("job-one", "configuration")).rejects.toMatchObject({ code: "artifact_type_mismatch", status: 415 });
    await expect(api.artifactJson("job-one", "configuration")).rejects.toMatchObject({ code: "artifact_preview_too_large", status: 413 });
  });

  it("reports malformed persisted JSON as an artifact error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{", { headers: { "Content-Type": "application/json" } })));

    await expect(api.artifactJson("job-one", "decision-ledger")).rejects.toMatchObject({ code: "invalid_artifact_json", status: 422 });
  });
});
