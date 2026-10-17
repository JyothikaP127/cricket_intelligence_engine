import { useState } from "react";
import { Link } from "react-router";

import type { ApiFormat, SimilarPlayersResponse, SimilarityProfile } from "../api/endpoints";
import { api } from "../api/endpoints";
import { keyOf } from "../lib/filters";
import { date, formatLabel, int, num } from "../lib/format";
import PlayerAvatar, { photoTitle } from "./PlayerAvatar";
import { useApi } from "../lib/useApi";
import { EmptyState, ErrorState, Loading, Notice, inputClass, labelClass } from "./ui";

const PROFILE_LABELS: Record<SimilarityProfile, string> = {
  batting: "Batting",
  bowling: "Bowling",
  allround: "All-round",
};

function sampleText(s: SimilarPlayersResponse["sample"], profile: SimilarityProfile): string {
  const batting = `${int(s.batting_innings)} inns, ${int(s.balls_faced)} balls faced, ${int(s.dismissals)} outs`;
  const bowling = `${int(s.bowling_innings)} inns, ${int(s.legal_balls_bowled)} balls bowled, ${int(s.wickets)} wkts`;
  const parts = [`${int(s.matches)} matches`];
  if (profile !== "bowling") parts.push(`batting: ${batting}`);
  if (profile !== "batting") parts.push(`bowling: ${bowling}`);
  return parts.join(" · ");
}

/** Explainable similar players for one format (GET /players/{id}/similar). */
export default function SimilarPlayers({
  playerId,
  format,
}: {
  playerId: string;
  format: ApiFormat;
}) {
  const [profile, setProfile] = useState<SimilarityProfile | undefined>(undefined);
  const similar = useApi(keyOf("similar", playerId, format, profile), (signal) =>
    api.similarPlayers(playerId, { format, profile, limit: 10 }, signal),
  );

  if (similar.status === "error")
    return <ErrorState error={similar.error} onRetry={similar.retry} />;
  if (!similar.data) return <Loading label="Finding similar players" rows={5} />;
  const d = similar.data;
  const profiles = Array.from(new Set<SimilarityProfile>([d.profile, ...d.available_profiles]));

  return (
    <div className="space-y-4">
      <Notice tone="info">
        Compares {formatLabel(d.format)} {PROFILE_LABELS[d.profile].toLowerCase()} profiles using
        all imported {formatLabel(d.format)} matches (date filters are not applied). Similarity
        describes recorded statistics only; it is not a prediction and does not mean equal ability.
      </Notice>

      {d.features_stale && (
        <Notice tone="warning">
          These similarity results are out of date: matches have been imported since the similarity
          data was built ({date(d.features_built_at.slice(0, 10))}), so recent matches are not
          reflected. They will refresh when the data is rebuilt.
        </Notice>
      )}

      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="similar-profile" className={labelClass}>
            Compare as
          </label>
          <select
            id="similar-profile"
            className={inputClass}
            value={d.profile}
            onChange={(e) => setProfile(e.target.value as SimilarityProfile)}
          >
            {profiles.map((p) => (
              <option key={p} value={p}>
                {PROFILE_LABELS[p]}
              </option>
            ))}
          </select>
        </div>
        <p className="text-sm text-slate-600">
          {d.player.name}: {sampleText(d.sample, d.profile)}
        </p>
      </div>

      {!d.eligible ? (
        <EmptyState
          title={`Not enough ${formatLabel(d.format)} data for a ${PROFILE_LABELS[d.profile].toLowerCase()} comparison`}
        >
          <ul className="mt-2 list-disc pl-5 text-left">
            {d.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          <p className="mt-2">
            Minimum samples keep tiny samples from producing misleading matches.
          </p>
        </EmptyState>
      ) : d.results.length === 0 ? (
        <EmptyState title="No comparable players found">
          No other player in this format meets the same minimum sample with enough shared metrics.
        </EmptyState>
      ) : (
        <ol className="space-y-3" aria-label="Similar players">
          {d.results.map((r) => (
            <li
              key={r.player.id}
              className="rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200/80 transition hover:shadow-md hover:ring-pitch-200 sm:p-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex min-w-0 items-center gap-3">
                  <span className="relative" title={photoTitle(r.photo)}>
                    <PlayerAvatar id={r.player.id} name={r.player.name} photo={r.photo} size="md" />
                    <span className="absolute -top-1 -left-1 inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-sun-300 px-1 text-xs font-bold text-sun-900 ring-2 ring-white">
                      #{r.rank}
                    </span>
                  </span>
                  <Link
                    className="truncate font-display text-lg font-bold text-pitch-900 hover:underline"
                    to={`/players/${r.player.id}?format=${d.format}&tab=similar`}
                  >
                    {r.player.name}
                  </Link>
                </div>
                <div className="w-full text-sm sm:w-56">
                  <p>
                    <span className="font-semibold text-pitch-950">
                      Similarity {num(r.similarity_score, 1)}
                    </span>
                    <span className="text-slate-600">
                      {" "}
                      / 100 · typical gap {num(r.rms_difference, 2)} SD
                    </span>
                  </p>
                  <div aria-hidden="true" className="mt-1.5 h-2 rounded-full bg-slate-100">
                    <div
                      className="h-2 rounded-full bg-gradient-to-r from-sky-400 via-pitch-500 to-pitch-700"
                      style={{ width: `${Math.max(0, Math.min(100, r.similarity_score))}%` }}
                    />
                  </div>
                </div>
              </div>
              <p className="mt-1 text-sm text-slate-700">{r.explanation}</p>
              <p className="mt-1 text-xs text-slate-600">{sampleText(r.sample, d.profile)}</p>
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer font-semibold text-pitch-800">
                  Metric by metric
                </summary>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-sm">
                    <caption className="sr-only">
                      {d.player.name} compared with {r.player.name}
                    </caption>
                    <thead className="border-b border-slate-200 text-left">
                      <tr>
                        <th scope="col" className="py-1 pr-3">
                          Metric
                        </th>
                        <th scope="col" className="py-1 pr-3 text-right">
                          {d.player.name}
                        </th>
                        <th scope="col" className="py-1 pr-3 text-right">
                          {r.player.name}
                        </th>
                        <th scope="col" className="py-1 text-right">
                          Gap (SD)
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.metrics.map((m) => (
                        <tr key={m.key} className="border-b border-slate-100">
                          <th scope="row" className="py-1 pr-3 text-left font-normal">
                            {m.label}
                          </th>
                          <td className="py-1 pr-3 text-right">{num(m.player_value, 1)}</td>
                          <td className="py-1 pr-3 text-right">{num(m.similar_player_value, 1)}</td>
                          <td className="py-1 text-right">{num(m.z_difference, 2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </li>
          ))}
        </ol>
      )}

      <details className="rounded-2xl bg-white/90 p-4 text-sm shadow-sm ring-1 ring-slate-200/80">
        <summary className="cursor-pointer font-semibold text-pitch-900">
          How similarity is calculated
        </summary>
        <p className="mt-2 text-slate-700">{d.method}</p>
        <p className="mt-2 text-slate-700">
          A score of 100 means an identical standardised profile; about 61 means the metrics differ
          by half a standard deviation on average, about 37 by one. Pool: {int(d.pool_size)}{" "}
          eligible {formatLabel(d.format)} players. Minimum sample: {d.minimum_sample.innings}{" "}
          innings
          {d.profile !== "bowling" &&
            `, ${d.minimum_sample.batting_balls} balls faced, ${d.minimum_sample.dismissals} dismissals`}
          {d.profile !== "batting" &&
            `, ${d.minimum_sample.bowling_balls} balls bowled, ${d.minimum_sample.wickets} wickets`}
          .
        </p>
        <p className="mt-2 text-slate-700">{d.interpretation}</p>
        <p className="mt-2 text-xs text-slate-600">
          Features built {date(d.features_built_at.slice(0, 10))}
          {d.features_stale && " — matches have been imported since, so results may be out of date"}
          .
        </p>
      </details>
    </div>
  );
}
