import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api } from "../api/endpoints";
import PlayerAvatar, { photoTitle } from "../components/PlayerAvatar";
import {
  EmptyState,
  ErrorState,
  FormatChip,
  Loading,
  PageHeader,
  Pagination,
  inputClass,
} from "../components/ui";
import { keyOf, positiveInt, withParams } from "../lib/filters";
import { date } from "../lib/format";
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
        <label htmlFor="player-search" className="mb-1 block text-sm font-semibold text-slate-700">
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
                <ul className="grid gap-3 sm:grid-cols-2">
                  {results.data.items.map((p) => (
                    <li key={p.id}>
                      <Link
                        to={`/players/${p.id}`}
                        title={photoTitle(p.photo)}
                        className="lift flex h-full items-center gap-4 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200/80 hover:ring-pitch-300"
                      >
                        <PlayerAvatar id={p.id} name={p.unique_name} photo={p.photo} size="md" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-display text-lg font-bold text-pitch-950">
                            {p.unique_name}
                          </span>
                          {p.matched_value !== p.unique_name && (
                            <span className="block truncate text-sm text-slate-600">
                              matched “{p.matched_value}”
                            </span>
                          )}
                          <span className="mt-1.5 flex flex-wrap items-center gap-1.5 text-sm text-slate-600">
                            {p.formats.length ? (
                              p.formats.map((f) => <FormatChip key={f} format={f} />)
                            ) : (
                              <span>No imported matches</span>
                            )}
                            <span>
                              · {p.matches} matches · last {date(p.last_match_date)}
                            </span>
                          </span>
                        </span>
                        <span aria-hidden="true" className="text-xl text-pitch-400">
                          ›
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
