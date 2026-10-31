import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { coverage, matchupFigures, matchupResponse, profile } from "../test/fixtures";
import { mockApi, renderAt } from "../test/utils";
import { dismissedText, kindLabel, matchupProblem, readMatchupFilters } from "./BatterVsBowler";
import ComparePage from "./ComparePage";

afterEach(() => vi.unstubAllGlobals());

const KOHLI = "ba607b88";
const RABADA = "e62dd25d";
const BASE = `/compare?mode=matchup&batter=${KOHLI}&bowler=${RABADA}`;

function matchupApi(response: unknown = matchupResponse()) {
  return mockApi((url) => {
    if (url.pathname === "/api/v1/matchups") return { body: response };
    if (url.pathname === `/api/v1/players/${KOHLI}`) return { body: profile };
    if (url.pathname === `/api/v1/players/${RABADA}`)
      return { body: { ...profile, id: RABADA, name: "K Rabada", unique_name: "K Rabada" } };
    if (url.pathname === "/api/v1/coverage")
      return {
        body: {
          coverage: {
            ...coverage,
            dataset: [
              ...coverage.dataset,
              {
                format: "ipl",
                matches: 3,
                first_match_date: "2008-04-18",
                last_match_date: "2023-03-31",
              },
            ],
          },
          source: {},
        },
      };
    return undefined;
  });
}

const requests = (calls: URL[], path: string) => calls.filter((c) => c.pathname === path);

describe("Compare page modes", () => {
  it("opens in Player vs Player mode by default and never calls the matchup API", async () => {
    const { calls } = matchupApi();
    renderAt("/compare", "/compare", <ComparePage />);
    const modes = screen.getByRole("navigation", { name: "Comparison mode" });
    expect(within(modes).getByRole("link", { name: "Player vs Player" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(modes).getByRole("link", { name: "Batter vs Bowler" })).not.toHaveAttribute(
      "aria-current",
    );
    expect(screen.getByRole("heading", { name: "Compare players" })).toBeInTheDocument();
    expect(screen.getByLabelText("Player A")).toBeInTheDocument();
    expect(requests(calls, "/api/v1/matchups")).toHaveLength(0);
  });

  it("switches to Batter vs Bowler from the mode selector", async () => {
    matchupApi();
    renderAt("/compare", "/compare", <ComparePage />);
    await userEvent.click(screen.getByRole("link", { name: "Batter vs Bowler" }));
    expect(await screen.findByRole("heading", { name: "Batter vs Bowler" })).toBeInTheDocument();
    expect(screen.getByLabelText("Batter")).toBeInTheDocument();
    expect(screen.getByLabelText("Bowler")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Batter vs Bowler" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.queryByLabelText("Player A")).not.toBeInTheDocument();
  });
});

describe("Batter vs Bowler", () => {
  it("requests the URL's batter, bowler and format only, and shows every section", async () => {
    const { calls } = matchupApi();
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    expect(await screen.findByRole("heading", { name: "V Kohli" })).toBeInTheDocument();
    const sent = requests(calls, "/api/v1/matchups");
    expect(sent).toHaveLength(1);
    expect(Object.fromEntries(sent[0]!.searchParams)).toEqual({
      batter: KOHLI,
      bowler: RABADA,
      format: "test",
    });
    expect(requests(calls, "/api/v1/compare")).toHaveLength(0);

    const tiles = screen.getByLabelText("Key figures");
    expect(within(tiles).getByText("Runs").nextSibling).toHaveTextContent("25");
    expect(within(tiles).getByText("Dismissals").nextSibling).toHaveTextContent("1");

    const batting = screen.getByRole("table", { name: "Batting: V Kohli off K Rabada" });
    const sr = within(batting)
      .getByRole("rowheader", { name: /^Strike rate/ })
      .closest("tr")!;
    expect(sr).toHaveTextContent("86.21");
    const bowling = screen.getByRole("table", { name: "Bowling: K Rabada to V Kohli" });
    const overs = within(bowling)
      .getByRole("rowheader", { name: /^Overs/ })
      .closest("tr")!;
    expect(overs).toHaveTextContent("4.5");

    expect(screen.getByRole("list", { name: "Dismissals by kind" })).toHaveTextContent("Caught: 1");
    expect(screen.getByText(/small sample/i)).toBeInTheDocument();

    const table = screen.getByRole("table", { name: /one row per innings/i });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3); // header + innings 2 and 4 of one Test
    expect(within(table).getByRole("link", { name: "India v South Africa" })).toHaveAttribute(
      "href",
      "/matches/1387604",
    );
    expect(rows[1]).toHaveTextContent("Caught");
    expect(rows[2]).toHaveTextContent(/No$/);
  });

  it("shows unavailable rates as a dash, never as zero", async () => {
    matchupApi(matchupResponse({ ...matchupFigures(7, 6) }));
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    const bowling = await screen.findByRole("table", { name: "Bowling: K Rabada to V Kohli" });
    for (const name of [/^Average/, /^Strike rate/]) {
      const row = within(bowling).getByRole("rowheader", { name }).closest("tr")!;
      expect(row.querySelector("td")).toHaveTextContent("—");
    }
    const batting = screen.getByRole("table", { name: "Batting: V Kohli off K Rabada" });
    const avg = within(batting)
      .getByRole("rowheader", { name: /^Average/ })
      .closest("tr")!;
    expect(avg.querySelector("td")).toHaveTextContent("—");
  });

  it("handles players who never met", async () => {
    const empty = matchupFigures(0, 0);
    matchupApi(
      matchupResponse({
        ...empty,
        sample: {
          matches: 0,
          innings: 0,
          balls_faced: 0,
          deliveries: 0,
          first_match_date: null,
          last_match_date: null,
          super_over_deliveries_excluded: 0,
        },
        matches: [],
        notes: ["No deliveries from K Rabada to V Kohli match these filters in the imported data."],
      }),
    );
    renderAt(`${BASE}&format=odi`, "/compare", <ComparePage />);
    expect(await screen.findByText(/no deliveries from k rabada/i)).toBeInTheDocument();
    expect(screen.getByText(/did not bowl to V Kohli in any Test match/i)).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: /one row per innings/i })).not.toBeInTheDocument();
    const tiles = screen.getByLabelText("Key figures");
    expect(within(tiles).getByText("Strike rate").nextSibling).toHaveTextContent("—");
  });

  it("lists run outs separately and never as the bowler's wickets", async () => {
    const response = matchupResponse();
    response.dismissals = {
      credited_to_bowler: 1,
      by_kind: { caught: 1 },
      not_credited: { "run out": 1 },
    };
    matchupApi(response);
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    const other = await screen.findByRole("list", {
      name: "Dismissals not credited to the bowler",
    });
    expect(other).toHaveTextContent("Run out: 1");
    expect(screen.getByRole("list", { name: "Dismissals by kind" })).not.toHaveTextContent(
      /run out/i,
    );
    const summary = screen.getByText(
      (_, el) => el?.tagName === "P" && el.textContent === "1 time K Rabada dismissed V Kohli.",
    );
    expect(summary).toBeInTheDocument();
  });

  it("sends changed filters once, through the URL, for IPL seasons and phases", async () => {
    const { calls } = matchupApi();
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    await screen.findByRole("heading", { name: "V Kohli" });
    await userEvent.selectOptions(screen.getByLabelText("Format"), "ipl");
    await userEvent.selectOptions(await screen.findByLabelText("IPL season"), "2020");
    await userEvent.selectOptions(screen.getByLabelText("Phase"), "death");
    expect(screen.queryByLabelText("From (match start)")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show matchup" }));
    await waitFor(() => expect(requests(calls, "/api/v1/matchups")).toHaveLength(2));
    const last = requests(calls, "/api/v1/matchups").at(-1)!.searchParams;
    expect(Object.fromEntries(last)).toEqual({
      batter: KOHLI,
      bowler: RABADA,
      format: "ipl",
      season: "2020",
      phase: "death",
    });
  });

  it("marks the previous result as out of date while new filters load", async () => {
    const { calls } = mockApi((url) => {
      if (url.pathname === "/api/v1/matchups")
        return url.searchParams.get("format") === "odi"
          ? { body: matchupResponse(), delayMs: 400 }
          : { body: matchupResponse() };
      if (url.pathname === `/api/v1/players/${KOHLI}`) return { body: profile };
      if (url.pathname === `/api/v1/players/${RABADA}`)
        return { body: { ...profile, id: RABADA, name: "K Rabada", unique_name: "K Rabada" } };
      return undefined;
    });
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    await screen.findByRole("heading", { name: "V Kohli" });
    expect(screen.queryByText("Updating the matchup…")).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Format"), "odi");
    await userEvent.click(screen.getByRole("button", { name: "Show matchup" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Updating the matchup…");
    expect(screen.getByLabelText("Key figures").closest("[aria-busy]")).toHaveAttribute(
      "aria-busy",
      "true",
    );
    await waitFor(() =>
      expect(screen.queryByText("Updating the matchup…")).not.toBeInTheDocument(),
    );
    expect(screen.getByLabelText("Key figures").closest("[aria-busy]")).toHaveAttribute(
      "aria-busy",
      "false",
    );
    expect(requests(calls, "/api/v1/matchups").at(-1)!.searchParams.get("format")).toBe("odi");
  });

  it("offers single formats only and disables phases for Tests", async () => {
    matchupApi();
    renderAt("/compare?mode=matchup", "/compare", <ComparePage />);
    const format = screen.getByLabelText("Format");
    expect(
      within(format)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Test", "ODI", "T20I", "IPL"]);
    expect(screen.getByLabelText("Phase")).toBeDisabled();
    expect(screen.getByText(/pick a batter and a bowler/i)).toBeInTheDocument();
  });

  it("refuses the same player as batter and bowler without calling the API", async () => {
    const { calls } = matchupApi();
    renderAt(`/compare?mode=matchup&batter=${KOHLI}&bowler=${KOHLI}`, "/compare", <ComparePage />);
    expect(await screen.findAllByText(/batter cannot also be the bowler/i)).not.toHaveLength(0);
    expect(requests(calls, "/api/v1/matchups")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Show matchup" })).toBeDisabled();
  });

  it("shows API errors", async () => {
    mockApi((url) =>
      url.pathname === "/api/v1/matchups"
        ? {
            status: 404,
            body: { error: { code: "player_not_found", message: "No player with ID e62dd25d." } },
          }
        : { body: profile },
    );
    renderAt(`${BASE}&format=test`, "/compare", <ComparePage />);
    expect(await screen.findByText(/no player with id e62dd25d/i)).toBeInTheDocument();
  });
});

describe("Batter vs Bowler helpers", () => {
  it("reads only valid filters from the URL", () => {
    const read = (q: string) => readMatchupFilters(new URLSearchParams(q));
    expect(read("")).toMatchObject({ format: "test" });
    expect(read("format=t20i&season=2020").season).toBeUndefined(); // seasons are IPL only
    expect(read("format=ipl&season=2020&from=2020-01-01")).toMatchObject({
      season: 2020,
      from: undefined,
    });
    expect(read("format=test&phase=death").phase).toBeUndefined();
    expect(read("format=odi&innings=3").innings).toBeUndefined();
    expect(read("format=test&innings=3").innings).toBe(3);
    expect(read("format=all").format).toBe("test"); // no combined option
  });

  it("validates the selection", () => {
    const f = readMatchupFilters(new URLSearchParams("format=odi"));
    expect(matchupProblem(null, RABADA, f)).toMatch(/choose a batter/i);
    expect(matchupProblem("nope", RABADA, f)).toMatch(/not valid/i);
    expect(matchupProblem(KOHLI, KOHLI, f)).toMatch(/different players/i);
    expect(matchupProblem(KOHLI, RABADA, { ...f, from: "2024-02-01", to: "2024-01-01" })).toMatch(
      /end date/i,
    );
    expect(matchupProblem(KOHLI, RABADA, f)).toBeNull();
  });

  it("describes dismissals without counting run outs as wickets", () => {
    expect(kindLabel("lbw")).toBe("LBW");
    expect(kindLabel("caught and bowled")).toBe("Caught and bowled");
    expect(dismissedText({ credited_to_bowler: 0, by_kind: {}, not_credited: {} })).toBe("No");
    expect(
      dismissedText({ credited_to_bowler: 0, by_kind: {}, not_credited: { "run out": 1 } }),
    ).toBe("No — Run out (not credited)");
    expect(dismissedText({ credited_to_bowler: 2, by_kind: { bowled: 2 }, not_credited: {} })).toBe(
      "Bowled ×2",
    );
  });
});
