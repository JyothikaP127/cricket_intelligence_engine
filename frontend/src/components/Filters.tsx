import type { ApiFormat, Coverage } from "../api/endpoints";
import { FORMATS, formatLabel } from "../lib/format";
import { inputClass, labelClass } from "./ui";

export function FormatSelect({
  value,
  onChange,
  allowAny = false,
  anyLabel = "All international formats",
  allowCombined = false,
  options = FORMATS,
  id = "format",
}: {
  value: ApiFormat | "any" | "combined";
  onChange: (value: ApiFormat | "any" | "combined") => void;
  allowAny?: boolean;
  anyLabel?: string;
  allowCombined?: boolean;
  options?: ApiFormat[];
  id?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className={labelClass}>
        Format
      </label>
      <select
        id={id}
        className={inputClass}
        value={value}
        onChange={(e) => onChange(e.target.value as ApiFormat | "any" | "combined")}
      >
        {allowAny && <option value="any">{anyLabel}</option>}
        {options.map((f) => (
          <option key={f} value={f}>
            {formatLabel(f)}
          </option>
        ))}
        {allowCombined && (
          <option value="combined">All international formats combined (IPL excluded)</option>
        )}
      </select>
    </div>
  );
}

export interface DateBounds {
  min?: string;
  max?: string;
}

/** Date-picker bounds from API coverage: one format's imported range, or all formats'. */
export function coverageBounds(
  coverage: Coverage | undefined,
  format?: string,
): DateBounds | undefined {
  const rows = (coverage?.dataset ?? []).filter((d) => !format || d.format === format);
  const firsts = rows.map((d) => d.first_match_date).filter((d): d is string => Boolean(d));
  const lasts = rows.map((d) => d.last_match_date).filter((d): d is string => Boolean(d));
  if (!firsts.length) return undefined;
  return { min: firsts.sort()[0], max: lasts.sort()[lasts.length - 1] };
}

export function DateRangeFields({
  from,
  to,
  onChange,
  error,
  idPrefix = "date",
  bounds,
}: {
  from?: string;
  to?: string;
  /** Earliest and latest imported match dates (lets the date picker reach historical dates). */
  bounds?: DateBounds;
  onChange: (range: { from?: string; to?: string }) => void;
  error?: string | null;
  idPrefix?: string;
}) {
  return (
    <fieldset className="contents">
      <legend className="sr-only">Match start date range</legend>
      <div>
        <label htmlFor={`${idPrefix}-from`} className={labelClass}>
          From (match start)
        </label>
        <input
          id={`${idPrefix}-from`}
          type="date"
          className={inputClass}
          value={from ?? ""}
          min={bounds?.min}
          max={bounds?.max}
          onChange={(e) => onChange({ from: e.target.value || undefined, to })}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${idPrefix}-error` : undefined}
        />
      </div>
      <div>
        <label htmlFor={`${idPrefix}-to`} className={labelClass}>
          To
        </label>
        <input
          id={`${idPrefix}-to`}
          type="date"
          className={inputClass}
          value={to ?? ""}
          min={bounds?.min}
          max={bounds?.max}
          onChange={(e) => onChange({ from, to: e.target.value || undefined })}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${idPrefix}-error` : undefined}
        />
      </div>
      {error && (
        <p id={`${idPrefix}-error`} role="alert" className="col-span-full text-sm text-red-800">
          {error}
        </p>
      )}
    </fieldset>
  );
}
