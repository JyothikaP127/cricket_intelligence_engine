import { Link, useParams } from "react-router";

import { api } from "../api/endpoints";
import Scorecard from "../components/Scorecard";
import { Card, EmptyState, ErrorState, Loading, Notice, PageHeader } from "../components/ui";
import { keyOf } from "../lib/filters";
import { dateRange, formatLabel, text } from "../lib/format";
import { useApi } from "../lib/useApi";

export default function MatchDetailPage() {
  const { matchId = "" } = useParams();
  const match = useApi(keyOf("match", matchId), (signal) => api.match(matchId, signal));

  if (match.status === "error") {
    return (
      <div>
        <PageHeader
          title="Match"
          crumbs={[{ label: "Matches", to: "/matches" }, { label: matchId }]}
        />
        <ErrorState error={match.error} onRetry={match.retry} />
      </div>
    );
  }
  if (!match.data) return <Loading label="Loading match" rows={8} />;
  const m = match.data;
  const title = m.teams.map((t) => t.name).join(" v ");
  const noPlay = m.innings.length === 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title={title}
        subtitle={`${formatLabel(m.format)} · ${dateRange(m.start_date, m.end_date)}${m.event_name ? ` · ${m.event_name}` : ""}`}
        crumbs={[{ label: "Matches", to: "/matches" }, { label: title }]}
      />
      <Card>
        <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-slate-600">Result</dt>
            <dd className="font-semibold text-slate-900">{m.result}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Venue</dt>
            <dd>
              {text(m.venue?.name)}
              {m.city ? `, ${m.city}` : m.venue ? "" : ""}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Toss</dt>
            <dd>
              {m.toss_winner
                ? `${m.toss_winner.name}, chose to ${m.toss_decision ?? "—"}`
                : text(null)}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Season</dt>
            <dd>
              {m.season}
              {m.event_match_number ? ` · match ${m.event_match_number}` : ""}
            </dd>
          </div>
        </dl>
        {m.outcome_method && (
          <p className="mt-3 text-sm text-slate-700">
            Result decided by method: {m.outcome_method}.
          </p>
        )}
      </Card>

      {m.outcome_result === "no result" && (
        <Notice tone="warning">
          This match ended without a result. Deliveries that were bowled still count in player
          statistics.
        </Notice>
      )}
      {noPlay && (
        <EmptyState title="No ball-by-ball data">
          The source records no innings for this match.
        </EmptyState>
      )}

      <div className="space-y-4">
        {m.innings.map((card) => (
          <Scorecard key={`${card.innings_number}-${card.batting_team.id}`} card={card} />
        ))}
      </div>

      <Card title="Squads">
        <div className="grid gap-4 sm:grid-cols-2">
          {m.squads.map((s) => (
            <div key={s.team.id}>
              <h3 className="font-medium">{s.team.name}</h3>
              {s.players.length ? (
                <ul className="mt-1 text-sm">
                  {s.players.map((p) => (
                    <li key={p.id}>
                      <Link
                        className="text-pitch-800 underline-offset-2 hover:underline"
                        to={`/players/${p.id}?format=${m.format}`}
                      >
                        {p.name}
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-slate-600">Not recorded.</p>
              )}
            </div>
          ))}
        </div>
      </Card>
      <p className="text-xs text-slate-600">
        Cricsheet match ID {m.id} · data version {m.data_version}
      </p>
    </div>
  );
}
