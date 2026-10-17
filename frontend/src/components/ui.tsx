import type { ReactNode } from "react";
import { Link } from "react-router";

import { ApiError } from "../api/client";
import type { Pagination as PaginationMeta } from "../api/endpoints";
import { UNAVAILABLE, formatLabel } from "../lib/format";
import { TILE_ACCENTS, formatTheme } from "../lib/theme";

export interface Crumb {
  label: string;
  to?: string;
}

export function PageHeader({
  title,
  subtitle,
  crumbs,
  actions,
  media,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  crumbs?: Crumb[];
  actions?: ReactNode;
  /** Optional image (e.g. a player photo) shown beside the title. */
  media?: ReactNode;
}) {
  return (
    <header className="mb-6">
      {crumbs && crumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="mb-3 text-sm text-slate-600">
          <ol className="flex flex-wrap items-center gap-1">
            {crumbs.map((c, i) => (
              <li key={`${c.label}-${i}`} className="flex items-center gap-1">
                {i > 0 && <span aria-hidden="true">/</span>}
                {c.to ? (
                  <Link
                    className="font-medium text-pitch-800 underline-offset-2 hover:underline"
                    to={c.to}
                  >
                    {c.label}
                  </Link>
                ) : (
                  <span aria-current="page">{c.label}</span>
                )}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-center gap-5">
          {media}
          <div>
            <h1 className="text-3xl font-extrabold tracking-tight text-pitch-950 sm:text-4xl">
              {title}
            </h1>
            <div
              aria-hidden="true"
              className="mt-2 h-1.5 w-16 rounded-full bg-gradient-to-r from-pitch-500 via-sun-400 to-ball-500"
            />
            {subtitle && <div className="mt-2 max-w-3xl text-slate-600">{subtitle}</div>}
          </div>
        </div>
        {actions}
      </div>
    </header>
  );
}

export function Card({
  title,
  children,
  className = "",
  headingLevel = 2,
}: {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <section
      className={`rounded-2xl bg-white/90 p-4 shadow-sm ring-1 shadow-pitch-950/5 ring-slate-200/80 sm:p-6 ${className}`}
    >
      {title && <Heading className="mb-4 text-xl font-bold text-pitch-950">{title}</Heading>}
      {children}
    </section>
  );
}

export function Notice({
  children,
  tone = "info",
  title,
}: {
  children: ReactNode;
  tone?: "info" | "warning";
  title?: string;
}) {
  const styles =
    tone === "warning"
      ? "border-sun-300 bg-sun-50 text-sun-900"
      : "border-pitch-200 bg-pitch-50 text-pitch-900";
  return (
    <div className={`rounded-xl border border-l-4 px-4 py-3 text-sm ${styles}`} role="note">
      {title && <p className="font-semibold">{title}</p>}
      <div className={title ? "mt-1" : ""}>{children}</div>
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded-lg bg-gradient-to-r from-slate-200 via-slate-100 to-slate-200 ${className}`}
    />
  );
}

export function Loading({ label = "Loading…", rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className="space-y-3 py-2">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className={`h-4 ${i % 2 ? "w-2/3" : "w-full"}`} />
      ))}
    </div>
  );
}

export function errorMessage(error: unknown): {
  title: string;
  detail: string;
  requestId?: string;
} {
  if (error instanceof ApiError) {
    if (error.isUnavailable) {
      return {
        title: "The statistics service is unavailable",
        detail:
          "The API or its database could not be reached. Check that the backend is running, then try again.",
        requestId: error.requestId ?? undefined,
      };
    }
    if (error.status === 404) {
      return { title: "Not found", detail: error.message, requestId: error.requestId ?? undefined };
    }
    if (error.status === 422) {
      return {
        title: "Invalid request",
        detail: error.message,
        requestId: error.requestId ?? undefined,
      };
    }
    return {
      title: "Something went wrong",
      detail: error.message,
      requestId: error.requestId ?? undefined,
    };
  }
  return { title: "Something went wrong", detail: "An unexpected error occurred." };
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { title, detail, requestId } = errorMessage(error);
  return (
    <div
      role="alert"
      className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900"
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1">{detail}</p>
      {requestId && <p className="mt-1 text-xs text-red-800">Request ID: {requestId}</p>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-full bg-red-700 px-4 py-1.5 font-semibold text-white hover:bg-red-800"
        >
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border-2 border-dashed border-pitch-200 bg-white/80 p-8 text-center text-slate-600">
      <p className="font-display text-lg font-bold text-pitch-950">{title}</p>
      {children && <div className="mt-1 text-sm">{children}</div>}
    </div>
  );
}

export function Pagination({
  meta,
  onPage,
  label = "Pagination",
}: {
  meta: PaginationMeta;
  onPage: (page: number) => void;
  label?: string;
}) {
  if (meta.total_pages <= 1) return null;
  return (
    <nav aria-label={label} className="mt-4 flex items-center justify-between gap-2 text-sm">
      <button
        type="button"
        className="rounded-full border border-slate-300 bg-white px-4 py-1.5 font-semibold text-pitch-900 shadow-sm hover:border-pitch-400 hover:bg-pitch-50 disabled:cursor-not-allowed disabled:opacity-50"
        onClick={() => onPage(meta.page - 1)}
        disabled={meta.page <= 1}
      >
        ← Previous
      </button>
      <span className="text-slate-600">
        Page {meta.page} of {meta.total_pages} · {meta.total.toLocaleString("en-GB")} results
      </span>
      <button
        type="button"
        className="rounded-full border border-slate-300 bg-white px-4 py-1.5 font-semibold text-pitch-900 shadow-sm hover:border-pitch-400 hover:bg-pitch-50 disabled:cursor-not-allowed disabled:opacity-50"
        onClick={() => onPage(meta.page + 1)}
        disabled={!meta.has_next}
      >
        Next →
      </button>
    </nav>
  );
}

export function StatTile({
  label,
  value,
  hint,
  accent,
}: {
  label: string;
  value: string;
  hint?: string;
  /** Index into the accent palette (decorative top bar); defaults to one derived from the label. */
  accent?: number;
}) {
  const unavailable = value === UNAVAILABLE;
  const index = accent ?? [...label].reduce((h, c) => h + c.charCodeAt(0), 0);
  return (
    <div
      className={`relative overflow-hidden rounded-xl bg-white px-3 pt-3.5 pb-2.5 shadow-sm ring-1 ring-slate-200/80 before:absolute before:inset-x-0 before:top-0 before:h-1 before:bg-gradient-to-r ${TILE_ACCENTS[index % TILE_ACCENTS.length]}`}
    >
      <dt className="text-xs font-semibold tracking-wide text-slate-600 uppercase">{label}</dt>
      <dd
        className={`mt-0.5 font-display text-2xl font-bold ${unavailable ? "text-slate-500" : "text-pitch-950"}`}
        title={unavailable ? "Not available for this selection" : undefined}
      >
        {value}
        {unavailable && <span className="sr-only"> (not available)</span>}
      </dd>
      {hint && <p className="text-xs text-slate-600">{hint}</p>}
    </div>
  );
}

export function Badge({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-full bg-pitch-100 px-2.5 py-0.5 text-xs font-semibold text-pitch-900 ring-1 ring-pitch-200">
      {children}
    </span>
  );
}

/** A format name in that format's colour (the text always names the format). */
export function FormatChip({ format, className = "" }: { format: string; className?: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-bold ring-1 ${formatTheme(format).chip} ${className}`}
    >
      {formatLabel(format)}
    </span>
  );
}

export const buttonClass =
  "inline-flex items-center justify-center rounded-full bg-gradient-to-r from-pitch-700 to-pitch-800 px-5 py-2 font-semibold text-white shadow-md shadow-pitch-900/20 transition hover:from-pitch-800 hover:to-pitch-900 hover:shadow-lg disabled:cursor-not-allowed disabled:opacity-50";
export const secondaryButtonClass =
  "inline-flex items-center justify-center rounded-full border border-pitch-200 bg-white px-5 py-2 font-semibold text-pitch-900 shadow-sm transition hover:border-pitch-400 hover:bg-pitch-50";
export const inputClass =
  "w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-slate-900 shadow-sm transition placeholder:text-slate-500 hover:border-pitch-400 focus:border-pitch-600";
export const labelClass = "mb-1 block text-sm font-semibold text-slate-700";
