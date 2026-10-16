import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api } from "../api/endpoints";
import {
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
  Pagination,
  inputClass,
} from "../components/ui";
import { keyOf, positiveInt, withParams } from "../lib/filters";
import { date, formatLabel } from "../lib/format";
import { useApi, useDebouncedValue } from "../lib/useApi";

const PAGE_SIZE = 20;

export default function PlayersPage() {
  const [params, setParams] = useSearchParams();
  const urlQuery = params.get("q") ?? "";
  const page = positiveInt(params.get("page"), 10_000) ?? 1;
  const [input, setInput] = useState(urlQuery);
  const debounced = useDebouncedValue(input.trim(), 300);

  // Keep the URL in sync with the (debounced) search box.
  useEffect(() => {
    if (debounced !== urlQuery) {
      setParams(withParams(params, { q: debounced || undefined }), { replace: true });
    }
  }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps

  const query = urlQuery.trim();
  const searchable = query.length >= 2;
  const results = useApi(searchable ? keyOf("players", query, page) : null, (signal) =>
    api.searchPlayers(query, { page, page_size: PAGE_SIZE }, signal),
  );

  return (
    <div>
      <PageHeader
        title="Players"
        subtitle="Search by scorecard name, full name, alias or Cricinfo ID."
        crumbs={[{ label: "Home", to: "/" }, { label: "Players" }]}
      />
      <form role="search" onSubmit={(e) => e.preventDefault()} className="mb-6 max-w-xl">
        <label htmlFor="player-search" className="mb-1 block text-sm font-medium text-slate-700">
          Search players
        </label>
        <input
          id="player-search"
          type="search"
          className={inputClass}
          placeholder="e.g. Virat Kohli, JE Root, 253802"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          autoComplete="off"
        />
      </form>

      <div aria-live="polite">
        {!searchable && (
          <EmptyState title={query ? "Type at least 2 characters" : "Search for a player"}>
            Names are not unique, so each result shows its formats and number of imported matches.
          </EmptyState>
        )}
        {searchable && results.status === "loading" && !results.data && (
          <Loading label="Searching players" rows={5} />
        )}
        {searchable && results.status === "error" && (
          <ErrorState error={results.error} onRetry={results.retry} />
        )}
        {searchable && results.data && results.status !== "error" && (
          <>
            {results.data.items.length === 0 ? (
              <EmptyState title={`No players match “${results.data.query}”`}>
                Try a surname, a shorter name, or a different spelling.
              </EmptyState>
            ) : (
              <>
                <p className="mb-2 text-sm text-slate-600">
                  {results.data.pagination.total.toLocaleString("en-GB")}{" "}
                  {results.data.pagination.total === 1 ? "player" : "players"} found
                  {results.status === "loading" && " · updating…"}
                </p>
                <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-sm">
                  {results.data.items.map((p) => (
                    <li key={p.id}>
                      <Link
                        to={`/players/${p.id}`}
                        className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 hover:bg-pitch-50"
                      >
                        <span>
                          <span className="font-semibold text-slate-900">{p.unique_name}</span>
                          {p.matched_value !== p.unique_name && (
                            <span className="ml-2 text-sm text-slate-600">
                              matched “{p.matched_value}”
                            </span>
                          )}
                        </span>
                        <span className="text-sm text-slate-600">
                          {p.formats.length
                            ? p.formats.map(formatLabel).join(" · ")
                            : "No imported matches"}{" "}
                          · {p.matches} matches · last {date(p.last_match_date)}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
                <Pagination
                  meta={results.data.pagination}
                  label="Search results pages"
                  onPage={(n) => setParams(withParams(params, { page: n }, { resetPage: false }))}
                />
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
