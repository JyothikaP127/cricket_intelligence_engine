import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import type {
  ApiFormat,
  ComparisonResponse,
  ComparisonSide,
  Phase,
  StatsFilters,
} from "../api/endpoints";
import { api } from "../api/endpoints";
import { SaveComparisonPanel } from "../components/AccountActions";
import { ComparisonChart } from "../components/Charts";
import CompareModeSwitch, { readCompareMode } from "../components/CompareModeSwitch";
import EntityPicker, { type PickerOption } from "../components/EntityPicker";
import { DateRangeFields, FormatSelect, coverageBounds } from "../components/Filters";
import { searchPlayerOptions, searchTeamOptions, searchVenueOptions } from "../components/pickers";
import {
  Card,
  EmptyState,
  ErrorState,
  Loading,
  Notice,
  PageHeader,
  buttonClass,
  inputClass,
  labelClass,
} from "../components/ui";
import { dateRangeError, isFormat, isPhase, keyOf, positiveInt, validDate } from "../lib/filters";
import PlayerAvatar, { PhotoCredit } from "../components/PlayerAvatar";
import {
  FIRST_IPL_SEASON,
  dateRange,
  figures,
  formatLabel,
  highestScore,
  int,
  iplSeasons,
  num,
  seasonRange,
  text,
} from "../lib/format";
import { useApi } from "../lib/useApi";
import { PLAYER_ID, usePlayerOption } from "../lib/usePlayerOption";
import BatterVsBowler from "./BatterVsBowler";

/** The one shared filter set sent to the API for BOTH players. */
export interface SharedFilters extends StatsFilters {
  format: ApiFormat;
  phase?: Phase;
}

export function readShared(params: URLSearchParams): SharedFilters {
  const format = params.get("format");
  const fmt: ApiFormat = isFormat(format) ? format : "odi";
  const phase = params.get("phase");
  const seasonParam = positiveInt(params.get("season"), 2100);
  const season =
    fmt === "ipl" && seasonParam && seasonParam >= FIRST_IPL_SEASON ? seasonParam : undefined;
  return {
    format: fmt,
    season,
    from: season ? undefined : validDate(params.get("from")),
    to: season ? undefined : validDate(params.get("to")),
    opponent: positiveInt(params.get("opponent")),
    venue: positiveInt(params.get("venue")),
    innings: positiveInt(params.get("innings"), fmt === "test" ? 4 : 2),
    phase: fmt !== "test" && isPhase(phase) ? phase : undefined,
  };
}

/** Validation before any request: two different valid players and a sane date range. */
export function compareProblem(
  a: string | null,
  b: string | null,
  shared: SharedFilters,
): string | null {
  if (!a || !b) return "Choose two players to compare.";
  if (!PLAYER_ID.test(a) || !PLAYER_ID.test(b))
    return "One of the selected player IDs is not valid.";
  if (a === b) return "Choose two different players — a player cannot be compared with themselves.";
  return dateRangeError(shared.from, shared.to);
}

type Row = { label: string; a: string; b: string; note?: string };

function metricRows(sides: ComparisonSide[]): { batting: Row[]; bowling: Row[]; fielding: Row[] } {
  const [a, b] = sides as [ComparisonSide, ComparisonSide];
  const both = (f: (s: ComparisonSide) => string): [string, string] => [f(a), f(b)];
  const row = (label: string, f: (s: ComparisonSide) => string, note?: string): Row => {
    const [x, y] = both(f);
    return { label, a: x, b: y, note };
  };
  return {
    batting: [
      row("Innings", (s) => int(s.batting.innings)),
      row("Runs", (s) => int(s.batting.runs)),
      row("Average", (s) => num(s.batting.average), "Runs per dismissal"),
      row("Strike rate", (s) => num(s.batting.strike_rate), "Runs per 100 balls"),
      row("Highest score", (s) =>
        highestScore(s.batting.highest_score, s.batting.highest_score_not_out),
      ),
      row("Not outs", (s) => int(s.batting.not_outs)),
      row("100s / 50s", (s) => `${s.batting.hundreds} / ${s.batting.fifties}`),
      row("4s / 6s", (s) => `${s.batting.fours} / ${s.batting.sixes}`),
      row("Dot-ball %", (s) => num(s.batting.dot_ball_percentage, 1)),
    ],
    bowling: [
      row("Innings", (s) => int(s.bowling.innings)),
      row("Overs", (s) => s.bowling.overs),
      row("Wickets", (s) => int(s.bowling.wickets)),
      row("Average", (s) => num(s.bowling.average), "Runs per wicket"),
      row("Economy", (s) => num(s.bowling.economy), "Runs per over"),
      row("Strike rate", (s) => num(s.bowling.strike_rate, 1), "Balls per wicket"),
      row("Best innings", (s) =>
        figures(s.bowling.best_innings_wickets, s.bowling.best_innings_runs),
      ),
      row("Maidens", (s) => int(s.bowling.maidens)),
    ],
    fielding:
      a.fielding && b.fielding
        ? [
            row("Catches", (s) => int(s.fielding?.catches)),
            row("Stumpings", (s) => int(s.fielding?.stumpings)),
            row("Run-out involvements", (s) => int(s.fielding?.run_out_involvements)),
          ]
        : [],
  };
}

function MetricTable({
  title,
  rows,
  sides,
}: {
  title: string;
  rows: Row[];
  sides: ComparisonSide[];
}) {
  if (rows.length === 0) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="mb-3 text-left font-display text-lg font-bold text-pitch-950">
          {title}
        </caption>
        <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
          <tr>
            <th scope="col" className="px-2 py-1.5 text-left font-semibold">
              Metric
            </th>
            {sides.map((s) => (
              <th key={s.player.id} scope="col" className="px-2 py-1.5 text-right font-semibold">
                {s.player.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-slate-100 hover:bg-cream-100/70">
              <th scope="row" className="px-2 py-1.5 text-left font-medium">
                {r.label}
                {r.note && (
                  <span className="block text-xs font-normal text-slate-600">{r.note}</span>
                )}
              </th>
              <td className="px-2 py-1.5 text-right">{r.a}</td>
              <td className="px-2 py-1.5 text-right">{r.b}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EffectiveFilters({ filters }: { filters: ComparisonResponse["filters"] }) {
  const items = [
    ["Format", formatLabel(filters.format)],
    ...(filters.season ? [["Season", String(filters.season)]] : []),
    [
      "Dates",
      filters.from || filters.to
        ? dateRange(filters.from ?? null, filters.to ?? null)
        : "All imported dates",
    ],
    ["Opponent", filters.opponent?.name ?? "Any"],
    [
      "Venue",
      filters.venue
        ? `${filters.venue.name}${filters.venue.city ? `, ${filters.venue.city}` : ""}`
        : "Any",
    ],
    ["Innings", filters.innings ? String(filters.innings) : "Any"],
    ["Phase", filters.phase ?? "Whole innings"],
  ];
  return (
    <div>
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-600">
        Applied to both players
      </h2>
      <dl className="mt-2 flex flex-wrap gap-2 text-sm">
        {items.map(([k, v]) => (
          <div key={k} className="rounded-full bg-pitch-50 px-3 py-1 ring-1 ring-pitch-100">
            <dt className="inline text-slate-600">{k}: </dt>
            <dd className="inline font-medium capitalize text-slate-900">{v}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-1 text-xs text-slate-600">
        Dates are match start dates ({filters.date_rule}).
      </p>
    </div>
  );
}

/** The Compare page: Player vs Player (default) or Batter vs Bowler (`?mode=matchup`). */
export default function ComparePage() {
  const [params] = useSearchParams();
  return readCompareMode(params) === "matchup" ? <BatterVsBowler /> : <PlayerComparison />;
}

function PlayerComparison() {
  const [params, setParams] = useSearchParams();
  const initial = readShared(params);
  const urlA = params.get("a");
  const urlB = params.get("b");
  const savedId = positiveInt(params.get("saved"));
  const fromUrlA = usePlayerOption(urlA);
  const fromUrlB = usePlayerOption(urlB);

  // Draft state edited by the form; only "Compare" writes it to the URL (and triggers a request).
  const [pickA, setPickA] = useState<PickerOption | null | undefined>(undefined);
  const [pickB, setPickB] = useState<PickerOption | null | undefined>(undefined);
  const [draft, setDraft] = useState<SharedFilters>(initial);
  // undefined = not edited yet: follow the URL (names come from the API's echoed filters).
  const [pickOpponent, setOpponent] = useState<PickerOption | null | undefined>(undefined);
  const [pickVenue, setVenue] = useState<PickerOption | null | undefined>(undefined);
  const a = pickA === undefined ? fromUrlA : pickA;
  const b = pickB === undefined ? fromUrlB : pickB;

  const draftProblem = compareProblem(a?.id ?? null, b?.id ?? null, draft);
  const submitted = readShared(params);
  const submittedProblem = compareProblem(urlA, urlB, submitted);
  const result = useApi(
    submittedProblem ? null : keyOf("compare", urlA, urlB, submitted),
    (signal) => api.compare(urlA!, urlB!, submitted, signal),
  );
  const echoed = result.data?.filters;
  const coverage = useApi(draft.format === "ipl" ? keyOf("coverage") : null, (signal) =>
    api.coverage(signal),
  );
  const seasons = iplSeasons(
    coverage.data?.coverage.dataset.find((d) => d.format === "ipl")?.last_match_date,
  );
  const opponent =
    pickOpponent !== undefined
      ? pickOpponent
      : submitted.opponent
        ? {
            id: String(submitted.opponent),
            label: echoed?.opponent?.name ?? `Team #${submitted.opponent}`,
          }
        : null;
  const venue =
    pickVenue !== undefined
      ? pickVenue
      : submitted.venue
        ? { id: String(submitted.venue), label: echoed?.venue?.name ?? `Venue #${submitted.venue}` }
        : null;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (draftProblem || !a || !b) return;
    const next = new URLSearchParams();
    next.set("a", a.id);
    next.set("b", b.id);
    if (savedId) next.set("saved", String(savedId));
    const shared: SharedFilters = {
      ...draft,
      opponent: opponent ? Number(opponent.id) : undefined,
      venue: venue ? Number(venue.id) : undefined,
    };
    for (const [k, v] of Object.entries(shared))
      if (v !== undefined && v !== "") next.set(k, String(v));
    setParams(next);
  }

  const setFormat = (format: ApiFormat) =>
    setDraft((d) => ({
      ...d,
      format,
      season: format === "ipl" ? d.season : undefined,
      phase: format === "test" ? undefined : d.phase,
      innings: d.innings && format !== "test" && d.innings > 2 ? undefined : d.innings,
    }));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Compare players"
        subtitle="Two players, one shared set of filters. Every filter below applies to both."
        crumbs={[{ label: "Home", to: "/" }, { label: "Compare" }]}
      />
      <CompareModeSwitch mode="players" />
      <form
        onSubmit={submit}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        aria-describedby="compare-help"
      >
        <p id="compare-help" className="text-sm text-slate-600">
          Choose two different players and a single format. Filters are sent once and applied
          identically to both players.
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          <EntityPicker
            label="Player A"
            placeholder="Search a player"
            search={searchPlayerOptions}
            value={a}
            onChange={setPickA}
            disabledIds={b ? [b.id] : []}
          />
          <EntityPicker
            label="Player B"
            placeholder="Search a player"
            search={searchPlayerOptions}
            value={b}
            onChange={setPickB}
            disabledIds={a ? [a.id] : []}
          />
        </div>
        <fieldset className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <legend className="mb-2 text-sm font-semibold text-slate-800">Shared filters</legend>
          <FormatSelect
            id="compare-format"
            value={draft.format}
            onChange={(v) => setFormat(v as ApiFormat)}
          />
          {draft.format === "ipl" && (
            <div>
              <label htmlFor="compare-season" className={labelClass}>
                IPL season
              </label>
              <select
                id="compare-season"
                className={inputClass}
                value={draft.season ?? ""}
                onChange={(e) =>
                  setDraft((d) => ({
                    ...d,
                    season: e.target.value ? Number(e.target.value) : undefined,
                    from: undefined,
                    to: undefined,
                  }))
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
          {!draft.season && (
            <DateRangeFields
              idPrefix="compare-date"
              from={draft.from}
              to={draft.to}
              error={dateRangeError(draft.from, draft.to)}
              bounds={coverageBounds(result.data?.coverage, draft.format)}
              onChange={(r) => setDraft((d) => ({ ...d, ...r }))}
            />
          )}
          <div>
            <label htmlFor="compare-innings" className={labelClass}>
              Innings
            </label>
            <select
              id="compare-innings"
              className={inputClass}
              value={draft.innings ?? ""}
              onChange={(e) =>
                setDraft((d) => ({
                  ...d,
                  innings: e.target.value ? Number(e.target.value) : undefined,
                }))
              }
            >
              <option value="">Any innings</option>
              {(draft.format === "test" ? [1, 2, 3, 4] : [1, 2]).map((n) => (
                <option key={n} value={n}>
                  Innings {n}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="compare-phase" className={labelClass}>
              Phase
            </label>
            <select
              id="compare-phase"
              className={inputClass}
              value={draft.phase ?? ""}
              disabled={draft.format === "test"}
              aria-describedby="compare-phase-hint"
              onChange={(e) =>
                setDraft((d) => ({
                  ...d,
                  phase: (e.target.value || undefined) as Phase | undefined,
                }))
              }
            >
              <option value="">Whole innings</option>
              <option value="powerplay">Powerplay</option>
              <option value="middle">Middle overs</option>
              <option value="death">Death overs</option>
            </select>
            <p id="compare-phase-hint" className="mt-1 text-xs text-slate-600">
              {draft.format === "test"
                ? "Not available for Tests."
                : draft.format === "odi"
                  ? "Overs 1–10 / 11–40 / 41–50."
                  : "Overs 1–6 / 7–15 / 16–20."}
            </p>
          </div>
          <EntityPicker
            label="Opponent (optional)"
            placeholder="Search a team"
            search={searchTeamOptions}
            value={opponent}
            onChange={setOpponent}
            minChars={2}
          />
          <EntityPicker
            label="Venue (optional)"
            placeholder="Search a venue or city"
            search={searchVenueOptions}
            value={venue}
            onChange={setVenue}
            minChars={2}
          />
        </fieldset>
        {draftProblem && (a || b) && (
          <p role="alert" className="text-sm text-red-800">
            {draftProblem}
          </p>
        )}
        <button type="submit" className={buttonClass} disabled={Boolean(draftProblem)}>
          Compare
        </button>
      </form>

      {!urlA && !urlB && (
        <EmptyState title="Pick two players to compare">
          The result appears here with both players&apos; sample sizes.
        </EmptyState>
      )}
      {(urlA || urlB) && submittedProblem && <Notice tone="warning">{submittedProblem}</Notice>}
      {result.status === "loading" && !result.data && (
        <Loading label="Comparing players" rows={8} />
      )}
      {result.status === "error" && <ErrorState error={result.error} onRetry={result.retry} />}
      {result.data && result.status !== "error" && (
        <>
          <ComparisonResult data={result.data} />
          <Card title={savedId ? "Update saved comparison" : "Save this comparison"}>
            <SaveComparisonPanel
              key={keyOf(urlA, urlB, submitted)}
              savedId={savedId}
              config={{
                player_a: urlA!,
                player_b: urlB!,
                format: submitted.format,
                from: submitted.season
                  ? seasonRange(submitted.season).from
                  : (submitted.from ?? null),
                to: submitted.season ? seasonRange(submitted.season).to : (submitted.to ?? null),
                opponent: submitted.opponent ?? null,
                venue: submitted.venue ?? null,
                innings: submitted.innings ?? null,
                phase: submitted.phase ?? null,
              }}
            />
          </Card>
        </>
      )}
    </div>
  );
}

const SIDE_STYLES = [
  "from-pitch-50 to-white ring-pitch-200",
  "from-sky-50 to-white ring-sky-200",
] as const;

/** The two players face to face (photos or initials); decorative apart from names and credits. */
function HeadToHead({ data }: { data: ComparisonResponse }) {
  return (
    <section
      aria-label="Players compared"
      className="relative grid items-stretch gap-3 sm:grid-cols-[1fr_auto_1fr]"
    >
      {data.players.map((s, i) => (
        <div
          key={s.player.id}
          className={`flex items-center gap-4 rounded-2xl bg-gradient-to-br p-4 shadow-sm ring-1 sm:p-5 ${SIDE_STYLES[i % 2]} ${i === 1 ? "order-3 sm:flex-row-reverse sm:text-right" : "order-1"}`}
        >
          <PlayerAvatar id={s.player.id} name={s.player.name} photo={s.photo} size="lg" />
          <div className="min-w-0">
            <h2 className="truncate text-xl font-extrabold text-pitch-950">{s.player.name}</h2>
            <p className="text-sm text-slate-600">
              {formatLabel(data.filters.format)} · {s.sample.matches} matches
            </p>
            {s.photo && <PhotoCredit photo={s.photo} className="mt-1" />}
          </div>
        </div>
      ))}
      <div aria-hidden="true" className="order-2 -my-2 flex items-center justify-center sm:my-0">
        <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-ball-500 to-ball-700 font-display text-lg font-extrabold text-white shadow-lg ring-4 ring-white">
          v
        </span>
      </div>
    </section>
  );
}

export function ComparisonResult({ data }: { data: ComparisonResponse }) {
  const rows = metricRows(data.players);
  const [a, b] = data.players as [ComparisonSide, ComparisonSide];
  return (
    <div className="space-y-4">
      <HeadToHead data={data} />
      <Card>
        <EffectiveFilters filters={data.filters} />
      </Card>
      {data.notes.length > 0 && (
        <Notice tone="warning" title="Read with care">
          <ul className="list-disc pl-5">
            {data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </Notice>
      )}
      <Card title="Sample size">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Qualifying matches and innings for each player</caption>
            <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
              <tr>
                <th scope="col" className="px-2 py-1.5 text-left font-semibold">
                  Player
                </th>
                <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                  Matches
                </th>
                <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                  Batting inns
                </th>
                <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                  Bowling inns
                </th>
                <th scope="col" className="px-2 py-1.5 text-left font-semibold">
                  Match dates covered
                </th>
              </tr>
            </thead>
            <tbody>
              {data.players.map((s) => (
                <tr key={s.player.id} className="border-b border-slate-100">
                  <th scope="row" className="px-2 py-1.5 text-left font-medium">
                    <Link
                      className="text-pitch-800 underline"
                      to={`/players/${s.player.id}?format=${data.filters.format}`}
                    >
                      {s.player.name}
                    </Link>
                  </th>
                  <td className="px-2 py-1.5 text-right">{s.sample.matches}</td>
                  <td className="px-2 py-1.5 text-right">{s.sample.batting_innings}</td>
                  <td className="px-2 py-1.5 text-right">{s.sample.bowling_innings}</td>
                  <td className="px-2 py-1.5">
                    {dateRange(s.sample.first_match_date, s.sample.last_match_date)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <MetricTable title="Batting" rows={rows.batting} sides={data.players} />
        </Card>
        <Card>
          <MetricTable title="Bowling" rows={rows.bowling} sides={data.players} />
        </Card>
      </div>
      {rows.fielding.length > 0 && (
        <Card>
          <MetricTable title="Fielding" rows={rows.fielding} sides={data.players} />
        </Card>
      )}
      {!a.fielding && (
        <p className="text-sm text-slate-600">
          {text(null)} Fielding is not phase-specific, so it is not shown for phase comparisons.
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <ComparisonChart
            title="Batting rates"
            description="Average and strike rate. A missing bar means the value is not available (e.g. no dismissals), not zero."
            sides={data.players}
            metrics={[
              { label: "Average", values: [a.batting.average, b.batting.average] },
              { label: "Strike rate", values: [a.batting.strike_rate, b.batting.strike_rate] },
            ]}
          />
        </Card>
        <Card>
          <ComparisonChart
            title="Bowling rates"
            description="Economy (runs per over) and average (runs per wicket); lower is better. A missing bar means not available."
            sides={data.players}
            metrics={[
              { label: "Economy", values: [a.bowling.economy, b.bowling.economy] },
              { label: "Average", values: [a.bowling.average, b.bowling.average] },
            ]}
          />
        </Card>
      </div>
    </div>
  );
}
