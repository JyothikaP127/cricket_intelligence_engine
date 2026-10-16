/**
 * Filter state kept in the URL (so pages are shareable and the back button works) and validated
 * before any request is sent. Invalid combinations never reach the API.
 */
import type { ApiFormat, Phase, StatsFilters } from "../api/endpoints";
import { FORMATS } from "./format";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function isFormat(value: string | null): value is ApiFormat {
  return value !== null && (FORMATS as string[]).includes(value);
}

export function isPhase(value: string | null): value is Phase {
  return value === "powerplay" || value === "middle" || value === "death";
}

export function validDate(value: string | null): string | undefined {
  if (!value || !ISO_DATE.test(value)) return undefined;
  return Number.isNaN(new Date(`${value}T00:00:00Z`).getTime()) ? undefined : value;
}

export function positiveInt(
  value: string | null,
  max = Number.MAX_SAFE_INTEGER,
): number | undefined {
  if (!value || !/^\d+$/.test(value)) return undefined;
  const n = Number(value);
  return n >= 1 && n <= max ? n : undefined;
}

/** Returns an error message for an invalid date range, otherwise null. */
export function dateRangeError(from?: string, to?: string): string | null {
  if (from && to && to < from) return "The end date must not be earlier than the start date.";
  return null;
}

/** Read shared statistics filters from URL search parameters. */
export function readStatsFilters(params: URLSearchParams): StatsFilters {
  const format = params.get("format");
  return {
    format: isFormat(format) ? format : undefined,
    from: validDate(params.get("from")),
    to: validDate(params.get("to")),
    opponent: positiveInt(params.get("opponent")),
    venue: positiveInt(params.get("venue")),
    innings: positiveInt(params.get("innings"), 4),
  };
}

/** Update URL search parameters, dropping empty values (and resetting `page` by default). */
export function withParams(
  current: URLSearchParams,
  changes: Record<string, string | number | undefined | null>,
  { resetPage = true }: { resetPage?: boolean } = {},
): URLSearchParams {
  const next = new URLSearchParams(current);
  for (const [key, value] of Object.entries(changes)) {
    if (value === undefined || value === null || value === "") next.delete(key);
    else next.set(key, String(value));
  }
  if (resetPage && !("page" in changes)) next.delete("page");
  return next;
}

/** A stable cache/dependency key for a set of request parameters. */
export function keyOf(...parts: unknown[]): string {
  return JSON.stringify(parts);
}
