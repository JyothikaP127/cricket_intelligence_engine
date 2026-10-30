/** Typed MOCK API responses for frontend unit tests only (never used by the application). */
import type {
  BattingStats,
  BowlingStats,
  ComparisonResponse,
  ComparisonSide,
  Coverage,
  DataSource,
  FieldingStats,
  InningsScorecard,
  MatchupMatch,
  MatchupResponse,
  PlayerProfileResponse,
  PlayerStatsResponse,
  SimilarPlayersResponse,
  TeamRecordStats,
} from "../api/endpoints";

export const source: DataSource = {
  name: "Cricsheet",
  url: "https://cricsheet.org",
  licence: "Open Data Commons Attribution License 1.0 (ODC-BY)",
  licence_url: "http://opendatacommons.org/licenses/by/1.0/",
  attribution:
    "Ball-by-ball data from Cricsheet (https://cricsheet.org), licensed under ODC-BY 1.0.",
};

export const coverage: Coverage = {
  dataset: [
    { format: "test", matches: 11, first_match_date: "2001-12-13", last_match_date: "2026-10-09" },
    { format: "odi", matches: 22, first_match_date: "2002-06-20", last_match_date: "2026-10-13" },
    { format: "t20i", matches: 33, first_match_date: "2005-02-17", last_match_date: "2026-10-14" },
  ],
  requested_from: "2000-01-01",
  notes: [
    "Statistics are computed only from the imported Cricsheet matches (Tests 2001-12-13 to 2026-10-09; ODIs 2002-06-20 to 2026-10-13; T20Is 2005-02-17 to 2026-10-14); they are not complete career records.",
    "Matches were requested from 2000-01-01 onward, but the earliest imported match is later for Tests (2001-12-13), ODIs (2002-06-20), T20Is (2005-02-17): Cricsheet provides no earlier ball-by-ball data for those formats.",
    "Cricsheet currently withholds matches involving Afghanistan's men's team.",
  ],
};

export const emptyBatting: BattingStats = {
  innings: 0,
  not_outs: 0,
  dismissals: 0,
  runs: 0,
  balls_faced: 0,
  fours: 0,
  sixes: 0,
  dots: 0,
  highest_score: null,
  highest_score_not_out: null,
  fifties: 0,
  hundreds: 0,
  ducks: 0,
  average: null,
  strike_rate: null,
  dot_ball_percentage: null,
  boundary_percentage: null,
};
export const emptyBowling: BowlingStats = {
  innings: 0,
  deliveries: 0,
  legal_balls: 0,
  overs: "0.0",
  runs_conceded: 0,
  wickets: 0,
  maidens: 0,
  wides: 0,
  noballs: 0,
  dots: 0,
  best_innings_wickets: null,
  best_innings_runs: null,
  best_match_wickets: null,
  best_match_runs: null,
  four_wicket_innings: 0,
  five_wicket_innings: 0,
  average: null,
  economy: null,
  strike_rate: null,
  dot_ball_percentage: null,
};
export const fielding: FieldingStats = {
  catches: 3,
  caught_and_bowled: 1,
  stumpings: 0,
  run_out_involvements: 1,
  catches_as_substitute: 0,
  stumpings_as_substitute: 0,
  run_outs_as_substitute: 0,
};
export const teamRecord: TeamRecordStats = {
  matches: 5,
  won: 3,
  lost: 2,
  tied: 0,
  drawn: 0,
  no_result: 0,
  super_over_wins: 0,
};

/** A batter who was never dismissed: average must render as "—", not 0. */
export const unbeatenBatting: BattingStats = {
  ...emptyBatting,
  innings: 2,
  not_outs: 2,
  runs: 87,
  balls_faced: 70,
  fours: 9,
  sixes: 2,
  highest_score: 51,
  highest_score_not_out: true,
  fifties: 1,
  strike_rate: 124.29,
  dot_ball_percentage: 30,
  boundary_percentage: 55.17,
};

export const profile: PlayerProfileResponse = {
  id: "ba607b88",
  name: "V Kohli",
  unique_name: "V Kohli",
  in_register: true,
  aliases: ["Virat Kohli"],
  identifiers: { cricinfo: "253802" },
  formats: [
    {
      format: "odi",
      matches: 5,
      first_match_date: "2023-01-10",
      last_match_date: "2024-03-01",
      teams: ["India"],
    },
  ],
  coverage,
  source,
};

export function statsResponse(
  format: string,
  batting = unbeatenBatting,
  matches = 5,
): PlayerStatsResponse {
  return {
    player: { id: "ba607b88", name: "V Kohli" },
    filters: { format, combined: false, date_rule: "match start date, inclusive" },
    results: [
      {
        format,
        sample: {
          matches,
          batting_innings: batting.innings,
          bowling_innings: 0,
          first_match_date: matches ? "2023-01-10" : null,
          last_match_date: matches ? "2024-03-01" : null,
        },
        batting,
        bowling: emptyBowling,
        fielding,
        team_record: teamRecord,
      },
    ],
    coverage,
    source,
  };
}

export function side(
  id: string,
  name: string,
  overrides: Partial<ComparisonSide> = {},
): ComparisonSide {
  return {
    player: { id, name },
    sample: {
      matches: 5,
      batting_innings: 5,
      bowling_innings: 0,
      first_match_date: "2023-01-10",
      last_match_date: "2024-03-01",
    },
    batting: unbeatenBatting,
    bowling: emptyBowling,
    fielding,
    team_record: teamRecord,
    ...overrides,
  };
}

export function comparison(overrides: Partial<ComparisonResponse> = {}): ComparisonResponse {
  return {
    filters: {
      format: "odi",
      combined: false,
      from: "2023-01-01",
      to: "2024-12-31",
      opponent: null,
      venue: null,
      innings: null,
      phase: null,
      date_rule: "match start date, inclusive",
    },
    players: [
      side("ba607b88", "V Kohli"),
      side("a343262c", "JE Root", {
        sample: {
          matches: 2,
          batting_innings: 2,
          bowling_innings: 1,
          first_match_date: "2023-02-01",
          last_match_date: "2023-03-01",
        },
      }),
    ],
    notes: ["JE Root has a small sample (2 batting / 1 bowling innings)."],
    coverage,
    source,
    ...overrides,
  };
}

export const scorecard: InningsScorecard = {
  innings_number: 1,
  batting_team: { id: 1, name: "Sri Lanka" },
  bowling_team: { id: 2, name: "Bangladesh" },
  is_super_over: false,
  declared: false,
  forfeited: false,
  total: 156,
  wickets: 4,
  overs: "20.0",
  legal_balls: 120,
  run_rate: 7.8,
  extras: { wides: 5, noballs: 1, byes: 2, legbyes: 3, penalty: 0, total: 11 },
  penalty_runs_pre: null,
  penalty_runs_post: null,
  target_runs: null,
  target_overs: null,
  batting: [
    {
      player: { id: "aaaaaaaa", name: "P Nissanka" },
      position: 1,
      runs: 61,
      balls_faced: 44,
      fours: 6,
      sixes: 2,
      strike_rate: 138.64,
      not_out: false,
      dismissal_kind: "caught",
      bowler: { id: "bbbbbbbb", name: "Shakib Al Hasan" },
      fielders: [{ id: "cccccccc", name: "Mushfiqur Rahim" }],
    },
    {
      player: { id: "dddddddd", name: "AD Mathews" },
      position: 2,
      runs: 0,
      balls_faced: 0,
      fours: 0,
      sixes: 0,
      strike_rate: null,
      not_out: false,
      dismissal_kind: "timed out",
      bowler: null,
      fielders: [],
    },
    {
      player: { id: "eeeeeeee", name: "K Mendis" },
      position: 3,
      runs: 40,
      balls_faced: 30,
      fours: 3,
      sixes: 1,
      strike_rate: 133.33,
      not_out: true,
      dismissal_kind: null,
      bowler: null,
      fielders: [],
    },
  ],
  did_not_bat: [{ id: "ffffffff", name: "M Theekshana" }],
  bowling: [
    {
      player: { id: "bbbbbbbb", name: "Shakib Al Hasan" },
      overs: "4.0",
      legal_balls: 24,
      maidens: 1,
      runs_conceded: 22,
      wickets: 2,
      wides: 1,
      noballs: 0,
      dots: 12,
      economy: 5.5,
    },
  ],
  fall_of_wickets: [
    {
      wicket_number: 1,
      player: { id: "aaaaaaaa", name: "P Nissanka" },
      kind: "caught",
      score: 70,
      over: "8.2",
    },
  ],
};

const similarSample = {
  matches: 40,
  batting_innings: 38,
  balls_faced: 1400,
  dismissals: 30,
  bowling_innings: 0,
  legal_balls_bowled: 0,
  wickets: 0,
  catches: 15,
  stumpings: 0,
};

export function similarResponse(
  overrides: Partial<SimilarPlayersResponse> = {},
): SimilarPlayersResponse {
  return {
    player: { id: "ba607b88", name: "V Kohli" },
    format: "odi",
    profile: "batting",
    available_profiles: ["batting"],
    eligible: true,
    reasons: [],
    sample: similarSample,
    minimum_sample: {
      innings: 10,
      batting_balls: 300,
      dismissals: 10,
      bowling_balls: 600,
      wickets: 15,
    },
    pool_size: 412,
    features: [],
    results: [
      {
        rank: 1,
        player: { id: "a343262c", name: "JE Root" },
        similarity_score: 78.4,
        rms_difference: 0.243,
        cosine_similarity: 0.91,
        sample: { ...similarSample, matches: 35, batting_innings: 33, dismissals: 25 },
        metrics: [
          {
            key: "batting_average",
            label: "Batting average",
            player_value: 55.2,
            similar_player_value: 50.1,
            z_difference: -0.31,
          },
          {
            key: "batting_strike_rate",
            label: "Batting strike rate",
            player_value: 93.4,
            similar_player_value: 92.8,
            z_difference: -0.05,
          },
        ],
        closest_metrics: ["batting_strike_rate", "batting_average"],
        largest_differences: [],
        explanation:
          "Closest on Batting strike rate (93.4 v 92.8) and Batting average (55.2 v 50.1). No metric differs by half a standard deviation or more.",
      },
    ],
    method: "Players are compared within one format and one profile.",
    interpretation: "Similarity is not a prediction of future performance.",
    features_built_at: "2026-10-17T10:00:00Z",
    features_stale: false,
    coverage,
    source,
    ...overrides,
  };
}

// --- batter v bowler (MOCK; figures shaped like V Kohli v K Rabada, Test 1387604) -----------------

type MatchupFigures = Pick<MatchupMatch, "batting" | "bowling" | "dismissals">;

export function matchupFigures(
  runs: number,
  balls: number,
  overrides: Partial<{ wickets: number; byKind: Record<string, number> }> = {},
): MatchupFigures {
  const wickets = overrides.wickets ?? 0;
  return {
    batting: {
      runs,
      balls_faced: balls,
      strike_rate: balls ? (100 * runs) / balls : null,
      fours: 1,
      sixes: 0,
      dots: Math.max(balls - 4, 0),
      dot_ball_percentage: balls ? (100 * Math.max(balls - 4, 0)) / balls : null,
      average: wickets ? runs / wickets : null,
    },
    bowling: {
      deliveries: balls,
      legal_balls: balls,
      overs: `${Math.floor(balls / 6)}.${balls % 6}`,
      runs_conceded: runs,
      wickets,
      economy: balls ? (runs / balls) * 6 : null,
      average: wickets ? runs / wickets : null,
      strike_rate: wickets ? balls / wickets : null,
      wides: 0,
      noballs: 0,
      dots: Math.max(balls - 4, 0),
      dot_ball_percentage: balls ? (100 * Math.max(balls - 4, 0)) / balls : null,
      extras_not_charged: { byes: 0, legbyes: 0, penalty_runs: 0 },
    },
    dismissals: {
      credited_to_bowler: wickets,
      by_kind: overrides.byKind ?? {},
      not_credited: {},
    },
  };
}

export function matchupResponse(overrides: Partial<MatchupResponse> = {}): MatchupResponse {
  const total = matchupFigures(25, 29, { wickets: 1, byKind: { caught: 1 } });
  return {
    batter: { id: "ba607b88", name: "V Kohli" },
    bowler: { id: "e62dd25d", name: "K Rabada" },
    batter_photo: null,
    bowler_photo: null,
    filters: {
      format: "test",
      combined: false,
      from: null,
      to: null,
      opponent: null,
      venue: null,
      innings: null,
      phase: null,
      date_rule: "match start date, inclusive",
    },
    stats: {
      innings: 2,
      balls_faced: 29,
      runs: 25,
      dismissals: 1,
      fours: 1,
      sixes: 0,
      dots: 25,
      average: 25,
      strike_rate: (100 * 25) / 29,
    },
    sample: {
      matches: 1,
      innings: 2,
      balls_faced: 29,
      deliveries: 29,
      first_match_date: "2024-01-03",
      last_match_date: "2024-01-03",
      super_over_deliveries_excluded: 0,
    },
    ...total,
    matches: [
      {
        match_id: "1387604",
        format: "test",
        start_date: "2024-01-03",
        batting_team: { id: 13, name: "India" },
        bowling_team: { id: 7, name: "South Africa" },
        venue: { id: 3, name: "Newlands, Cape Town", city: "Cape Town" },
        ...total,
        innings: [
          {
            innings_number: 2,
            ...matchupFigures(18, 23, { wickets: 1, byKind: { caught: 1 } }),
          },
          { innings_number: 4, ...matchupFigures(7, 6) },
        ],
      },
    ],
    notes: ["Small sample: V Kohli v K Rabada covers 29 balls faced."],
    coverage,
    source,
    ...overrides,
  };
}
