import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import Scorecard from "../components/Scorecard";
import {
  comparison,
  coverage,
  profile,
  scorecard,
  side,
  source,
  statsResponse,
  emptyBatting,
} from "../test/fixtures";
import { errorBody, mockApi, networkDown, renderAt } from "../test/utils";
import ComparePage from "./ComparePage";
import CoveragePage from "./CoveragePage";
import HomePage from "./HomePage";
import MatchesPage from "./MatchesPage";
import PlayerPage from "./PlayerPage";
import PlayersPage from "./PlayersPage";

const page = (n: number, total: number, size = 20) => ({
  page: n,
  page_size: size,
  total,
  total_pages: Math.ceil(total / size),
  has_next: n < Math.ceil(total / size),
});

describe("Home and coverage", () => {
  it("shows dataset coverage from the API, not hard-coded numbers", async () => {
    mockApi((url) =>
      url.pathname === "/api/v1/coverage" ? { body: { coverage, source } } : undefined,
    );
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/loading coverage/i);
    const table = await screen.findByRole("table", { name: /imported matches per format/i });
    expect(within(table).getByText("33")).toBeInTheDocument(); // value from the mocked API
    expect(screen.getByText(/not complete career records/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ODC-BY 1.0" })).toHaveAttribute(
      "href",
      "http://opendatacommons.org/licenses/by/1.0/",
    );
  });

  it("explains an unavailable API with a retry action", async () => {
    const fetchMock = networkDown();
    render(
      <MemoryRouter>
        <CoveragePage />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /statistics service is unavailable/i,
    );
    const calls = fetchMock.mock.calls.length;
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(calls));
  });
});

describe("Player search", () => {
  it("debounces, ignores stale responses, and paginates", async () => {
    const { calls } = mockApi((url) => {
      const q = url.searchParams.get("q");
      const n = Number(url.searchParams.get("page") ?? 1);
      if (q === "ko")
        return {
          delayMs: 200,
          body: {
            query: "ko",
            items: [
              {
                id: "11111111",
                name: "Stale",
                unique_name: "Stale Result",
                matched_on: "alias",
                matched_value: "Stale",
                match_quality: "contains",
                formats: ["odi"],
                matches: 1,
                last_match_date: "2024-01-01",
              },
            ],
            pagination: page(1, 1),
            source,
          },
        };
      if (q === "kohli")
        return {
          body: {
            query: "kohli",
            items: [
              {
                id: "ba607b88",
                name: "V Kohli",
                unique_name: "V Kohli",
                matched_on: "alias",
                matched_value: "V Kohli",
                match_quality: "prefix",
                formats: ["odi", "test"],
                matches: 77,
                last_match_date: "2026-10-03",
              },
            ],
            pagination: page(n, 45),
            source,
          },
        };
      return undefined;
    });
    renderAt("/players?q=ko", "/players", <PlayersPage />);
    const input = screen.getByRole("searchbox", { name: /search players/i });
    await userEvent.clear(input);
    await userEvent.type(input, "kohli");
    expect(await screen.findByText("V Kohli")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 250)); // the slow "ko" response would land now
    expect(screen.queryByText("Stale Result")).not.toBeInTheDocument();
    // Debounced: no request per keystroke ("k", "ko", "koh", "kohl").
    expect(calls.map((c) => c.searchParams.get("q"))).not.toContain("koh");
    await userEvent.click(screen.getByRole("button", { name: /next/i }));
    await waitFor(() => expect(calls.at(-1)!.searchParams.get("page")).toBe("2"));
  });

  it("shows empty and too-short states without calling the API", async () => {
    const { calls } = mockApi((url) =>
      url.searchParams.get("q") === "zzqq"
        ? { body: { query: "zzqq", items: [], pagination: page(1, 0), source } }
        : undefined,
    );
    renderAt("/players?q=z", "/players", <PlayersPage />);
    expect(screen.getByText(/type at least 2 characters/i)).toBeInTheDocument();
    expect(calls).toHaveLength(0);
    const input = screen.getByRole("searchbox", { name: /search players/i });
    await userEvent.type(input, "zqq");
    expect(await screen.findByText(/no players match/i)).toBeInTheDocument();
  });
});

function playerApi(statsHandler?: (url: URL) => unknown) {
  return mockApi((url) => {
    if (url.pathname === "/api/v1/players/ba607b88") return { body: profile };
    if (url.pathname === "/api/v1/players/ba607b88/stats") {
      return {
        body: statsHandler?.(url) ?? statsResponse(url.searchParams.get("format") ?? "all"),
      };
    }
    if (url.pathname === "/api/v1/players/ffffffff")
      return { status: 404, body: errorBody("player_not_found", "No player with ID ffffffff.") };
    return undefined;
  });
}

describe("Player profile", () => {
  it("shows identity and statistics, rendering unavailable values as a dash", async () => {
    const { calls } = playerApi();
    renderAt("/players/ba607b88", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "V Kohli" })).toBeInTheDocument();
    expect(screen.getByText("Virat Kohli")).toBeInTheDocument();
    expect(screen.getByText("253802")).toBeInTheDocument();
    const grid = await screen.findByLabelText("Batting statistics");
    // Never dismissed: average is not available, so it must not be 0.00.
    const average = within(grid).getByText("Average").closest("div")!;
    expect(average).toHaveTextContent("—");
    expect(average).not.toHaveTextContent("0.00");
    expect(within(grid).getByText("51*")).toBeInTheDocument();
    // Default format is the first format the player played.
    expect(calls.find((c) => c.pathname.endsWith("/stats"))!.searchParams.get("format")).toBe(
      "odi",
    );
  });

  it("sends format and date filters, and blocks an invalid range", async () => {
    const { calls } = playerApi();
    renderAt("/players/ba607b88?format=test&from=2024-01-01", "/players/:playerId", <PlayerPage />);
    await screen.findByLabelText("Batting statistics");
    const stats = calls.filter((c) => c.pathname.endsWith("/stats"));
    expect(stats.at(-1)!.searchParams.get("format")).toBe("test");
    expect(stats.at(-1)!.searchParams.get("from")).toBe("2024-01-01");

    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2023-01-01" } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/must not be earlier/);
    expect(screen.getByText(/fix the date range/i)).toBeInTheDocument();
    expect(
      calls
        .filter((c) => c.pathname.endsWith("/stats"))
        .every((c) => c.searchParams.get("to") !== "2023-01-01"),
    ).toBe(true);
  });

  it("asks for an explicit choice before combining formats", async () => {
    const { calls } = playerApi();
    renderAt("/players/ba607b88?format=combined", "/players/:playerId", <PlayerPage />);
    await screen.findByLabelText("Batting statistics");
    const req = calls.find((c) => c.pathname.endsWith("/stats"))!;
    expect(req.searchParams.get("combined")).toBe("true");
    expect(req.searchParams.has("format")).toBe(false);
  });

  it("shows an empty state instead of zeros when nothing qualifies", async () => {
    playerApi(() => statsResponse("t20i", emptyBatting, 0));
    renderAt("/players/ba607b88?format=t20i", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByText(/no t20i matches in this selection/i)).toBeInTheDocument();
  });

  it("shows a not-found error for an unknown player", async () => {
    playerApi();
    renderAt("/players/ffffffff", "/players/:playerId", <PlayerPage />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/not found/i);
    expect(alert).toHaveTextContent("req-123");
  });
});

describe("Comparison", () => {
  function compareApi(response: unknown = comparison()) {
    return mockApi((url) => {
      if (url.pathname === "/api/v1/compare") return { body: response };
      if (url.pathname === "/api/v1/players/ba607b88") return { body: profile };
      if (url.pathname === "/api/v1/players/a343262c")
        return { body: { ...profile, id: "a343262c", unique_name: "JE Root", name: "JE Root" } };
      return undefined;
    });
  }

  it("sends one shared filter set and shows the effective filters, samples and notes", async () => {
    const { calls } = compareApi();
    renderAt(
      "/compare?a=ba607b88&b=a343262c&format=odi&from=2023-01-01&to=2024-12-31",
      "/compare",
      <ComparePage />,
    );
    expect(await screen.findByText(/applied to both players/i)).toBeInTheDocument();
    const requests = calls.filter((c) => c.pathname === "/api/v1/compare");
    expect(requests).toHaveLength(1);
    const params = requests[0]!.searchParams;
    expect([...params.keys()].sort()).toEqual(["format", "from", "player_a", "player_b", "to"]);
    expect(params.getAll("format")).toEqual(["odi"]);
    expect(screen.getByText(/small sample/i)).toBeInTheDocument();
    const sample = screen.getByRole("table", { name: /qualifying matches and innings/i });
    expect(within(sample).getAllByRole("row")).toHaveLength(3);
    // Unbeaten batters: average shown as a dash, never 0.
    const batting = screen.getByRole("table", { name: "Batting" });
    const averageRow = within(batting)
      .getByRole("rowheader", { name: /^Average/ })
      .closest("tr")!;
    expect(within(averageRow).getAllByText("—")).toHaveLength(2);
  });

  it("changing a shared filter re-requests both players with the same new value", async () => {
    const { calls } = compareApi();
    renderAt("/compare?a=ba607b88&b=a343262c&format=odi", "/compare", <ComparePage />);
    await screen.findByText(/applied to both players/i);
    await userEvent.selectOptions(screen.getByLabelText("Format"), "t20i");
    await userEvent.selectOptions(screen.getByLabelText("Phase"), "death");
    await userEvent.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() =>
      expect(calls.filter((c) => c.pathname === "/api/v1/compare")).toHaveLength(2),
    );
    const last = calls.filter((c) => c.pathname === "/api/v1/compare").at(-1)!.searchParams;
    expect(Object.fromEntries(last)).toEqual({
      player_a: "ba607b88",
      player_b: "a343262c",
      format: "t20i",
      phase: "death",
    });
  });

  it("disables the phase filter for Tests", async () => {
    compareApi();
    renderAt("/compare", "/compare", <ComparePage />);
    await userEvent.selectOptions(screen.getByLabelText("Format"), "test");
    expect(screen.getByLabelText("Phase")).toBeDisabled();
    expect(screen.getByText(/not available for tests/i)).toBeInTheDocument();
  });

  it("refuses to compare a player with themselves without calling the API", async () => {
    const { calls } = compareApi();
    renderAt("/compare?a=ba607b88&b=ba607b88&format=odi", "/compare", <ComparePage />);
    expect(await screen.findAllByText(/choose two different players/i)).not.toHaveLength(0);
    expect(calls.filter((c) => c.pathname === "/api/v1/compare")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Compare" })).toBeDisabled();
  });

  it("shows API errors and players with no qualifying matches", async () => {
    compareApi(
      comparison({
        players: [
          side("ba607b88", "V Kohli"),
          side("a343262c", "JE Root", {
            sample: {
              matches: 0,
              batting_innings: 0,
              bowling_innings: 0,
              first_match_date: null,
              last_match_date: null,
            },
            batting: emptyBatting,
          }),
        ],
        notes: ["JE Root has no matches matching these filters."],
      }),
    );
    renderAt("/compare?a=ba607b88&b=a343262c&format=odi", "/compare", <ComparePage />);
    expect(await screen.findByText(/no matches matching these filters/i)).toBeInTheDocument();

    mockApi((url) =>
      url.pathname === "/api/v1/compare"
        ? { status: 404, body: errorBody("player_not_found", "No player with ID a343262c.") }
        : { body: profile },
    );
    renderAt("/compare?a=ba607b88&b=a343262c&format=test", "/compare", <ComparePage />);
    expect(await screen.findByText(/no player with id a343262c/i)).toBeInTheDocument();
  });
});

describe("Matches", () => {
  it("paginates with bounded pages and disables Next on the last page", async () => {
    const item = (id: string) => ({
      id,
      format: "odi",
      start_date: "2024-01-01",
      end_date: "2024-01-01",
      season: "2024",
      event_name: null,
      event_match_number: null,
      teams: [
        { id: 1, name: "India" },
        { id: 2, name: "Australia" },
      ],
      venue: null,
      city: null,
      toss_winner: null,
      toss_decision: null,
      winner: null,
      result: "No result",
    });
    const { calls } = mockApi((url) => {
      const n = Number(url.searchParams.get("page") ?? 1);
      return {
        body: {
          filters: {},
          order: "newest_first",
          items: [item(`10${n}`)],
          pagination: page(n, 40),
          source,
        },
      };
    });
    renderAt("/matches?format=odi", "/matches", <MatchesPage />);
    expect(await screen.findByText("Page 1 of 2 · 40 results")).toBeInTheDocument();
    expect(calls[0]!.searchParams.get("page_size")).toBe("20");
    await userEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(await screen.findByText("Page 2 of 2 · 40 results")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next/i })).toBeDisabled();
    expect(calls.at(-1)!.searchParams.get("page")).toBe("2");
    expect(calls.at(-1)!.searchParams.get("format")).toBe("odi");
    // Missing venue renders as a dash.
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
  });

  it("validates the season before requesting", async () => {
    const { calls } = mockApi(() => ({
      body: { filters: {}, order: "newest_first", items: [], pagination: page(1, 0), source },
    }));
    renderAt("/matches", "/matches", <MatchesPage />);
    await screen.findByText(/no matches found/i);
    await userEvent.type(screen.getByLabelText("Season"), "24-25");
    expect(screen.getByText(/use a year/i)).toBeInTheDocument();
    expect(calls.every((c) => !c.searchParams.has("season"))).toBe(true);
  });
});

describe("Scorecard", () => {
  it("renders batting with dismissals, extras, total, did-not-bat, fall of wickets and bowling", () => {
    render(
      <MemoryRouter>
        <Scorecard card={scorecard} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { name: /sri lanka — innings 1/i })).toBeInTheDocument();
    const batting = screen.getByRole("table", { name: /batting, sri lanka/i });
    expect(within(batting).getByText("c Mushfiqur Rahim b Shakib Al Hasan")).toBeInTheDocument();
    expect(within(batting).getByText("timed out")).toBeInTheDocument();
    expect(within(batting).getByText("not out")).toBeInTheDocument();
    expect(within(batting).getByText("b 2, lb 3, w 5, nb 1, pen 0")).toBeInTheDocument();
    expect(within(batting).getByText("156")).toBeInTheDocument();
    // The timed-out batter has no strike rate (0 balls): dash, not 0.
    const mathews = within(batting).getByRole("rowheader", { name: "AD Mathews" }).closest("tr")!;
    expect(within(mathews).getByText("—")).toBeInTheDocument();
    expect(screen.getByText("Did not bat:", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "M Theekshana" })).toHaveAttribute(
      "href",
      "/players/ffffffff",
    );
    expect(screen.getByText("1-70 (P Nissanka, 8.2 ov)")).toBeInTheDocument();
    const bowling = screen.getByRole("table", { name: /bowling, sri lanka/i });
    expect(within(bowling).getByRole("link", { name: "Shakib Al Hasan" })).toHaveAttribute(
      "href",
      "/players/bbbbbbbb",
    );
  });

  it("flags super overs as excluded from player records", () => {
    render(
      <MemoryRouter>
        <Scorecard card={{ ...scorecard, is_super_over: true, innings_number: 3 }} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/not in player records/i)).toBeInTheDocument();
  });
});
