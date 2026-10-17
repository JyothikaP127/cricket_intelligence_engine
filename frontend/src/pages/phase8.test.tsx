import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { coverageBounds } from "../components/Filters";
import {
  comparison,
  coverage,
  profile,
  similarResponse,
  source,
  statsResponse,
} from "../test/fixtures";
import { errorBody, mockApi, renderAt, type Handler } from "../test/utils";
import ComparePage from "./ComparePage";
import CoveragePage from "./CoveragePage";
import HomePage from "./HomePage";
import PlayerPage from "./PlayerPage";

const playerHandler =
  (similar: Handler): Handler =>
  (url, req) => {
    if (url.pathname === "/api/v1/players/ba607b88") return { body: profile };
    if (url.pathname === "/api/v1/players/ba607b88/stats")
      return { body: statsResponse(url.searchParams.get("format") ?? "odi") };
    if (url.pathname === "/api/v1/players/ba607b88/similar") return similar(url, req);
    return undefined;
  };

describe("Historical coverage", () => {
  it("shows the actual first and last dates per format and the requested target separately", async () => {
    mockApi((url) =>
      url.pathname === "/api/v1/coverage" ? { body: { coverage, source } } : undefined,
    );
    render(
      <MemoryRouter>
        <CoveragePage />
      </MemoryRouter>,
    );
    const table = await screen.findByRole("table", { name: /imported matches per format/i });
    const testRow = within(table).getByRole("row", { name: /^test/i });
    expect(testRow).toHaveTextContent("13 Dec 2001");
    expect(within(table).getByRole("row", { name: /^t20i/i })).toHaveTextContent("17 Feb 2005");
    expect(screen.getByText(/import target: matches from 1 jan 2000 onward/i)).toBeInTheDocument();
    expect(screen.getByText(/earliest imported match is later/i)).toBeInTheDocument();
  });

  it("no longer claims the data starts in 2023 on the home page", async () => {
    mockApi((url) =>
      url.pathname === "/api/v1/coverage" ? { body: { coverage, source } } : undefined,
    );
    const { container } = render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>,
    );
    await screen.findByRole("table", { name: /imported matches per format/i });
    expect(container).not.toHaveTextContent(/from 2023 onward/i);
  });

  it("derives date-picker bounds from coverage for one format or all formats", () => {
    expect(coverageBounds(coverage, "odi")).toEqual({ min: "2002-06-20", max: "2026-10-13" });
    expect(coverageBounds(coverage)).toEqual({ min: "2001-12-13", max: "2026-10-14" });
    expect(coverageBounds(undefined)).toBeUndefined();
  });

  it("lets the player date filters reach historical dates and sends them", async () => {
    const { calls } = mockApi(playerHandler(() => undefined));
    renderAt(
      "/players/ba607b88?format=odi&from=2003-01-01&to=2005-12-31",
      "/players/:playerId",
      <PlayerPage />,
    );
    await screen.findByLabelText("Batting statistics");
    const from = screen.getByLabelText("From (match start)");
    expect(from).toHaveAttribute("min", "2002-06-20");
    expect(from).toHaveAttribute("max", "2026-10-13");
    const stats = calls.filter((c) => c.pathname.endsWith("/stats")).at(-1)!;
    expect(stats.searchParams.get("from")).toBe("2003-01-01");
    expect(stats.searchParams.get("to")).toBe("2005-12-31");
  });

  it("keeps older date ranges when comparing players", async () => {
    const { calls } = mockApi((url) => {
      if (url.pathname === "/api/v1/compare") return { body: comparison() };
      if (url.pathname.startsWith("/api/v1/players/")) return { body: profile };
      return undefined;
    });
    renderAt(
      "/compare?a=ba607b88&b=a343262c&format=odi&from=2004-01-01&to=2008-12-31",
      "/compare",
      <ComparePage />,
    );
    await screen.findByText(/applied to both players/i);
    const call = calls.find((c) => c.pathname === "/api/v1/compare")!;
    expect(call.searchParams.get("from")).toBe("2004-01-01");
    expect(call.searchParams.get("to")).toBe("2008-12-31");
  });
});

describe("Similar players", () => {
  it("lists similar players with links, scores, samples and explanations", async () => {
    const { calls } = mockApi(playerHandler(() => ({ body: similarResponse() })));
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    const list = await screen.findByRole("list", { name: "Similar players" });
    const link = within(list).getByRole("link", { name: "JE Root" });
    expect(link).toHaveAttribute("href", "/players/a343262c?format=odi&tab=similar");
    expect(within(list).getByText(/similarity 78\.4/i)).toBeInTheDocument();
    expect(within(list).getByText(/closest on batting strike rate/i)).toBeInTheDocument();
    expect(within(list).getByText(/35 matches/)).toBeInTheDocument();
    expect(screen.getAllByText(/not a prediction/i).length).toBeGreaterThan(0);
    const call = calls.find((c) => c.pathname.endsWith("/similar"))!;
    expect(call.searchParams.get("format")).toBe("odi");
    expect(call.searchParams.get("limit")).toBe("10");
    expect(call.searchParams.has("from")).toBe(false); // similarity ignores date filters
  });

  it("explains when there is not enough data instead of inventing matches", async () => {
    mockApi(
      playerHandler(() => ({
        body: similarResponse({
          eligible: false,
          available_profiles: [],
          reasons: ["4 batting innings (minimum 10)", "120 balls faced (minimum 300)"],
          results: [],
        }),
      })),
    );
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByText(/not enough odi data/i)).toBeInTheDocument();
    expect(screen.getByText("4 batting innings (minimum 10)")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Similar players" })).not.toBeInTheDocument();
  });

  it("requests another profile when the user switches it", async () => {
    const { calls } = mockApi(
      playerHandler((url) => ({
        body: similarResponse({
          profile: (url.searchParams.get("profile") as "bowling" | null) ?? "batting",
          available_profiles: ["batting", "bowling"],
        }),
      })),
    );
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Compare as"), "bowling");
    await screen.findByText(/odi bowling profiles/i);
    expect(
      calls
        .filter((c) => c.pathname.endsWith("/similar"))
        .at(-1)!
        .searchParams.get("profile"),
    ).toBe("bowling");
  });

  it("warns visibly when similarity data is stale and stays quiet when it is current", async () => {
    mockApi(playerHandler(() => ({ body: similarResponse({ features_stale: true }) })));
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByText(/similarity results are out of date/i)).toBeVisible();
  });

  it("does not show a stale warning for current similarity data", async () => {
    mockApi(playerHandler(() => ({ body: similarResponse() })));
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    await screen.findByRole("list", { name: "Similar players" });
    expect(screen.queryByText(/similarity results are out of date/i)).not.toBeInTheDocument();
  });

  it("shows API errors with a retry action", async () => {
    mockApi(
      playerHandler(() => ({
        status: 503,
        body: errorBody("similarity_unavailable", "Similarity data has not been built."),
      })),
    );
    renderAt("/players/ba607b88?format=odi&tab=similar", "/players/:playerId", <PlayerPage />);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
