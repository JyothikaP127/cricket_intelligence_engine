import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import type { ApiFormat, MatchListResponse } from "../api/endpoints";
import { api } from "../api/endpoints";
import EntityPicker, { type PickerOption } from "../components/EntityPicker";
import { DateRangeFields, FormatSelect } from "../components/Filters";
import { searchTeamOptions, searchVenueOptions } from "../components/pickers";
import {
  EmptyState,
  ErrorState,
  FormatChip,
  Loading,
  Notice,
  PageHeader,
  Pagination,
  inputClass,
  labelClass,
} from "../components/ui";
import {
  dateRangeError,
  isFormat,
  keyOf,
  positiveInt,
  validDate,
  withParams,
} from "../lib/filters";
import { FIRST_IPL_SEASON, date, iplSeasons, text } from "../lib/format";
import { useApi } from "../lib/useApi";

const SEASON = /^\d{4}(\/\d{2})?$/;
const PAGE_SIZE = 20;

function teamLabel(data: MatchListResponse | undefined, id: number): string {
  for (const m of data?.items ?? []) {
    const t = m.teams.find((x) => x.id === id);
    if (t) return t.name;
  }
  return `Team #${id}`;
}

function venueLabel(data: MatchListResponse | undefined, id: number): string {
  const v = data?.items.find((m) => m.venue?.id === id)?.venue;
  return v ? `${v.name}${v.city ? `, ${v.city}` : ""}` : `Venue #${id}`;
}

export default function MatchesPage() {
  const [params, setParams] = useSearchParams();
  const formatParam = params.get("format");
  const format: ApiFormat | undefined = isFormat(formatParam) ? formatParam : undefined;
  const ipl = format === "ipl";
  const seasonParam = params.get("season") ?? "";
  // An IPL season is a date range itself (the API refuses a season together with from/to).
  const iplSeasonChosen = ipl && /^\d{4}$/.test(seasonParam);
  const from = iplSeasonChosen ? undefined : validDate(params.get("from"));
  const to = iplSeasonChosen ? undefined : validDate(params.get("to"));
  const team = positiveInt(params.get("team"));
  const venue = positiveInt(params.get("venue"));
  // IPL seasons are years (2008 onwards); other formats use Cricsheet's labels (2023/24).
  const season = ipl
    ? /^\d{4}$/.test(seasonParam) && Number(seasonParam) >= FIRST_IPL_SEASON
      ? seasonParam
      : undefined
    : SEASON.test(seasonParam)
      ? seasonParam
      : undefined;
  const order = params.get("order") === "oldest_first" ? "oldest_first" : "newest_first";
  const page = positiveInt(params.get("page"), 10_000) ?? 1;
  const rangeError = dateRangeError(from, to);
  const [seasonInput, setSeasonInput] = useState(seasonParam);
  const seasonError =
    seasonInput && !SEASON.test(seasonInput)
      ? "Use a year (2024) or a split season (2023/24)."
      : null;

  const request = {
    format,
    from,
    to,
    team,
    venue,
    season,
    order,
    page,
    page_size: PAGE_SIZE,
  } as const;
  const matches = useApi(rangeError ? null : keyOf("matches", request), (signal) =>
    api.matches(request, signal),
  );
  const update = (changes: Record<string, string | number | undefined>) =>
    setParams(withParams(params, changes));
  const iplTeams = useApi(ipl ? keyOf("teams", "ipl") : null, (signal) =>
    api.teams("", { format: "ipl", page_size: 100 }, signal),
  );
  const coverage = useApi(ipl ? keyOf("coverage") : null, (signal) => api.coverage(signal));
  const seasons = iplSeasons(
    coverage.data?.coverage.dataset.find((d) => d.format === "ipl")?.last_match_date,
  );

  const teamOption: PickerOption | null = team
    ? { id: String(team), label: teamLabel(matches.data, team) }
    : null;
  const venueOption: PickerOption | null = venue
    ? { id: String(venue), label: venueLabel(matches.data, venue) }
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Matches"
        subtitle="Search imported international and IPL matches and open full scorecards."
        crumbs={[{ label: "Home", to: "/" }, { label: "Matches" }]}
      />
      <section
        aria-label="Match filters"
        className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-2 lg:grid-cols-4"
      >
        <FormatSelect
          id="matches-format"
          value={format ?? "any"}
          allowAny
          onChange={(v) => {
            setSeasonInput("");
            update({ format: v === "any" ? undefined : v, season: undefined, team: undefined });
          }}
        />
        {!(ipl && season) && (
          <DateRangeFields
            idPrefix="matches-date"
            from={from}
            to={to}
            error={rangeError}
            onChange={(r) => update({ from: r.from, to: r.to })}
          />
        )}
        <div>
          <label htmlFor="matches-order" className={labelClass}>
            Order
          </label>
          <select
            id="matches-order"
            className={inputClass}
            value={order}
            onChange={(e) =>
              update({ order: e.target.value === "newest_first" ? undefined : e.target.value })
            }
          >
            <option value="newest_first">Newest first</option>
            <option value="oldest_first">Oldest first</option>
          </select>
        </div>
        {ipl ? (
          <div>
            <label htmlFor="matches-team" className={labelClass}>
              Franchise
            </label>
            <select
              id="matches-team"
              className={inputClass}
              value={team ?? ""}
              onChange={(e) => update({ team: e.target.value || undefined })}
            >
              <option value="">All franchises</option>
              {(iplTeams.data?.items ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <EntityPicker
            label="Team"
            placeholder="Search a team"
            search={searchTeamOptions}
            value={teamOption}
            onChange={(o) => update({ team: o?.id })}
          />
        )}
        <EntityPicker
          label="Venue"
          placeholder="Search a venue or city"
          search={searchVenueOptions}
          value={venueOption}
          onChange={(o) => update({ venue: o?.id })}
        />
        {ipl ? (
          <div>
            <label htmlFor="matches-season" className={labelClass}>
              IPL season
            </label>
            <select
              id="matches-season"
              className={inputClass}
              value={season ?? ""}
              onChange={(e) =>
                update({ season: e.target.value || undefined, from: undefined, to: undefined })
              }
            >
              <option value="">All seasons</option>
              {seasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!seasonError) update({ season: seasonInput.trim() || undefined });
            }}
          >
            <label htmlFor="matches-season" className={labelClass}>
              Season
            </label>
            <input
              id="matches-season"
              className={inputClass}
              placeholder="2024 or 2023/24"
              value={seasonInput}
              onChange={(e) => setSeasonInput(e.target.value)}
              onBlur={() => !seasonError && update({ season: seasonInput.trim() || undefined })}
              aria-invalid={Boolean(seasonError)}
              aria-describedby={seasonError ? "season-error" : undefined}
            />
            {seasonError && (
              <p id="season-error" role="alert" className="mt-1 text-xs text-red-800">
                {seasonError}
              </p>
            )}
          </form>
        )}
      </section>
      {ipl ? (
        <Notice>
          IPL franchise names are shown as recorded: renamed franchises (for example Delhi
          Daredevils and Delhi Capitals) are listed separately, not merged.
        </Notice>
      ) : (
        !format && (
          <p className="text-sm text-slate-600">
            Showing international matches (Test, ODI and T20I). Choose IPL in Format to see Indian
            Premier League matches.
          </p>
        )
      )}

      {rangeError && <EmptyState title="Fix the date range to see matches" />}
      {matches.status === "loading" && !matches.data && (
        <Loading label="Loading matches" rows={8} />
      )}
      {matches.status === "error" && <ErrorState error={matches.error} onRetry={matches.retry} />}
      {matches.data &&
        matches.status !== "error" &&
        (matches.data.items.length === 0 ? (
          <EmptyState title="No matches found">
            Try removing a filter or widening the date range.
          </EmptyState>
        ) : (
          <>
            <div className="overflow-x-auto rounded-2xl bg-white shadow-sm ring-1 ring-slate-200/80">
              <table className="w-full min-w-[44rem] text-sm">
                <caption className="sr-only">
                  Matches, {order === "newest_first" ? "newest" : "oldest"} first
                </caption>
                <thead className="border-b border-pitch-100 bg-pitch-50 text-left text-pitch-950">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-semibold">
                      Date
                    </th>
                    <th scope="col" className="px-3 py-2 font-semibold">
                      Format
                    </th>
                    <th scope="col" className="px-3 py-2 font-semibold">
                      Match
                    </th>
                    <th scope="col" className="px-3 py-2 font-semibold">
                      Venue
                    </th>
                    <th scope="col" className="px-3 py-2 font-semibold">
                      Result
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {matches.data.items.map((m) => (
                    <tr
                      key={m.id}
                      className="border-b border-slate-100 transition hover:bg-cream-100/80"
                    >
                      <td className="whitespace-nowrap px-3 py-2">{date(m.start_date)}</td>
                      <td className="px-3 py-2">
                        <FormatChip format={m.format} />
                      </td>
                      <td className="px-3 py-2">
                        <Link
                          className="font-semibold text-pitch-800 underline-offset-2 hover:underline"
                          to={`/matches/${m.id}`}
                        >
                          {m.teams.map((t) => t.name).join(" v ")}
                        </Link>
                        {m.event_name && (
                          <span className="block text-xs text-slate-600">{m.event_name}</span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        {text(m.venue?.name)}
                        {m.city ? (
                          <span className="block text-xs text-slate-600">{m.city}</span>
                        ) : null}
                      </td>
                      <td className="px-3 py-2">{m.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              meta={matches.data.pagination}
              label="Match list pages"
              onPage={(n) => setParams(withParams(params, { page: n }, { resetPage: false }))}
            />
          </>
        ))}
    </div>
  );
}
