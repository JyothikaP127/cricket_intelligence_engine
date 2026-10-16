import type {
  BattingStats,
  BowlingStats,
  FieldingStats,
  Sample,
  TeamRecordStats,
} from "../api/endpoints";
import { dateRange, figures, highestScore, int, num, percent } from "../lib/format";
import { StatTile } from "./ui";

function Grid({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <dl aria-label={label} className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
      {children}
    </dl>
  );
}

export function SampleLine({ sample }: { sample: Sample }) {
  return (
    <p className="text-sm text-slate-600">
      Based on <strong className="text-slate-900">{int(sample.matches)}</strong> matches (
      {int(sample.batting_innings)} batting, {int(sample.bowling_innings)} bowling innings) ·{" "}
      {dateRange(sample.first_match_date, sample.last_match_date)}
    </p>
  );
}

export function BattingPanel({ stats }: { stats: BattingStats }) {
  return (
    <Grid label="Batting statistics">
      <StatTile label="Innings" value={int(stats.innings)} />
      <StatTile label="Runs" value={int(stats.runs)} />
      <StatTile label="Average" value={num(stats.average)} hint="Runs per dismissal" />
      <StatTile label="Strike rate" value={num(stats.strike_rate)} hint="Runs per 100 balls" />
      <StatTile
        label="Highest"
        value={highestScore(stats.highest_score, stats.highest_score_not_out)}
      />
      <StatTile label="Not outs" value={int(stats.not_outs)} />
      <StatTile label="100s / 50s" value={`${int(stats.hundreds)} / ${int(stats.fifties)}`} />
      <StatTile label="4s / 6s" value={`${int(stats.fours)} / ${int(stats.sixes)}`} />
      <StatTile label="Balls faced" value={int(stats.balls_faced)} />
      <StatTile label="Ducks" value={int(stats.ducks)} />
      <StatTile label="Dot-ball %" value={percent(stats.dot_ball_percentage)} />
      <StatTile
        label="Boundary %"
        value={percent(stats.boundary_percentage)}
        hint="Share of runs"
      />
    </Grid>
  );
}

export function BowlingPanel({ stats }: { stats: BowlingStats }) {
  return (
    <Grid label="Bowling statistics">
      <StatTile label="Innings" value={int(stats.innings)} />
      <StatTile label="Overs" value={stats.overs} />
      <StatTile label="Wickets" value={int(stats.wickets)} />
      <StatTile label="Runs conceded" value={int(stats.runs_conceded)} />
      <StatTile label="Average" value={num(stats.average)} hint="Runs per wicket" />
      <StatTile label="Economy" value={num(stats.economy)} hint="Runs per over" />
      <StatTile label="Strike rate" value={num(stats.strike_rate, 1)} hint="Balls per wicket" />
      <StatTile
        label="Best innings"
        value={figures(stats.best_innings_wickets, stats.best_innings_runs)}
      />
      <StatTile
        label="Best match"
        value={figures(stats.best_match_wickets, stats.best_match_runs)}
      />
      <StatTile label="Maidens" value={int(stats.maidens)} />
      <StatTile
        label="4w / 5w"
        value={`${int(stats.four_wicket_innings)} / ${int(stats.five_wicket_innings)}`}
      />
      <StatTile label="Wides / no-balls" value={`${int(stats.wides)} / ${int(stats.noballs)}`} />
    </Grid>
  );
}

export function FieldingPanel({ stats }: { stats: FieldingStats }) {
  return (
    <Grid label="Fielding statistics">
      <StatTile
        label="Catches"
        value={int(stats.catches)}
        hint={`incl. ${stats.caught_and_bowled} caught & bowled`}
      />
      <StatTile label="Stumpings" value={int(stats.stumpings)} />
      <StatTile label="Run-out involvements" value={int(stats.run_out_involvements)} />
      <StatTile
        label="As substitute"
        value={int(
          stats.catches_as_substitute +
            stats.stumpings_as_substitute +
            stats.run_outs_as_substitute,
        )}
        hint="Not included above"
      />
    </Grid>
  );
}

export function TeamRecordPanel({ record }: { record: TeamRecordStats }) {
  return (
    <div>
      <p className="mb-2 text-sm text-slate-600">
        Results of the player&apos;s team in these matches (not an individual statistic).
      </p>
      <Grid label="Team record">
        <StatTile label="Matches" value={int(record.matches)} />
        <StatTile label="Won" value={int(record.won)} />
        <StatTile label="Lost" value={int(record.lost)} />
        <StatTile
          label="Tied / drawn / NR"
          value={`${record.tied} / ${record.drawn} / ${record.no_result}`}
        />
      </Grid>
    </div>
  );
}
