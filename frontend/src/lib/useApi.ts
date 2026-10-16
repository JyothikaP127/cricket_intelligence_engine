import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { isAbortError } from "../api/client";

export type ApiState<T> =
  | { status: "idle"; data: undefined; error: undefined }
  | { status: "loading"; data: T | undefined; error: undefined }
  | { status: "success"; data: T; error: undefined }
  | { status: "error"; data: T | undefined; error: unknown };

interface Settled<T> {
  key: string;
  attempt: number;
  data: T | undefined;
  error: unknown;
  ok: boolean;
}

/**
 * Run `fetcher` whenever `key` changes. A newer request aborts the previous one, and a response
 * that arrives after a newer request started is ignored, so stale results never overwrite fresh
 * ones. While a new request loads, the previous data stays available (`data`) so pages do not
 * flash empty. Pass `key = null` to skip the request. `retry()` re-runs the current request.
 */
export function useApi<T>(
  key: string | null,
  fetcher: (signal: AbortSignal) => Promise<T>,
): ApiState<T> & { retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const fetcherRef = useRef(fetcher);
  const latest = useRef(0);
  useLayoutEffect(() => {
    fetcherRef.current = fetcher;
  });

  useEffect(() => {
    if (key === null) return;
    const id = ++latest.current;
    const controller = new AbortController();
    fetcherRef
      .current(controller.signal)
      .then((data) => {
        if (id === latest.current) setSettled({ key, attempt, data, error: undefined, ok: true });
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || id !== latest.current) return;
        setSettled((prev) => ({ key, attempt, data: prev?.data, error, ok: false }));
      });
    return () => controller.abort();
  }, [key, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  if (key === null) return { status: "idle", data: undefined, error: undefined, retry };
  if (settled && settled.key === key && settled.attempt === attempt) {
    return settled.ok
      ? { status: "success", data: settled.data as T, error: undefined, retry }
      : { status: "error", data: settled.data, error: settled.error, retry };
  }
  return { status: "loading", data: settled?.data, error: undefined, retry };
}

/** `value` after it has stopped changing for `delayMs`. */
export function useDebouncedValue<T>(value: T, delayMs = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
