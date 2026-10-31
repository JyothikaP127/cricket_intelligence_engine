/**
 * Typed functions for every API endpoint the frontend uses. Types come from the generated
 * `schema.ts` (from the backend's OpenAPI snapshot), so they match the real contract.
 */
import { apiGet, authRequest, sessionRequest } from "./client";
import type { components } from "./schema";

type S = components["schemas"];

export type ApiFormat = "test" | "odi" | "t20i" | "ipl";
export type Phase = "powerplay" | "middle" | "death";
export type SplitBy = "opponent" | "venue" | "innings" | "year" | "phase";
export type Order = "newest_first" | "oldest_first";

export type Pagination = S["Pagination"];
export type Coverage = S["Coverage"];
export type DataSource = S["DataSource"];
export type AppliedFilters = S["AppliedFilters"];
export type BattingStats = S["BattingStats"];
export type BowlingStats = S["BowlingStats"];
export type FieldingStats = S["FieldingStats"];
export type TeamRecordStats = S["TeamRecordStats"];
export type FormatStats = S["FormatStats"];
export type Sample = S["Sample"];
export type PlayerRef = S["PlayerRef"];
export type PlayerPhoto = S["PlayerPhoto"];
export type TeamRef = S["TeamRef"];
export type VenueRef = S["VenueRef"];
export type PlayerSearchResponse = S["PlayerSearchResponse"];
export type PlayerSearchResult = S["PlayerSearchResult"];
export type PlayerProfileResponse = S["PlayerProfileResponse"];
export type PlayerStatsResponse = S["PlayerStatsResponse"];
export type MatchHistoryResponse = S["MatchHistoryResponse"];
export type MatchPerformance = S["MatchPerformanceOut"];
export type RecentFormResponse = S["RecentFormResponse"];
export type SplitsResponse = S["SplitsResponse"];
export type SplitRow = S["SplitRowOut"];
export type ComparisonResponse = S["ComparisonResponse"];
export type ComparisonSide = S["ComparisonSideOut"];
export type MatchupResponse = S["MatchupResponse"];
export type MatchupBatting = S["MatchupBatting"];
export type MatchupBowling = S["MatchupBowling"];
export type MatchupDismissals = S["MatchupDismissals"];
export type MatchupMatch = S["MatchupMatchOut"];
export type MatchListResponse = S["MatchListResponse"];
export type MatchListItem = S["MatchListItem"];
export type MatchDetailResponse = S["MatchDetailResponse"];
export type InningsScorecard = S["InningsScorecardOut"];
export type BattingRow = S["BattingRowOut"];
export type BowlingRow = S["BowlingRowOut"];
export type TeamListResponse = S["TeamListResponse"];
export type VenueListResponse = S["VenueListResponse"];
export type CoverageResponse = S["CoverageResponse"];

/** Shared statistics filters (identical names to the API query parameters). */
export interface StatsFilters {
  format?: ApiFormat;
  from?: string;
  to?: string;
  opponent?: number;
  venue?: number;
  innings?: number;
  /** IPL season (the year it was played); only with format "ipl", never with from/to. */
  season?: number;
}

/** Player endpoints only: matches the player played for this team (e.g. one IPL franchise). */
export interface PlayerTeamFilter {
  team?: number;
}

export interface PageParams {
  page?: number;
  page_size?: number;
}

type Signal = AbortSignal | undefined;

export const api = {
  coverage: (signal?: Signal) => apiGet<CoverageResponse>("/coverage", {}, signal),

  searchPlayers: (q: string, page: PageParams = {}, signal?: Signal) =>
    apiGet<PlayerSearchResponse>("/players", { q, ...page }, signal),

  player: (id: string, signal?: Signal) =>
    apiGet<PlayerProfileResponse>(`/players/${encodeURIComponent(id)}`, {}, signal),

  playerStats: (
    id: string,
    filters: StatsFilters & PlayerTeamFilter & { combined?: boolean },
    signal?: Signal,
  ) =>
    apiGet<PlayerStatsResponse>(
      `/players/${encodeURIComponent(id)}/stats`,
      { ...filters, combined: filters.combined ? true : undefined },
      signal,
    ),

  playerMatches: (
    id: string,
    filters: StatsFilters & PlayerTeamFilter & PageParams & { order?: Order },
    signal?: Signal,
  ) =>
    apiGet<MatchHistoryResponse>(
      `/players/${encodeURIComponent(id)}/matches`,
      { ...filters },
      signal,
    ),

  playerForm: (
    id: string,
    params: { format: ApiFormat; limit?: number; from?: string; to?: string },
    signal?: Signal,
  ) => apiGet<RecentFormResponse>(`/players/${encodeURIComponent(id)}/form`, { ...params }, signal),

  /** Similar players in one format (all imported matches of that format; no date filters). */
  similarPlayers: (
    id: string,
    params: { format: ApiFormat; profile?: SimilarityProfile; limit?: number },
    signal?: Signal,
  ) =>
    apiGet<SimilarPlayersResponse>(
      `/players/${encodeURIComponent(id)}/similar`,
      { ...params },
      signal,
    ),

  playerSplits: (
    id: string,
    by: SplitBy,
    filters: StatsFilters & PlayerTeamFilter,
    signal?: Signal,
  ) =>
    apiGet<SplitsResponse>(
      `/players/${encodeURIComponent(id)}/splits/${by}`,
      { ...filters },
      signal,
    ),

  /** One shared filter set for both players (the API rejects per-player parameters). */
  compare: (
    playerA: string,
    playerB: string,
    shared: StatsFilters & { format: ApiFormat; phase?: Phase },
    signal?: Signal,
  ) =>
    apiGet<ComparisonResponse>(
      "/compare",
      { player_a: playerA, player_b: playerB, ...shared },
      signal,
    ),

  /** Batter v bowler in one format (IPL is never combined with international matches). */
  matchup: (
    batter: string,
    bowler: string,
    filters: StatsFilters & { format: ApiFormat; phase?: Phase },
    signal?: Signal,
  ) => apiGet<MatchupResponse>("/matchups", { batter, bowler, ...filters }, signal),

  matches: (
    filters: {
      format?: ApiFormat;
      from?: string;
      to?: string;
      team?: number;
      venue?: number;
      season?: string;
      order?: Order;
    } & PageParams,
    signal?: Signal,
  ) => apiGet<MatchListResponse>("/matches", { ...filters }, signal),

  match: (id: string, signal?: Signal) =>
    apiGet<MatchDetailResponse>(`/matches/${encodeURIComponent(id)}`, {}, signal),

  teams: (q: string, page: PageParams & { format?: ApiFormat } = {}, signal?: Signal) =>
    apiGet<TeamListResponse>("/teams", { q: q || undefined, ...page }, signal),

  venues: (q: string, page: PageParams = {}, signal?: Signal) =>
    apiGet<VenueListResponse>("/venues", { q, ...page }, signal),
};

// --- accounts (Phase 7) -------------------------------------------------------------------------

export type SessionResponse = S["SessionResponse"];
export type UserOut = S["UserOut"];
export type PasswordResetAccepted = S["PasswordResetAccepted"];
export type ChangePasswordResult = S["ChangePasswordResult"];
export type FavoriteListResponse = S["FavoriteListResponse"];
export type FavoriteOut = S["FavoriteOut"];
export type FavoriteResult = S["FavoriteResult"];
export type SavedComparison = S["SavedComparisonOut"];
export type SavedComparisonList = S["SavedComparisonList"];
export type SavedComparisonResult = S["SavedComparisonResult"];

/** Body of POST /me/comparisons (the same shared filters as /compare, plus a title). */
export interface ComparisonConfig {
  title?: string | null;
  player_a: string;
  player_b: string;
  format: ApiFormat;
  from?: string | null;
  to?: string | null;
  opponent?: number | null;
  venue?: number | null;
  innings?: number | null;
  phase?: Phase | null;
}

export const auth = {
  session: () => sessionRequest<SessionResponse>("GET", "/auth/session"),
  login: (email: string, password: string) =>
    sessionRequest<SessionResponse>("POST", "/auth/login", { email, password }),
  register: (email: string, password: string, display_name?: string) =>
    sessionRequest<SessionResponse>("POST", "/auth/register", {
      email,
      password,
      display_name: display_name || null,
    }),
  logout: () => sessionRequest<void>("POST", "/auth/logout"),
  logoutAll: () => authRequest<void>("POST", "/auth/logout-all"),
  requestPasswordReset: (email: string) =>
    sessionRequest<PasswordResetAccepted>("POST", "/auth/password-reset/request", { email }),
  confirmPasswordReset: (token: string, password: string) =>
    sessionRequest<void>("POST", "/auth/password-reset/confirm", { token, password }),
};

export const me = {
  favorites: (signal?: Signal) =>
    authRequest<FavoriteListResponse>("GET", "/me/favorites", { signal }),
  addFavorite: (playerId: string) =>
    authRequest<FavoriteResult>("PUT", `/me/favorites/${encodeURIComponent(playerId)}`),
  removeFavorite: (playerId: string) =>
    authRequest<void>("DELETE", `/me/favorites/${encodeURIComponent(playerId)}`),
  comparisons: (page: PageParams = {}, signal?: Signal) =>
    authRequest<SavedComparisonList>("GET", "/me/comparisons", { params: { ...page }, signal }),
  comparison: (id: number, signal?: Signal) =>
    authRequest<SavedComparison>("GET", `/me/comparisons/${id}`, { signal }),
  comparisonResult: (id: number, signal?: Signal) =>
    authRequest<SavedComparisonResult>("GET", `/me/comparisons/${id}/result`, { signal }),
  saveComparison: (config: ComparisonConfig) =>
    authRequest<SavedComparison>("POST", "/me/comparisons", { body: config }),
  updateComparison: (id: number, changes: Partial<ComparisonConfig>) =>
    authRequest<SavedComparison>("PATCH", `/me/comparisons/${id}`, { body: changes }),
  deleteComparison: (id: number) => authRequest<void>("DELETE", `/me/comparisons/${id}`),
  changePassword: (currentPassword: string, newPassword: string) =>
    authRequest<ChangePasswordResult>("POST", "/me/password", {
      body: { current_password: currentPassword, new_password: newPassword },
    }),
  deleteAccount: (password: string) =>
    authRequest<void>("POST", "/me/delete-account", { body: { password, confirm: "DELETE" } }),
};

// --- similarity (Phase 8) -----------------------------------------------------------------------

export type SimilarPlayersResponse = S["SimilarPlayersResponse"];
export type SimilarPlayer = S["SimilarPlayer"];
export type SimilarityProfile = SimilarPlayersResponse["profile"];
