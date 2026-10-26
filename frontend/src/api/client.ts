/**
 * Central HTTP client for the backend API used by Cricket Atlas.
 *
 * - Base URL: `VITE_API_BASE_URL` (empty = same origin; the Vite dev/preview server proxies
 *   `/api` to FastAPI). Production builds point it at the deployed backend.
 * - Query parameters that are `undefined`, `null` or `""` are omitted: the API rejects unknown
 *   or repeated parameters, so only meaningful values are ever sent.
 * - Errors are parsed from the API envelope `{"error": {code, message, request_id}}` into
 *   `ApiError`. Network failures become `ApiError` with code `network_error`.
 */

export type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue>;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null = null,
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }

  /** The backend could not be reached (or answered with 502-504 / database unavailable). */
  get isUnavailable(): boolean {
    return (
      this.code === "network_error" ||
      this.code === "database_unavailable" ||
      this.code === "database_not_configured" ||
      [502, 503, 504].includes(this.status)
    );
  }
}

export function apiBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
  return configured.replace(/\/+$/, "");
}

export function buildUrl(path: string, params: QueryParams = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const query = search.toString();
  return `${apiBaseUrl()}/api/v1${path}${query ? `?${query}` : ""}`;
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; request_id?: string | null; details?: unknown };
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

async function parseError(response: Response): Promise<ApiError> {
  let envelope: ErrorEnvelope = {};
  try {
    envelope = (await response.json()) as ErrorEnvelope;
  } catch {
    // Non-JSON error page (e.g. a proxy error): fall back to the status text.
  }
  const err = envelope.error ?? {};
  return new ApiError(
    response.status,
    err.code ?? `http_${response.status}`,
    err.message ?? (response.statusText || "Request failed"),
    err.request_id ?? response.headers.get("x-request-id"),
    err.details,
  );
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

async function send<T>(
  method: Method,
  path: string,
  {
    params = {},
    body,
    signal,
  }: { params?: QueryParams; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  let response: Response;
  try {
    response = await fetch(buildUrl(path, params), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      // Session cookies are HttpOnly; the browser sends them, JavaScript never reads them.
      credentials: "include",
      signal,
    });
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(0, "network_error", "The statistics service could not be reached.");
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function apiGet<T>(
  path: string,
  params: QueryParams = {},
  signal?: AbortSignal,
): Promise<T> {
  return send<T>("GET", path, { params, signal });
}

// --- session handling --------------------------------------------------------------------------

let csrfToken: string | null = null;
let refreshInFlight: Promise<SessionPayload | null> | null = null;
const expiryListeners = new Set<() => void>();

export interface SessionPayload {
  user: { id: number; email: string; display_name: string | null; created_at: string };
  csrf_token: string;
}

/** The per-session CSRF token (kept in memory only; sent as X-CSRF-Token on writes). */
export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** Called when a request needed a session and refreshing it failed (session expired). */
export function onSessionExpired(listener: () => void): () => void {
  expiryListeners.add(listener);
  return () => expiryListeners.delete(listener);
}

/** Rotate the session using the refresh cookie. Concurrent callers share one request. */
export function refreshSession(): Promise<SessionPayload | null> {
  refreshInFlight ??= send<SessionPayload>("POST", "/auth/refresh")
    .then((payload) => {
      setCsrfToken(payload.csrf_token);
      return payload;
    })
    .catch(() => {
      setCsrfToken(null);
      return null;
    })
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

/**
 * A request that needs a session. On 401 the session is refreshed once and the request
 * retried; if that fails, session-expiry listeners are notified and the error is rethrown.
 */
export async function authRequest<T>(
  method: Method,
  path: string,
  options: { params?: QueryParams; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  try {
    return await send<T>(method, path, options);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    const refreshed = await refreshSession();
    if (!refreshed) {
      expiryListeners.forEach((listener) => listener());
      throw error;
    }
    return send<T>(method, path, options);
  }
}

/** Requests that create or end sessions (no automatic refresh). */
export function sessionRequest<T>(method: Method, path: string, body?: unknown): Promise<T> {
  return send<T>(method, path, { body });
}
