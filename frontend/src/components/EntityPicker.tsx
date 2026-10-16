import { useId, useState } from "react";

import { useApi, useDebouncedValue } from "../lib/useApi";
import { errorMessage, inputClass, labelClass } from "./ui";

export interface PickerOption {
  id: string;
  label: string;
  detail?: string;
}

/**
 * Accessible async search combobox (WAI-ARIA combobox + listbox pattern). Typing searches after
 * a short debounce; stale requests are aborted. Arrow keys move, Enter selects, Escape closes.
 */
export default function EntityPicker({
  label,
  placeholder,
  search,
  value,
  onChange,
  minChars = 2,
  disabledIds = [],
  hint,
}: {
  label: string;
  placeholder?: string;
  search: (q: string, signal: AbortSignal) => Promise<PickerOption[]>;
  value: PickerOption | null;
  onChange: (option: PickerOption | null) => void;
  minChars?: number;
  disabledIds?: string[];
  hint?: string;
}) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const debounced = useDebouncedValue(query.trim(), 250);
  const enabled = open && debounced.length >= minChars;
  const results = useApi(enabled ? `pick:${debounced}` : null, (signal) =>
    search(debounced, signal),
  );
  const options = (results.data ?? []).filter((o) => !disabledIds.includes(o.id));

  function choose(option: PickerOption) {
    onChange(option);
    setQuery("");
    setOpen(false);
  }

  if (value) {
    return (
      <div>
        <span className={labelClass} id={`${id}-label`}>
          {label}
        </span>
        <div
          className="flex items-center justify-between gap-2 rounded-md border border-pitch-600 bg-pitch-50 px-3 py-2"
          aria-labelledby={`${id}-label`}
        >
          <span>
            <span className="font-medium text-slate-900">{value.label}</span>
            {value.detail && <span className="ml-2 text-sm text-slate-600">{value.detail}</span>}
          </span>
          <button
            type="button"
            className="rounded px-2 py-0.5 text-sm text-pitch-800 underline"
            onClick={() => onChange(null)}
            aria-label={`Clear ${label}`}
          >
            Change
          </button>
        </div>
      </div>
    );
  }

  const listId = `${id}-list`;
  const showList = open && debounced.length >= minChars;
  return (
    <div className="relative">
      <label htmlFor={`${id}-input`} className={labelClass}>
        {label}
      </label>
      <input
        id={`${id}-input`}
        type="search"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && options[active] ? `${id}-opt-${active}` : undefined}
        autoComplete="off"
        className={inputClass}
        placeholder={placeholder}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
          setActive(0);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(a + 1, Math.max(options.length - 1, 0)));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter" && options[active]) {
            e.preventDefault();
            choose(options[active]);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
      />
      {hint && <p className="mt-1 text-xs text-slate-600">{hint}</p>}
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label={`${label} suggestions`}
          className="absolute z-20 mt-1 max-h-72 w-full overflow-auto rounded-md border border-slate-200 bg-white py-1 shadow-lg"
        >
          {results.status === "loading" && (
            <li className="px-3 py-2 text-sm text-slate-600" aria-live="polite">
              Searching…
            </li>
          )}
          {results.status === "error" && (
            <li className="px-3 py-2 text-sm text-red-800" role="alert">
              {errorMessage(results.error).title}
            </li>
          )}
          {results.status === "success" && options.length === 0 && (
            <li className="px-3 py-2 text-sm text-slate-600">No matches</li>
          )}
          {results.status !== "loading" &&
            options.map((option, i) => (
              <li
                key={option.id}
                id={`${id}-opt-${i}`}
                role="option"
                aria-selected={i === active}
                className={`cursor-pointer px-3 py-2 text-sm ${i === active ? "bg-pitch-100" : ""}`}
                onMouseDown={(e) => {
                  e.preventDefault();
                  choose(option);
                }}
                onMouseEnter={() => setActive(i)}
              >
                <span className="font-medium text-slate-900">{option.label}</span>
                {option.detail && <span className="ml-2 text-slate-600">{option.detail}</span>}
              </li>
            ))}
        </ul>
      )}
    </div>
  );
}
