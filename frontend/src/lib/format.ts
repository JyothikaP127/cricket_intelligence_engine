/**
 * Display helpers. No statistic is calculated here: values come from the API and are only
 * formatted. `null`/`undefined` (unavailable) always render as an em dash, never as 0.
 */
import type { ApiFormat, BattingRow } from "../api/endpoints";

export const UNAVAILABLE = "—";

export const FORMAT_LABELS: Record<string, string> = {
  test: "Test",
  odi: "ODI",
  t20i: "T20I",
  all: "All formats (combined)",
};

export const FORMATS: ApiFormat[] = ["test", "odi", "t20i"];

export function formatLabel(format: string | null | undefined): string {
  return format ? (FORMAT_LABELS[format] ?? format.toUpperCase()) : UNAVAILABLE;
}

/** A number with fixed decimals, or "—" when unavailable. Integers stay integers. */
export function num(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return UNAVAILABLE;
  return value.toFixed(decimals);
}

export function int(value: number | null | undefined): string {
  if (value === null || value === undefined) return UNAVAILABLE;
  return value.toLocaleString("en-GB");
}

export function text(value: string | null | undefined): string {
  return value === null || value === undefined || value === "" ? UNAVAILABLE : value;
}

export function date(value: string | null | undefined): string {
  if (!value) return UNAVAILABLE;
  const d = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(d.getTime())
    ? value
    : d.toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      });
}

export function dateRange(from: string | null | undefined, to: string | null | undefined): string {
  if (!from && !to) return UNAVAILABLE;
  if (from === to) return date(from);
  return `${date(from)} – ${date(to)}`;
}

/** "45*" for a not-out highest score; "—" when there is none. */
export function highestScore(runs: number | null | undefined, notOut: boolean | null | undefined) {
  if (runs === null || runs === undefined) return UNAVAILABLE;
  return `${runs}${notOut ? "*" : ""}`;
}

/** Best bowling as "5/23"; "—" when the player has not bowled. */
export function figures(wickets: number | null | undefined, runs: number | null | undefined) {
  if (wickets === null || wickets === undefined || runs === null || runs === undefined) {
    return UNAVAILABLE;
  }
  return `${wickets}/${runs}`;
}

export function percent(value: number | null | undefined): string {
  const v = num(value, 1);
  return v === UNAVAILABLE ? v : `${v}%`;
}

const DISMISSAL_PREFIX: Record<string, string> = {
  bowled: "b",
  lbw: "lbw b",
  "hit wicket": "hit wicket b",
};

/** Scorecard dismissal text in conventional notation (presentation only). */
export function dismissalText(
  row: Pick<BattingRow, "not_out" | "dismissal_kind" | "bowler" | "fielders">,
) {
  const kind = row.dismissal_kind;
  if (!kind) return "not out";
  const bowler = row.bowler?.name;
  const fielders = row.fielders.map((f) => f?.name ?? "sub").join("/");
  switch (kind) {
    case "caught":
      return `c ${fielders || "?"} b ${bowler ?? "?"}`;
    case "caught and bowled":
      return `c & b ${bowler ?? "?"}`;
    case "stumped":
      return `st ${fielders || "?"} b ${bowler ?? "?"}`;
    case "run out":
      return fielders ? `run out (${fielders})` : "run out";
    default:
      if (DISMISSAL_PREFIX[kind]) return `${DISMISSAL_PREFIX[kind]} ${bowler ?? "?"}`;
      return kind; // e.g. retired hurt, retired out, timed out, obstructing the field
  }
}
