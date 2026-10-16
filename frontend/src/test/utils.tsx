/**
 * Test helpers. API responses here are hand-written MOCKS used only by frontend unit tests;
 * the application itself always calls the real backend.
 */
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";

export interface MockResponse {
  status?: number;
  body: unknown;
  delayMs?: number;
}

export interface RequestInfoLite {
  method: string;
  headers: Record<string, string>;
  body: unknown;
}
export type Handler = (url: URL, request: RequestInfoLite) => MockResponse | undefined;

/**
 * Stub `fetch`; returns the requested URLs (parsed). Unhandled paths fail the test.
 * Session endpoints (/auth/session, /auth/refresh) default to 401 (anonymous visitor) unless the
 * handler answers them; they are recorded in `authCalls`, not `calls`.
 */
export function mockApi(handler: Handler) {
  const calls: URL[] = [];
  const authCalls: { url: URL; method: string; headers: Record<string, string>; body: unknown }[] =
    [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const method = init?.method ?? "GET";
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const isAuth =
      url.pathname.startsWith("/api/v1/auth/") || url.pathname.startsWith("/api/v1/me/");
    if (isAuth) authCalls.push({ url, method, headers, body });
    else calls.push(url);
    let res = handler(url, { method, headers, body });
    if (
      !res &&
      (url.pathname === "/api/v1/auth/session" || url.pathname === "/api/v1/auth/refresh")
    ) {
      res = {
        status: 401,
        body: { error: { code: "not_authenticated", message: "Please log in." } },
      };
    }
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
    if (res.status === 204) return new Response(null, { status: 204 });
    return new Response(JSON.stringify(res.body), {
      status: res.status ?? 200,
      headers: { "Content-Type": "application/json", "X-Request-ID": "test-request" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, authCalls, fetchMock };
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
      <AuthProvider>
        <Routes>
          <Route path={routePath} element={element} />
          <Route path="*" element={<p>other page</p>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

export function errorBody(code: string, message: string) {
  return { error: { code, message, request_id: "req-123" } };
}
