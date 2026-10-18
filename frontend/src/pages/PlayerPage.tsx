import { Link, useParams, useSearchParams } from "react-router";

import type {
  ApiFormat,
  MatchPerformance,
  PlayerProfileResponse,
  PlayerTeamFilter,
  SplitBy,
  StatsFilters,
} from "../api/endpoints";
import { api } from "../api/endpoints";
import { FavoriteButton } from "../components/AccountActions";
import PlayerAvatar, { PhotoCredit } from "../components/PlayerAvatar";
import { BattingFormChart, BowlingFormChart, SplitChart } from "../components/Charts";
import { DateRangeFields, FormatSelect, coverageBounds } from "../components/Filters";
import SimilarPlayers from "../components/SimilarPlayers";
import {
  BattingPanel,
  BowlingPanel,
  FieldingPanel,
  SampleLine,
  TeamRecordPanel,
} from "../components/StatPanels";
import {
  Badge,
  Card,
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
import {
  FIRST_IPL_SEASON,
  INTERNATIONAL_FORMATS,
  date,
  dateRange,
  formatLabel,
  iplSeasons,
  num,
  seasonRange,
  text,
} from "../lib/format";
import { useApi } from "../lib/useApi";

const TABS = [
  { id: "summary", label: "Summary" },
  { id: "form", label: "Recent form" },
  { id: "history", label: "Match history" },
  { id: "splits", label: "Splits" },
  { id: "similar", label: "Similar players" },
] as const;
type TabId = (typeof TABS)[number]["id"];

type PlayerFilters = StatsFilters & PlayerTeamFilter;

const SPLITS: { id: SplitBy; label: string }[] = [
  { id: "opponent", label: "Opponent" },
  { id: "venue", label: "Venue" },
  { id: "innings", label: "Innings" },
  { id: "year", label: "Year" },
  { id: "phase", label: "Phase (ODI/T20I/IPL)" },
];

function battingText(p: MatchPerformance): string {
  if (p.did_not_bat) return "did not bat";
  return p.batting.map((b) => `${b.runs}${b.not_out ? "*" : ""} (${b.balls_faced}b)`).join(" & ");
}

function bowlingText(p: MatchPerformance): string {
  if (p.did_not_bowl) return "did not bowl";
  return p.bowling.map((b) => `${b.wickets}/${b.runs_conceded} (${b.overs})`).join(" & ");
}

function PerformanceTable({ items, caption }: { items: MatchPerformance[]; caption: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-pitch-100 bg-pitch-50 text-left text-pitch-950">
          <tr>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Date
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Format
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Opponent
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Venue
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Batting
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Bowling
            </th>
            <th scope="col" className="px-2 py-1.5 font-semibold">
              Team result
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.match_id} className="border-b border-slate-100 hover:bg-cream-100/70">
              <td className="px-2 py-1.5">
                <Link
                  className="text-pitch-800 underline-offset-2 hover:underline"
                  to={`/matches/${p.match_id}`}
                >
                  {date(p.start_date)}
                </Link>
              </td>
              <td className="px-2 py-1.5">
                <FormatChip format={p.format} />
              </td>
              <td className="px-2 py-1.5">v {p.opponent.name}</td>
              <td className="px-2 py-1.5">{text(p.venue?.name)}</td>
              <td className={`px-2 py-1.5 ${p.did_not_bat ? "text-slate-500" : ""}`}>
                {battingText(p)}
              </td>
              <td className={`px-2 py-1.5 ${p.did_not_bowl ? "text-slate-500" : ""}`}>
                {bowlingText(p)}
              </td>
              <td className="px-2 py-1.5 capitalize">{p.team_result}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ProfileHeader({ profile }: { profile: PlayerProfileResponse }) {
  return (
    <Card>
      <div className="grid gap-4 md:grid-cols-3">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-600">Identity</h2>
          <dl className="mt-1 space-y-1 text-sm">
            <div>
              <dt className="inline text-slate-600">Cricsheet ID: </dt>
              <dd className="inline font-mono">{profile.id}</dd>
            </div>
            <div>
              <dt className="inline text-slate-600">Scorecard name: </dt>
              <dd className="inline">{profile.name}</dd>
            </div>
            {Object.entries(profile.identifiers).map(([source, value]) => (
              <div key={source}>
                <dt className="inline capitalize text-slate-600">{source} ID: </dt>
                <dd className="inline font-mono">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-600">
            Also known as
          </h2>
          {profile.aliases.length ? (
            <ul className="mt-1 flex flex-wrap gap-1">
              {profile.aliases.map((a) => (
                <li key={a}>
                  <Badge>{a}</Badge>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-sm text-slate-600">No other names recorded.</p>
          )}
        </div>
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-600">
            Formats played (imported data)
          </h2>
          {profile.formats.length ? (
            <ul className="mt-1 space-y-1 text-sm">
              {profile.formats.map((f) => (
                <li key={f.format}>
                  <FormatChip format={f.format} className="mr-1" /> {f.matches} matches,{" "}
                  {dateRange(f.first_match_date, f.last_match_date)}
                  <span className="text-slate-600"> · {f.teams.join(", ")}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-sm text-slate-600">No imported matches for this person.</p>
          )}
        </div>
      </div>
    </Card>
  );
}

export default function PlayerPage() {
  const { playerId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const profile = useApi(keyOf("player", playerId), (signal) => api.player(playerId, signal));

  const formatParam = params.get("format");
  const defaultFormat: ApiFormat =
    (profile.data?.formats[0]?.format as ApiFormat | undefined) ?? "test";
  const combined = formatParam === "combined";
  const format: ApiFormat = isFormat(formatParam) ? formatParam : defaultFormat;
  const ipl = !combined && format === "ipl";
  const seasonParam = positiveInt(params.get("season"), 2100);
  const season = ipl && seasonParam && seasonParam >= FIRST_IPL_SEASON ? seasonParam : undefined;
  const from = season ? undefined : validDate(params.get("from"));
  const to = season ? undefined : validDate(params.get("to"));
  const teamParam = positiveInt(params.get("team"));
  const tabParam = params.get("tab");
  const tab: TabId = TABS.some((t) => t.id === tabParam) ? (tabParam as TabId) : "summary";
  const rangeError = dateRangeError(from, to);
  const ready = profile.status === "success" && !rangeError;
  const formatTeams = profile.data?.formats.find((f) => f.format === format)?.team_refs ?? [];
  const team =
    !combined && teamParam && formatTeams.some((t) => t.id === teamParam) ? teamParam : undefined;
  const filters: PlayerFilters = { format, from, to, season, team };
  const update = (changes: Record<string, string | number | undefined>) =>
    setParams(withParams(params, changes), { replace: true });

  if (profile.status === "error") {
    return (
      <div>
        <PageHeader
          title="Player"
          crumbs={[{ label: "Players", to: "/players" }, { label: playerId }]}
        />
        <ErrorState error={profile.error} onRetry={profile.retry} />
      </div>
    );
  }
  if (!profile.data) return <Loading label="Loading player" rows={6} />;
  const p = profile.data;
  const coverageRow = combined ? undefined : p.coverage.dataset.find((d) => d.format === format);
  const international = p.formats
    .map((f) => f.format as ApiFormat)
    .filter((f) => INTERNATIONAL_FORMATS.includes(f));
  const playedIpl = p.formats.some((f) => f.format === "ipl");
  const seasons = ipl ? iplSeasons(coverageRow?.last_match_date) : [];

  return (
    <div className="space-y-6">
      <PageHeader
        title={p.unique_name}
        media={
          <PlayerAvatar
            id={p.id}
            name={p.unique_name}
            photo={p.photo}
            size="xl"
            alt={`Photo of ${p.unique_name}`}
          />
        }
        subtitle={
          <>
            {p.formats.length > 0 && (
              <p>
                {[
                  international.length > 0 &&
                    `Men's international cricket · ${international.map(formatLabel).join(", ")}`,
                  playedIpl && "Indian Premier League",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            )}
            {p.photo && <PhotoCredit photo={p.photo} className="mt-1" />}
          </>
        }
        crumbs={[{ label: "Players", to: "/players" }, { label: p.unique_name }]}
        actions={<FavoriteButton playerId={p.id} playerName={p.unique_name} />}
      />
      <ProfileHeader profile={p} />

      <section
        aria-label="Filters"
        className="grid gap-3 rounded-2xl bg-white/90 p-4 shadow-sm ring-1 ring-slate-200/80 sm:grid-cols-3 sm:p-5"
      >
        <FormatSelect
          value={combined ? "combined" : format}
          allowCombined
          onChange={(v) =>
            update({ format: v === "any" ? undefined : v, season: undefined, team: undefined })
          }
        />
        {ipl && (
          <div>
            <label htmlFor="season" className={labelClass}>
              IPL season
            </label>
            <select
              id="season"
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
        )}
        {ipl && formatTeams.length > 0 && (
          <div>
            <label htmlFor="team" className={labelClass}>
              Playing for
            </label>
            <select
              id="team"
              className={inputClass}
              value={team ?? ""}
              onChange={(e) => update({ team: e.target.value || undefined })}
            >
              <option value="">All teams</option>
              {formatTeams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </div>
        )}
        {!season && (
          <DateRangeFields
            from={from}
            to={to}
            error={rangeError}
            bounds={coverageBounds(p.coverage, combined ? undefined : format)}
            onChange={(r) => update({ from: r.from, to: r.to })}
          />
        )}
      </section>
      {ipl && (
        <Notice>
          IPL statistics are kept separate from international cricket and never included in
          &quot;all formats&quot;. Seasons are named by the year they were played; franchise names
          are shown as recorded (renamed franchises are listed separately).
        </Notice>
      )}

      <Notice tone="warning">
        Based only on imported Cricsheet matches
        {coverageRow
          ? ` (${formatLabel(coverageRow.format)}: ${dateRange(coverageRow.first_match_date, coverageRow.last_match_date)})`
          : ""}
        . These are not complete career records.{" "}
        <Link className="underline" to="/coverage">
          About the data
        </Link>
      </Notice>

      <div>
        <div
          role="tablist"
          aria-label="Player statistics"
          className="flex flex-wrap gap-1.5 rounded-2xl bg-white/80 p-1.5 shadow-sm ring-1 ring-slate-200/80"
        >
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={tab === t.id}
              aria-controls={`panel-${t.id}`}
              tabIndex={tab === t.id ? 0 : -1}
              className={`rounded-xl px-4 py-2 text-sm font-semibold transition ${
                tab === t.id
                  ? "bg-gradient-to-r from-pitch-700 to-pitch-800 text-white shadow-md"
                  : "text-slate-700 hover:bg-pitch-50 hover:text-pitch-900"
              }`}
              onClick={() => update({ tab: t.id === "summary" ? undefined : t.id })}
              onKeyDown={(e) => {
                const i = TABS.findIndex((x) => x.id === tab);
                if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                  const next =
                    TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length]!;
                  update({ tab: next.id === "summary" ? undefined : next.id });
                  document.getElementById(`tab-${next.id}`)?.focus();
                }
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="pt-4">
          {!ready ? (
            rangeError ? (
              <EmptyState title="Fix the date range to see statistics" />
            ) : (
              <Loading />
            )
          ) : tab === "summary" ? (
            <SummaryTab playerId={playerId} filters={filters} combined={combined} />
          ) : combined ? (
            <EmptyState title="Choose a single format">
              {TABS.find((t) => t.id === tab)?.label} is shown for one format at a time.
            </EmptyState>
          ) : tab === "form" ? (
            <FormTab playerId={playerId} filters={filters} />
          ) : tab === "history" ? (
            <HistoryTab
              playerId={playerId}
              filters={filters}
              params={params}
              setParams={setParams}
            />
          ) : tab === "similar" ? (
            <SimilarPlayers key={`${playerId}-${format}`} playerId={playerId} format={format} />
          ) : (
            <SplitsTab playerId={playerId} filters={filters} params={params} update={update} />
          )}
        </div>
      </div>
    </div>
  );
}

function SummaryTab({
  playerId,
  filters,
  combined,
}: {
  playerId: string;
  filters: PlayerFilters;
  combined: boolean;
}) {
  const request = combined ? { from: filters.from, to: filters.to, combined: true } : filters;
  const stats = useApi(keyOf("stats", playerId, request), (signal) =>
    api.playerStats(playerId, request, signal),
  );
  if (stats.status === "error") return <ErrorState error={stats.error} onRetry={stats.retry} />;
  if (!stats.data) return <Loading label="Loading statistics" rows={6} />;
  const result = stats.data.results[0];
  if (!result) return <EmptyState title="No statistics returned" />;
  if (result.sample.matches === 0) {
    return (
      <EmptyState title={`No ${formatLabel(result.format)} matches in this selection`}>
        Try another format, season, team or a wider date range. Nothing is shown rather than zeros.
      </EmptyState>
    );
  }
  return (
    <div className="space-y-4">
      <SampleLine sample={result.sample} />
      <Card title="Batting" headingLevel={3}>
        <BattingPanel stats={result.batting} />
      </Card>
      <Card title="Bowling" headingLevel={3}>
        {result.bowling.innings ? (
          <BowlingPanel stats={result.bowling} />
        ) : (
          <p className="text-sm text-slate-600">Did not bowl in these matches.</p>
        )}
      </Card>
      <Card title="Fielding" headingLevel={3}>
        <FieldingPanel stats={result.fielding} />
      </Card>
      <Card title="Team record" headingLevel={3}>
        <TeamRecordPanel record={result.team_record} />
      </Card>
    </div>
  );
}

function FormTab({ playerId, filters }: { playerId: string; filters: PlayerFilters }) {
  const range = filters.season ? seasonRange(filters.season) : filters;
  const req = {
    format: filters.format as ApiFormat,
    from: range.from,
    to: range.to,
    limit: 10,
  };
  const form = useApi(keyOf("form", playerId, req), (signal) =>
    api.playerForm(playerId, req, signal),
  );
  if (form.status === "error") return <ErrorState error={form.error} onRetry={form.retry} />;
  if (!form.data) return <Loading label="Loading recent form" rows={6} />;
  if (form.data.items.length === 0) return <EmptyState title="No matches in this selection" />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        Last {form.data.items.length} {formatLabel(filters.format)} matches, oldest first.
        {filters.team ? " Recent form covers every team the player played for." : ""}
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          {form.data.items.some((m) => !m.did_not_bat) ? (
            <BattingFormChart items={form.data.items} />
          ) : (
            <p className="text-sm text-slate-600">Did not bat in these matches.</p>
          )}
        </Card>
        <Card>
          {form.data.items.some((m) => !m.did_not_bowl) ? (
            <BowlingFormChart items={form.data.items} />
          ) : (
            <p className="text-sm text-slate-600">Did not bowl in these matches.</p>
          )}
        </Card>
      </div>
      <PerformanceTable items={form.data.items} caption="Recent form, oldest first" />
    </div>
  );
}

function HistoryTab({
  playerId,
  filters,
  params,
  setParams,
}: {
  playerId: string;
  filters: PlayerFilters;
  params: URLSearchParams;
  setParams: (p: URLSearchParams) => void;
}) {
  const page = positiveInt(params.get("page"), 10_000) ?? 1;
  const order = params.get("order") === "oldest_first" ? "oldest_first" : "newest_first";
  const req = { ...filters, page, page_size: 20, order } as const;
  const history = useApi(keyOf("history", playerId, req), (signal) =>
    api.playerMatches(playerId, req, signal),
  );
  return (
    <div className="space-y-3">
      <div className="flex items-end gap-3">
        <div>
          <label htmlFor="history-order" className={labelClass}>
            Order
          </label>
          <select
            id="history-order"
            className={inputClass}
            value={order}
            onChange={(e) =>
              setParams(
                withParams(params, {
                  order: e.target.value === "newest_first" ? undefined : e.target.value,
                }),
              )
            }
          >
            <option value="newest_first">Newest first</option>
            <option value="oldest_first">Oldest first</option>
          </select>
        </div>
      </div>
      {history.status === "error" && <ErrorState error={history.error} onRetry={history.retry} />}
      {!history.data && history.status === "loading" && (
        <Loading label="Loading match history" rows={8} />
      )}
      {history.data &&
        history.status !== "error" &&
        (history.data.items.length === 0 ? (
          <EmptyState title="No matches in this selection" />
        ) : (
          <>
            <PerformanceTable
              items={history.data.items}
              caption={`Match history, ${order === "newest_first" ? "newest" : "oldest"} first`}
            />
            <Pagination
              meta={history.data.pagination}
              label="Match history pages"
              onPage={(n) => setParams(withParams(params, { page: n }, { resetPage: false }))}
            />
          </>
        ))}
    </div>
  );
}

function SplitsTab({
  playerId,
  filters,
  params,
  update,
}: {
  playerId: string;
  filters: PlayerFilters;
  params: URLSearchParams;
  update: (changes: Record<string, string | number | undefined>) => void;
}) {
  const byParam = params.get("by") as SplitBy | null;
  const phaseAllowed = filters.format !== "test";
  let by: SplitBy = SPLITS.some((s) => s.id === byParam) ? (byParam as SplitBy) : "opponent";
  if (by === "phase" && !phaseAllowed) by = "opponent";
  const splits = useApi(keyOf("splits", playerId, by, filters), (signal) =>
    api.playerSplits(playerId, by, filters, signal),
  );
  const rows = splits.data?.rows ?? [];
  return (
    <div className="space-y-4">
      <div className="max-w-xs">
        <label htmlFor="split-by" className={labelClass}>
          Split by
        </label>
        <select
          id="split-by"
          className={inputClass}
          value={by}
          onChange={(e) => update({ by: e.target.value })}
        >
          {SPLITS.map((s) => (
            <option key={s.id} value={s.id} disabled={s.id === "phase" && !phaseAllowed}>
              {s.label}
              {s.id === "phase" && !phaseAllowed ? " — not available for Tests" : ""}
            </option>
          ))}
        </select>
        {by === "phase" && (
          <p className="mt-1 text-xs text-slate-600">
            {filters.format === "odi"
              ? "ODI: overs 1–10, 11–40, 41–50."
              : `${formatLabel(filters.format)}: overs 1–6, 7–15, 16–20.`}
          </p>
        )}
      </div>
      {splits.status === "error" && <ErrorState error={splits.error} onRetry={splits.retry} />}
      {!splits.data && splits.status === "loading" && <Loading label="Loading splits" rows={6} />}
      {splits.data && !splits.data.available && <Notice>{splits.data.note}</Notice>}
      {splits.data && splits.data.available && rows.length === 0 && (
        <EmptyState title="No matches in this selection" />
      )}
      {splits.data && rows.length > 0 && (
        <>
          {splits.data.note && <Notice>{splits.data.note}</Notice>}
          <Card>
            <SplitChart
              title={`Runs by ${by}`}
              description="Runs scored in each group; the table below lists every value."
              data={rows
                .filter((r) => r.batting.innings > 0)
                .map((r) => ({ label: String(r.label ?? "Unknown"), value: r.batting.runs }))}
            />
          </Card>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <caption className="sr-only">Splits by {by}</caption>
              <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
                <tr>
                  <th scope="col" className="px-2 py-1.5 text-left font-semibold">
                    {SPLITS.find((s) => s.id === by)?.label}
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Bat inns
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Runs
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Avg
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    SR
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Bowl inns
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Wkts
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Avg
                  </th>
                  <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                    Econ
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={String(r.key)} className="border-b border-slate-100">
                    <th scope="row" className="px-2 py-1.5 text-left font-medium">
                      {text(r.label)}
                    </th>
                    <td className="px-2 py-1.5 text-right">{r.batting.innings}</td>
                    <td className="px-2 py-1.5 text-right">{r.batting.runs}</td>
                    <td className="px-2 py-1.5 text-right">{num(r.batting.average)}</td>
                    <td className="px-2 py-1.5 text-right">{num(r.batting.strike_rate)}</td>
                    <td className="px-2 py-1.5 text-right">{r.bowling.innings}</td>
                    <td className="px-2 py-1.5 text-right">{r.bowling.wickets}</td>
                    <td className="px-2 py-1.5 text-right">{num(r.bowling.average)}</td>
                    <td className="px-2 py-1.5 text-right">{num(r.bowling.economy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
