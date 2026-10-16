/**
 * Test helpers. API responses here are hand-written MOCKS used only by frontend unit tests;
 * the application itself always calls the real backend.
 */
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

export interface MockResponse {
  status?: number;
  body: unknown;
  delayMs?: number;
}

export type Handler = (url: URL) => MockResponse | undefined;

/** Stub `fetch`; returns the list of requested URLs (parsed). Unhandled paths fail the test. */
export function mockApi(handler: Handler) {
  const calls: URL[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    calls.push(url);
    const res = handler(url);
    if (!res) throw new Error(`Unexpected request in test: ${url.pathname}${url.search}`);
    if (res.delayMs) {
      await new Promise<void>((resolve, reject) => {
        const timer = setTimeout(resolve, res.delayMs);
        init?.signal?.addEventListener("abort", () => {
          clearTimeout(timer);
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    }
    return new Response(JSON.stringify(res.body), {
      status: res.status ?? 200,
      headers: { "Content-Type": "application/json", "X-Request-ID": "test-request" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

export function networkDown() {
  const fetchMock = vi.fn(async () => {
    throw new TypeError("Failed to fetch");
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function renderAt(path: string, routePath: string, element: ReactElement) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={routePath} element={element} />
        <Route path="*" element={<p>other page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

export function errorBody(code: string, message: string) {
  return { error: { code, message, request_id: "req-123" } };
}
