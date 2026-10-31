import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import type {
  ApiFormat,
  MatchupBatting,
  MatchupBowling,
  MatchupDismissals,
  MatchupMatch,
  MatchupResponse,
  Phase,
  PlayerPhoto,
  PlayerRef,
  StatsFilters,
} from "../api/endpoints";
import { api } from "../api/endpoints";
import CompareModeSwitch from "../components/CompareModeSwitch";
import EntityPicker, { type PickerOption } from "../components/EntityPicker";
import { DateRangeFields, FormatSelect, coverageBounds } from "../components/Filters";
import PlayerAvatar, { PhotoCredit } from "../components/PlayerAvatar";
import { searchPlayerOptions, searchTeamOptions, searchVenueOptions } from "../components/pickers";
import {
  Card,
  EmptyState,
  ErrorState,
  FormatChip,
  Loading,
  Notice,
  PageHeader,
  StatTile,
  buttonClass,
  inputClass,
  labelClass,
} from "../components/ui";
import { dateRangeError, isFormat, isPhase, keyOf, positiveInt, validDate } from "../lib/filters";
import {
  FIRST_IPL_SEASON,
  date,
  dateRange,
  formatLabel,
  int,
  iplSeasons,
  num,
  percent,
} from "../lib/format";
import { useApi } from "../lib/useApi";
import { PLAYER_ID, usePlayerOption } from "../lib/usePlayerOption";

/** Filters for one batter v bowler request (names match the API's query parameters). */
export interface MatchupFilters extends StatsFilters {
  format: ApiFormat;
  phase?: Phase;
}

export function readMatchupFilters(params: URLSearchParams): MatchupFilters {
  const format = params.get("format");
  const fmt: ApiFormat = isFormat(format) ? format : "test";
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

/** Validation before any request: a valid batter and a different valid bowler. */
export function matchupProblem(
  batter: string | null,
  bowler: string | null,
  filters: MatchupFilters,
): string | null {
  if (!batter || !bowler) return "Choose a batter and a bowler.";
  if (!PLAYER_ID.test(batter) || !PLAYER_ID.test(bowler))
    return "One of the selected player IDs is not valid.";
  if (batter === bowler)
    return "Choose two different players — the batter cannot also be the bowler.";
  return dateRangeError(filters.from, filters.to);
}

const KIND_LABELS: Record<string, string> = { lbw: "LBW" };

/** "caught and bowled" -> "Caught and bowled" (presentation only). */
export function kindLabel(kind: string): string {
  return KIND_LABELS[kind] ?? kind.charAt(0).toUpperCase() + kind.slice(1);
}

/** Whether (and how) the bowler dismissed the batter in one match or innings. */
export function dismissedText(d: MatchupDismissals): string {
  const credited = Object.entries(d.by_kind).map(([k, n]) =>
    n > 1 ? `${kindLabel(k)} ×${n}` : kindLabel(k),
  );
  const other = Object.keys(d.not_credited).map((k) => `${kindLabel(k)} (not credited)`);
  if (credited.length) return [...credited, ...other].join(", ");
  return other.length ? `No — ${other.join(", ")}` : "No";
}

export default function BatterVsBowler() {
  const [params, setParams] = useSearchParams();
  const submitted = readMatchupFilters(params);
  const urlBatter = params.get("batter");
  const urlBowler = params.get("bowler");
  const fromUrlBatter = usePlayerOption(urlBatter);
  const fromUrlBowler = usePlayerOption(urlBowler);

  // Draft state edited by the form; only "Show matchup" writes it to the URL (and requests).
  const [pickBatter, setPickBatter] = useState<PickerOption | null | undefined>(undefined);
  const [pickBowler, setPickBowler] = useState<PickerOption | null | undefined>(undefined);
  const [draft, setDraft] = useState<MatchupFilters>(submitted);
  const [pickOpponent, setOpponent] = useState<PickerOption | null | undefined>(undefined);
  const [pickVenue, setVenue] = useState<PickerOption | null | undefined>(undefined);
  const batter = pickBatter === undefined ? fromUrlBatter : pickBatter;
  const bowler = pickBowler === undefined ? fromUrlBowler : pickBowler;

  const draftProblem = matchupProblem(batter?.id ?? null, bowler?.id ?? null, draft);
  const submittedProblem = matchupProblem(urlBatter, urlBowler, submitted);
  const result = useApi(
    submittedProblem ? null : keyOf("matchup", urlBatter, urlBowler, submitted),
    (signal) => api.matchup(urlBatter!, urlBowler!, submitted, signal),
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
    if (draftProblem || !batter || !bowler) return;
    const next = new URLSearchParams();
    next.set("mode", "matchup");
    next.set("batter", batter.id);
    next.set("bowler", bowler.id);
    const filters: MatchupFilters = {
      ...draft,
      opponent: opponent ? Number(opponent.id) : undefined,
      venue: venue ? Number(venue.id) : undefined,
    };
    for (const [k, v] of Object.entries(filters))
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
        title="Batter vs Bowler"
        subtitle="Every ball one bowler bowled to one batter, in a single format."
        crumbs={[{ label: "Home", to: "/" }, { label: "Compare" }]}
      />
      <CompareModeSwitch mode="matchup" />
      <form
        onSubmit={submit}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        aria-describedby="matchup-help"
      >
        <p id="matchup-help" className="text-sm text-slate-600">
          Choose a batter, a bowler and one format. IPL figures are always kept separate from
          international matches.
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          <EntityPicker
            label="Batter"
            placeholder="Search a batter"
            search={searchPlayerOptions}
            value={batter}
            onChange={setPickBatter}
            disabledIds={bowler ? [bowler.id] : []}
          />
          <EntityPicker
            label="Bowler"
            placeholder="Search a bowler"
            search={searchPlayerOptions}
            value={bowler}
            onChange={setPickBowler}
            disabledIds={batter ? [batter.id] : []}
          />
        </div>
        <fieldset className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <legend className="mb-2 text-sm font-semibold text-slate-800">Filters</legend>
          <FormatSelect
            id="matchup-format"
            value={draft.format}
            onChange={(v) => setFormat(v as ApiFormat)}
          />
          {draft.format === "ipl" && (
            <div>
              <label htmlFor="matchup-season" className={labelClass}>
                IPL season
              </label>
              <select
                id="matchup-season"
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
              idPrefix="matchup-date"
              from={draft.from}
              to={draft.to}
              error={dateRangeError(draft.from, draft.to)}
              bounds={coverageBounds(result.data?.coverage, draft.format)}
              onChange={(r) => setDraft((d) => ({ ...d, ...r }))}
            />
          )}
          <div>
            <label htmlFor="matchup-innings" className={labelClass}>
              Innings
            </label>
            <select
              id="matchup-innings"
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
            <label htmlFor="matchup-phase" className={labelClass}>
              Phase
            </label>
            <select
              id="matchup-phase"
              className={inputClass}
              value={draft.phase ?? ""}
              disabled={draft.format === "test"}
              aria-describedby="matchup-phase-hint"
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
            <p id="matchup-phase-hint" className="mt-1 text-xs text-slate-600">
              {draft.format === "test"
                ? "Not available for Tests."
                : draft.format === "odi"
                  ? "Overs 1–10 / 11–40 / 41–50."
                  : "Overs 1–6 / 7–15 / 16–20."}
            </p>
          </div>
          <EntityPicker
            label="Bowler's team (optional)"
            placeholder="Search a team"
            search={searchTeamOptions}
            value={opponent}
            onChange={setOpponent}
            minChars={2}
            hint="The batter's opponent, e.g. one IPL franchise."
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
        {draftProblem && (batter || bowler) && (
          <p role="alert" className="text-sm text-red-800">
            {draftProblem}
          </p>
        )}
        <button type="submit" className={buttonClass} disabled={Boolean(draftProblem)}>
          Show matchup
        </button>
      </form>

      {!urlBatter && !urlBowler && (
        <EmptyState title="Pick a batter and a bowler">
          Their head-to-head record appears here, with every match they met in.
        </EmptyState>
      )}
      {(urlBatter || urlBowler) && submittedProblem && (
        <Notice tone="warning">{submittedProblem}</Notice>
      )}
      {result.status === "loading" && !result.data && (
        <Loading label="Loading the matchup" rows={8} />
      )}
      {result.status === "error" && <ErrorState error={result.error} onRetry={result.retry} />}
      {result.data && result.status !== "error" && (
        // While new filters load, the previous result stays visible but is marked as out of date.
        <div className="space-y-3">
          {result.status === "loading" && (
            <p role="status" className="text-sm font-semibold text-slate-700">
              Updating the matchup…
            </p>
          )}
          <div
            aria-busy={result.status === "loading"}
            className={result.status === "loading" ? "opacity-50 transition-opacity" : undefined}
          >
            <MatchupResult data={result.data} />
          </div>
        </div>
      )}
    </div>
  );
}

function Side({
  player,
  photo,
  position,
  format,
  reverse,
}: {
  player: PlayerRef;
  photo: PlayerPhoto | null | undefined;
  position: string;
  format: string;
  reverse?: boolean;
}) {
  return (
    <div
      className={`flex items-center gap-4 rounded-2xl bg-gradient-to-br p-4 shadow-sm ring-1 sm:p-5 ${
        reverse
          ? "order-3 from-sky-50 to-white ring-sky-200 sm:flex-row-reverse sm:text-right"
          : "order-1 from-pitch-50 to-white ring-pitch-200"
      }`}
    >
      <PlayerAvatar id={player.id} name={player.name} photo={photo} size="lg" />
      <div className="min-w-0">
        <p className="text-xs font-semibold tracking-wide text-slate-600 uppercase">{position}</p>
        <h2 className="truncate text-xl font-extrabold text-pitch-950">
          <Link className="hover:underline" to={`/players/${player.id}?format=${format}`}>
            {player.name}
          </Link>
        </h2>
        {photo && <PhotoCredit photo={photo} className="mt-1" />}
      </div>
    </div>
  );
}

function AppliedMatchupFilters({ data }: { data: MatchupResponse }) {
  const f = data.filters;
  const items = [
    ...(f.season ? [["Season", String(f.season)]] : []),
    ["Dates", f.from || f.to ? dateRange(f.from ?? null, f.to ?? null) : "All imported dates"],
    ["Bowler's team", f.opponent?.name ?? "Any"],
    ["Venue", f.venue ? `${f.venue.name}${f.venue.city ? `, ${f.venue.city}` : ""}` : "Any"],
    ["Innings", f.innings ? String(f.innings) : "Any"],
    ["Phase", f.phase ?? "Whole innings"],
  ];
  return (
    <div>
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold tracking-wide text-slate-600 uppercase">
        Filters applied <FormatChip format={f.format} />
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
        Dates are match start dates ({f.date_rule}). Super overs are never counted.
      </p>
    </div>
  );
}

type Row = { label: string; value: string; note?: string };

function FigureTable({ caption, rows }: { caption: string; rows: Row[] }) {
  return (
    <table className="w-full text-sm">
      <caption className="mb-3 text-left font-display text-lg font-bold text-pitch-950">
        {caption}
      </caption>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label} className="border-b border-slate-100 hover:bg-cream-100/70">
            <th scope="row" className="px-2 py-1.5 text-left font-medium">
              {r.label}
              {r.note && <span className="block text-xs font-normal text-slate-600">{r.note}</span>}
            </th>
            <td className="px-2 py-1.5 text-right font-semibold text-slate-900">{r.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function battingRows(b: MatchupBatting): Row[] {
  return [
    { label: "Runs", value: int(b.runs), note: "Off the bat (byes and leg-byes excluded)" },
    { label: "Balls faced", value: int(b.balls_faced), note: "Wides are not balls faced" },
    { label: "Strike rate", value: num(b.strike_rate), note: "Runs per 100 balls" },
    { label: "4s / 6s", value: `${int(b.fours)} / ${int(b.sixes)}` },
    { label: "Dot balls", value: int(b.dots), note: "Balls faced with no run off the bat" },
    { label: "Dot-ball %", value: percent(b.dot_ball_percentage) },
    { label: "Average", value: num(b.average), note: "Runs per dismissal by this bowler" },
  ];
}

function bowlingRows(b: MatchupBowling): Row[] {
  const x = b.extras_not_charged;
  return [
    { label: "Overs", value: b.overs, note: `${int(b.legal_balls)} legal balls` },
    { label: "Deliveries", value: int(b.deliveries), note: "Including wides and no-balls" },
    { label: "Runs conceded", value: int(b.runs_conceded), note: "Off the bat + wides + no-balls" },
    { label: "Wickets", value: int(b.wickets), note: "Dismissals credited to the bowler" },
    { label: "Economy", value: num(b.economy), note: "Runs per over" },
    { label: "Average", value: num(b.average), note: "Runs per wicket" },
    { label: "Strike rate", value: num(b.strike_rate, 1), note: "Balls per wicket" },
    { label: "Wides / no-balls", value: `${int(b.wides)} / ${int(b.noballs)}` },
    { label: "Dot balls", value: `${int(b.dots)} (${percent(b.dot_ball_percentage)})` },
    {
      label: "Not charged to the bowler",
      value: `${int(x.byes)} / ${int(x.legbyes)} / ${int(x.penalty_runs)}`,
      note: "Byes / leg-byes / penalty runs",
    },
  ];
}

function Dismissals({ data }: { data: MatchupResponse }) {
  const d = data.dismissals;
  const credited = Object.entries(d.by_kind);
  const other = Object.entries(d.not_credited);
  return (
    <Card title="Dismissals">
      <p className="text-slate-700">
        <span className="font-display text-3xl font-bold text-pitch-950">
          {int(d.credited_to_bowler)}
        </span>{" "}
        {d.credited_to_bowler === 1 ? "time" : "times"} {data.bowler.name} dismissed{" "}
        {data.batter.name}.
      </p>
      {credited.length > 0 && (
        <ul aria-label="Dismissals by kind" className="mt-3 flex flex-wrap gap-2 text-sm">
          {credited.map(([kind, n]) => (
            <li key={kind} className="rounded-full bg-ball-50 px-3 py-1 ring-1 ring-ball-100">
              <span className="text-slate-700">{kindLabel(kind)}: </span>
              <span className="font-semibold text-slate-900">{n}</span>
            </li>
          ))}
        </ul>
      )}
      {other.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-slate-800">
            Other dismissals on these deliveries (not the bowler&apos;s wickets)
          </h3>
          <ul aria-label="Dismissals not credited to the bowler" className="mt-1 text-sm">
            {other.map(([kind, n]) => (
              <li key={kind}>
                {kindLabel(kind)}: {n}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="mt-4 text-xs text-slate-600">
        Only bowled, caught, caught and bowled, LBW, stumped and hit wicket are credited to the
        bowler. Run outs and other dismissals are never counted as wickets.
      </p>
    </Card>
  );
}

function SampleCard({ data }: { data: MatchupResponse }) {
  const s = data.sample;
  const items: [string, string][] = [
    ["Matches", int(s.matches)],
    ["Innings", int(s.innings)],
    ["Balls faced", int(s.balls_faced)],
    ["Deliveries", int(s.deliveries)],
    ["Match dates", dateRange(s.first_match_date, s.last_match_date)],
    ["Super-over balls (not counted)", int(s.super_over_deliveries_excluded)],
  ];
  return (
    <Card title="Sample size">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {items.map(([k, v]) => (
          <div key={k}>
            <dt className="text-slate-600">{k}</dt>
            <dd className="font-semibold text-slate-900">{v}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

const th = "px-2 py-1.5 font-semibold";
const td = "px-2 py-1.5";

function MatchTable({ matches }: { matches: MatchupMatch[] }) {
  return (
    <div className="hidden overflow-x-auto md:block">
      <table className="w-full text-sm">
        <caption className="sr-only">
          Batter v bowler in each match, one row per innings, newest first
        </caption>
        <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
          <tr>
            <th scope="col" className={`${th} text-left`}>
              Match
            </th>
            <th scope="col" className={`${th} text-right`}>
              Inns
            </th>
            <th scope="col" className={`${th} text-right`}>
              Runs
            </th>
            <th scope="col" className={`${th} text-right`}>
              Balls
            </th>
            <th scope="col" className={`${th} text-right`}>
              SR
            </th>
            <th scope="col" className={`${th} text-right`}>
              4s
            </th>
            <th scope="col" className={`${th} text-right`}>
              6s
            </th>
            <th scope="col" className={`${th} text-right`}>
              Dots
            </th>
            <th scope="col" className={`${th} text-right`}>
              Overs
            </th>
            <th scope="col" className={`${th} text-right`}>
              Conceded
            </th>
            <th scope="col" className={`${th} text-left`}>
              Dismissed by bowler
            </th>
          </tr>
        </thead>
        <tbody>
          {matches.flatMap((m) =>
            m.innings.map((line, i) => (
              <tr
                key={`${m.match_id}-${line.innings_number}`}
                className="border-b border-slate-100"
              >
                {i === 0 && (
                  <th
                    scope="row"
                    rowSpan={m.innings.length}
                    className={`${td} text-left align-top font-normal`}
                  >
                    <Link
                      to={`/matches/${m.match_id}`}
                      className="font-medium text-pitch-800 underline"
                    >
                      {m.batting_team.name} v {m.bowling_team.name}
                    </Link>
                    <span className="block text-xs text-slate-600">
                      {date(m.start_date)}
                      {m.venue ? ` · ${m.venue.name}` : ""}
                    </span>
                  </th>
                )}
                <td className={`${td} text-right`}>{line.innings_number}</td>
                <td className={`${td} text-right font-semibold`}>{int(line.batting.runs)}</td>
                <td className={`${td} text-right`}>{int(line.batting.balls_faced)}</td>
                <td className={`${td} text-right`}>{num(line.batting.strike_rate)}</td>
                <td className={`${td} text-right`}>{int(line.batting.fours)}</td>
                <td className={`${td} text-right`}>{int(line.batting.sixes)}</td>
                <td className={`${td} text-right`}>{int(line.batting.dots)}</td>
                <td className={`${td} text-right`}>{line.bowling.overs}</td>
                <td className={`${td} text-right`}>{int(line.bowling.runs_conceded)}</td>
                <td className={td}>{dismissedText(line.dismissals)}</td>
              </tr>
            )),
          )}
        </tbody>
      </table>
    </div>
  );
}

/** Phones: one card per match instead of a wide table. */
function MatchCards({ matches }: { matches: MatchupMatch[] }) {
  return (
    <ol className="space-y-3 md:hidden" aria-label="Matches (newest first)">
      {matches.map((m) => (
        <li key={m.match_id} className="rounded-xl p-3 ring-1 ring-slate-200">
          <Link to={`/matches/${m.match_id}`} className="font-medium text-pitch-800 underline">
            {m.batting_team.name} v {m.bowling_team.name}
          </Link>
          <p className="text-xs text-slate-600">
            {date(m.start_date)}
            {m.venue ? ` · ${m.venue.name}` : ""}
          </p>
          <ul className="mt-2 space-y-1 text-sm">
            {m.innings.map((line) => (
              <li key={line.innings_number}>
                <span className="font-semibold text-slate-900">
                  Inns {line.innings_number}: {int(line.batting.runs)} off{" "}
                  {int(line.batting.balls_faced)}
                </span>
                <span className="text-slate-700">
                  {" "}
                  · SR {num(line.batting.strike_rate)} · {int(line.batting.fours)}×4{" "}
                  {int(line.batting.sixes)}×6 · {line.bowling.overs} ov,{" "}
                  {int(line.bowling.runs_conceded)} conceded · Dismissed:{" "}
                  {dismissedText(line.dismissals)}
                </span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

export function MatchupResult({ data }: { data: MatchupResponse }) {
  const format = data.filters.format;
  return (
    <div className="space-y-4">
      <section
        aria-label="Batter and bowler"
        className="relative grid items-stretch gap-3 sm:grid-cols-[1fr_auto_1fr]"
      >
        <Side player={data.batter} photo={data.batter_photo} position="Batter" format={format} />
        <div aria-hidden="true" className="order-2 -my-2 flex items-center justify-center sm:my-0">
          <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-ball-500 to-ball-700 font-display text-lg font-extrabold text-white shadow-lg ring-4 ring-white">
            v
          </span>
        </div>
        <Side
          player={data.bowler}
          photo={data.bowler_photo}
          position="Bowler"
          format={format}
          reverse
        />
      </section>
      <Card>
        <AppliedMatchupFilters data={data} />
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
      <dl aria-label="Key figures" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <StatTile label="Runs" value={int(data.batting.runs)} accent={0} />
        <StatTile label="Balls faced" value={int(data.batting.balls_faced)} accent={1} />
        <StatTile label="Strike rate" value={num(data.batting.strike_rate)} accent={2} />
        <StatTile label="Dismissals" value={int(data.dismissals.credited_to_bowler)} accent={3} />
        <StatTile label="Economy" value={num(data.bowling.economy)} accent={4} />
        <StatTile label="Matches" value={int(data.sample.matches)} accent={5} />
      </dl>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <FigureTable
            caption={`Batting: ${data.batter.name} off ${data.bowler.name}`}
            rows={battingRows(data.batting)}
          />
        </Card>
        <Card>
          <FigureTable
            caption={`Bowling: ${data.bowler.name} to ${data.batter.name}`}
            rows={bowlingRows(data.bowling)}
          />
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Dismissals data={data} />
        <SampleCard data={data} />
      </div>
      <Card title="Match by match">
        {data.matches.length === 0 ? (
          <p className="text-sm text-slate-600">
            {data.bowler.name} did not bowl to {data.batter.name} in any {formatLabel(format)} match
            matching these filters.
          </p>
        ) : (
          <>
            <MatchTable matches={data.matches} />
            <MatchCards matches={data.matches} />
          </>
        )}
      </Card>
    </div>
  );
}
