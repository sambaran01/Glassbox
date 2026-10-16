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
