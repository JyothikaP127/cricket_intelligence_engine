import type { ReactNode } from "react";
import { Link } from "react-router";

import { ApiError } from "../api/client";
import type { Pagination as PaginationMeta } from "../api/endpoints";
import { UNAVAILABLE } from "../lib/format";

export interface Crumb {
  label: string;
  to?: string;
}

export function PageHeader({
  title,
  subtitle,
  crumbs,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  crumbs?: Crumb[];
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6">
      {crumbs && crumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="mb-2 text-sm text-slate-600">
          <ol className="flex flex-wrap items-center gap-1">
            {crumbs.map((c, i) => (
              <li key={`${c.label}-${i}`} className="flex items-center gap-1">
                {i > 0 && <span aria-hidden="true">/</span>}
                {c.to ? (
                  <Link className="underline-offset-2 hover:underline" to={c.to}>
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
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">{title}</h1>
          {subtitle && <p className="mt-1 text-slate-600">{subtitle}</p>}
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
      className={`rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5 ${className}`}
    >
      {title && <Heading className="mb-3 text-lg font-semibold text-slate-900">{title}</Heading>}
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
      ? "border-amber-300 bg-amber-50 text-amber-900"
      : "border-pitch-100 bg-pitch-50 text-pitch-900";
  return (
    <div className={`rounded-lg border px-4 py-3 text-sm ${styles}`} role="note">
      {title && <p className="font-semibold">{title}</p>}
      <div className={title ? "mt-1" : ""}>{children}</div>
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-slate-200 ${className}`} />;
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
      className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900"
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1">{detail}</p>
      {requestId && <p className="mt-1 text-xs text-red-800">Request ID: {requestId}</p>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-md bg-red-700 px-3 py-1.5 font-medium text-white hover:bg-red-800"
        >
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-white p-6 text-center text-slate-600">
      <p className="font-medium text-slate-800">{title}</p>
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
        className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium disabled:cursor-not-allowed disabled:opacity-50"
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
        className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium disabled:cursor-not-allowed disabled:opacity-50"
        onClick={() => onPage(meta.page + 1)}
        disabled={!meta.has_next}
      >
        Next →
      </button>
    </nav>
  );
}

export function StatTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  const unavailable = value === UNAVAILABLE;
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-600">{label}</dt>
      <dd
        className={`mt-0.5 text-xl font-semibold ${unavailable ? "text-slate-500" : "text-slate-900"}`}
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
    <span className="inline-flex items-center rounded-full bg-pitch-100 px-2 py-0.5 text-xs font-medium text-pitch-900">
      {children}
    </span>
  );
}

export const buttonClass =
  "inline-flex items-center justify-center rounded-md bg-pitch-700 px-4 py-2 font-medium text-white shadow-sm hover:bg-pitch-800 disabled:cursor-not-allowed disabled:opacity-50";
export const secondaryButtonClass =
  "inline-flex items-center justify-center rounded-md border border-slate-300 bg-white px-4 py-2 font-medium text-slate-800 hover:bg-slate-50";
export const inputClass =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-slate-900 shadow-sm focus:border-pitch-700";
export const labelClass = "mb-1 block text-sm font-medium text-slate-700";
