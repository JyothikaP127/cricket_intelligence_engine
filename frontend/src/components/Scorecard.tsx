import { Link } from "react-router";

import type { InningsScorecard, PlayerRef } from "../api/endpoints";
import { dismissalText, num, text } from "../lib/format";

function PlayerLink({ player }: { player: PlayerRef }) {
  return (
    <Link
      className="font-medium text-pitch-800 underline-offset-2 hover:underline"
      to={`/players/${player.id}`}
    >
      {player.name}
    </Link>
  );
}

const th = "px-2 py-1.5 text-left font-semibold";
const thNum = "px-2 py-1.5 text-right font-semibold";
const td = "px-2 py-1.5";
const tdNum = "px-2 py-1.5 text-right";

/** One innings: batting, extras and total, did not bat, fall of wickets, bowling. */
export default function Scorecard({ card }: { card: InningsScorecard }) {
  const title = `${card.batting_team.name} — ${card.is_super_over ? "Super over" : `Innings ${card.innings_number}`}`;
  const headingId = `innings-${card.innings_number}`;
  return (
    <section
      aria-labelledby={headingId}
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={headingId} className="text-lg font-semibold">
          {title}
          {card.is_super_over && (
            <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium text-amber-900">
              not in player records
            </span>
          )}
        </h2>
        <p className="text-lg font-bold">
          {card.total}/{card.wickets}
          <span className="ml-2 text-sm font-normal text-slate-600">
            ({card.overs} overs{card.run_rate !== null ? `, RR ${num(card.run_rate)}` : ""})
            {card.declared ? " declared" : ""}
            {card.forfeited ? " forfeited" : ""}
          </span>
        </p>
      </div>
      {card.target_runs !== null && (
        <p className="mb-2 text-sm text-slate-600">
          Target {card.target_runs}
          {card.target_overs !== null ? ` from ${card.target_overs} overs` : ""}
        </p>
      )}

      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] text-sm">
          <caption className="sr-only">Batting, {title}</caption>
          <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
            <tr>
              <th scope="col" className={th}>
                Batter
              </th>
              <th scope="col" className={th}>
                Dismissal
              </th>
              <th scope="col" className={thNum}>
                R
              </th>
              <th scope="col" className={thNum}>
                B
              </th>
              <th scope="col" className={thNum}>
                4s
              </th>
              <th scope="col" className={thNum}>
                6s
              </th>
              <th scope="col" className={thNum}>
                SR
              </th>
            </tr>
          </thead>
          <tbody>
            {card.batting.map((row) => (
              <tr key={row.player.id} className="border-b border-slate-100">
                <th scope="row" className={`${td} text-left font-normal`}>
                  <PlayerLink player={row.player} />
                </th>
                <td className={`${td} text-slate-700`}>{dismissalText(row)}</td>
                <td className={`${tdNum} font-semibold`}>{row.runs}</td>
                <td className={tdNum}>{row.balls_faced}</td>
                <td className={tdNum}>{row.fours}</td>
                <td className={tdNum}>{row.sixes}</td>
                <td className={tdNum}>{num(row.strike_rate)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-b border-slate-100">
              <th scope="row" className={`${td} text-left`}>
                Extras
              </th>
              <td className={`${td} text-slate-700`} colSpan={5}>
                {`b ${card.extras.byes}, lb ${card.extras.legbyes}, w ${card.extras.wides}, nb ${card.extras.noballs}, pen ${card.extras.penalty}`}
                {card.penalty_runs_pre
                  ? `; ${card.penalty_runs_pre} penalty runs before the innings`
                  : ""}
                {card.penalty_runs_post
                  ? `; ${card.penalty_runs_post} penalty runs after the innings`
                  : ""}
              </td>
              <td className={`${tdNum} font-semibold`}>{card.extras.total}</td>
            </tr>
            <tr>
              <th scope="row" className={`${td} text-left`}>
                Total
              </th>
              <td className={td} colSpan={5}>
                {card.wickets} wickets, {card.overs} overs
              </td>
              <td className={`${tdNum} font-bold`}>{card.total}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      {card.did_not_bat.length > 0 && (
        <p className="mt-3 text-sm">
          <span className="font-medium">Did not bat: </span>
          {card.did_not_bat.map((p, i) => (
            <span key={p.id}>
              {i > 0 && ", "}
              <PlayerLink player={p} />
            </span>
          ))}
        </p>
      )}

      {card.fall_of_wickets.length > 0 && (
        <div className="mt-3 text-sm">
          <h3 className="font-medium">Fall of wickets</h3>
          <ol className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-slate-700">
            {card.fall_of_wickets.map((f) => (
              <li key={f.wicket_number}>
                {f.wicket_number}-{f.score} ({f.player.name}, {f.over} ov)
              </li>
            ))}
          </ol>
        </div>
      )}

      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[32rem] text-sm">
          <caption className="sr-only">Bowling, {title}</caption>
          <thead className="border-b border-pitch-100 bg-pitch-50 text-pitch-950">
            <tr>
              <th scope="col" className={th}>
                Bowler
              </th>
              <th scope="col" className={thNum}>
                O
              </th>
              <th scope="col" className={thNum}>
                M
              </th>
              <th scope="col" className={thNum}>
                R
              </th>
              <th scope="col" className={thNum}>
                W
              </th>
              <th scope="col" className={thNum}>
                Econ
              </th>
              <th scope="col" className={thNum}>
                Wd
              </th>
              <th scope="col" className={thNum}>
                Nb
              </th>
            </tr>
          </thead>
          <tbody>
            {card.bowling.map((row) => (
              <tr key={row.player.id} className="border-b border-slate-100">
                <th scope="row" className={`${td} text-left font-normal`}>
                  <PlayerLink player={row.player} />
                </th>
                <td className={tdNum}>{row.overs}</td>
                <td className={tdNum}>{row.maidens}</td>
                <td className={tdNum}>{row.runs_conceded}</td>
                <td className={`${tdNum} font-semibold`}>{row.wickets}</td>
                <td className={tdNum}>{num(row.economy)}</td>
                <td className={tdNum}>{row.wides}</td>
                <td className={tdNum}>{row.noballs}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {card.bowling.length === 0 && (
          <p className="text-sm text-slate-600">{text(null)} No deliveries recorded.</p>
        )}
      </div>
    </section>
  );
}
