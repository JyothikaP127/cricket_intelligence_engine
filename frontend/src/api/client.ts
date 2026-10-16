/**
 * Central HTTP client for the Cricket Intelligence API.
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

export async function apiGet<T>(
  path: string,
  params: QueryParams = {},
  signal?: AbortSignal,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path, params), {
      headers: { Accept: "application/json" },
      signal,
    });
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(0, "network_error", "The statistics service could not be reached.");
  }
  if (response.ok) return (await response.json()) as T;

  let envelope: ErrorEnvelope = {};
  try {
    envelope = (await response.json()) as ErrorEnvelope;
  } catch {
    // Non-JSON error page (e.g. a proxy error): fall back to the status text.
  }
  const err = envelope.error ?? {};
  throw new ApiError(
    response.status,
    err.code ?? `http_${response.status}`,
    err.message ?? (response.statusText || "Request failed"),
    err.request_id ?? response.headers.get("x-request-id"),
    err.details,
  );
}
