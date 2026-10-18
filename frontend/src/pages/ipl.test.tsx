import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Coverage, PlayerProfileResponse } from "../api/endpoints";
import { comparison, coverage, profile, source, statsResponse } from "../test/fixtures";
import { mockApi, renderAt, type Handler } from "../test/utils";
import ComparePage from "./ComparePage";
import MatchesPage from "./MatchesPage";
import PlayerPage from "./PlayerPage";

const iplCoverage: Coverage = {
  ...coverage,
  dataset: [
    ...coverage.dataset,
    { format: "ipl", matches: 1243, first_match_date: "2008-04-18", last_match_date: "2026-05-31" },
  ],
};

const RCB = { id: 21, name: "Royal Challengers Bangalore" };
const RCB_NEW = { id: 22, name: "Royal Challengers Bengaluru" };

const iplProfile: PlayerProfileResponse = {
  ...profile,
  formats: [
    ...profile.formats,
    {
      format: "ipl",
      matches: 282,
      first_match_date: "2008-04-18",
      last_match_date: "2026-05-31",
      teams: [RCB.name, RCB_NEW.name],
      team_refs: [RCB, RCB_NEW],
    },
  ],
  coverage: iplCoverage,
};

const playerHandler: Handler = (url) => {
  if (url.pathname === "/api/v1/players/ba607b88") return { body: iplProfile };
  if (url.pathname === "/api/v1/players/ba607b88/stats")
    return { body: statsResponse(url.searchParams.get("format") ?? "odi") };
  return undefined;
};

describe("IPL on the player page", () => {
  it("offers seasons and the player's franchises and sends them as IPL filters", async () => {
    const { calls } = mockApi(playerHandler);
    renderAt("/players/ba607b88?format=ipl", "/players/:playerId", <PlayerPage />);
    await screen.findByLabelText("Batting statistics");
    expect(screen.getByText(/kept separate from international cricket/i)).toBeInTheDocument();

    const season = screen.getByLabelText("IPL season");
    const years = within(season)
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(years[0]).toBe("All seasons");
    expect(years.slice(1, 3)).toEqual(["2026", "2025"]);
    expect(years.at(-1)).toBe("2008");

    await userEvent.selectOptions(season, "2020");
    await userEvent.selectOptions(screen.getByLabelText("Playing for"), String(RCB.id));
    const last = () => calls.filter((c) => c.pathname.endsWith("/stats")).at(-1)!.searchParams;
    await screen.findByLabelText("Batting statistics");
    expect(last().get("format")).toBe("ipl");
    expect(last().get("season")).toBe("2020");
    expect(last().get("team")).toBe(String(RCB.id));
    // A season replaces the date range (the API refuses both together).
    expect(last().get("from")).toBeNull();
    expect(screen.queryByLabelText("From (match start)")).not.toBeInTheDocument();
  });

  it("labels the combined total as international only and lists IPL separately", async () => {
    mockApi(playerHandler);
    renderAt("/players/ba607b88?format=odi", "/players/:playerId", <PlayerPage />);
    await screen.findByLabelText("Batting statistics");
    const format = screen.getByLabelText("Format");
    expect(
      within(format).getByRole("option", {
        name: "All international formats combined (IPL excluded)",
      }),
    ).toBeInTheDocument();
    expect(within(format).getByRole("option", { name: "IPL" })).toBeInTheDocument();
    expect(screen.queryByLabelText("IPL season")).not.toBeInTheDocument();
    expect(
      screen.getByText(/Men's international cricket · ODI · Indian Premier League/),
    ).toBeInTheDocument();
  });
});

describe("IPL on the matches page", () => {
  const matchesBody = {
    filters: {},
    order: "newest_first",
    items: [],
    pagination: { page: 1, page_size: 20, total: 0, total_pages: 0, has_next: false },
    source,
  };

  it("shows international matches by default and IPL seasons and franchises on request", async () => {
    const { calls } = mockApi((url) => {
      if (url.pathname === "/api/v1/matches") return { body: matchesBody };
      if (url.pathname === "/api/v1/coverage") return { body: { coverage: iplCoverage, source } };
      if (url.pathname === "/api/v1/teams")
        return {
          body: {
            items: [
              { ...RCB, matches: 240, formats: ["ipl"] },
              { ...RCB_NEW, matches: 46, formats: ["ipl"] },
            ],
            pagination: { page: 1, page_size: 100, total: 2, total_pages: 1, has_next: false },
          },
        };
      return undefined;
    });
    renderAt("/matches", "/matches", <MatchesPage />);
    expect(await screen.findByText(/Showing international matches/)).toBeInTheDocument();
    expect(calls.find((c) => c.pathname === "/api/v1/matches")!.searchParams.get("format")).toBe(
      null,
    );

    await userEvent.selectOptions(screen.getByLabelText("Format"), "ipl");
    const season = await screen.findByLabelText("IPL season");
    await screen.findByRole("option", { name: "2026" });
    await userEvent.selectOptions(season, "2020");
    const franchise = screen.getByLabelText("Franchise");
    await within(franchise).findByRole("option", { name: RCB_NEW.name });
    await userEvent.selectOptions(franchise, String(RCB_NEW.id));
    expect(screen.getByText(/renamed franchises/i)).toBeInTheDocument();
    expect(screen.queryByLabelText("From (match start)")).not.toBeInTheDocument();
    const last = calls.filter((c) => c.pathname === "/api/v1/matches").at(-1)!.searchParams;
    expect([last.get("format"), last.get("season"), last.get("team")]).toEqual([
      "ipl",
      "2020",
      String(RCB_NEW.id),
    ]);
    const teams = calls.find((c) => c.pathname === "/api/v1/teams")!.searchParams;
    expect(teams.get("format")).toBe("ipl");
  });
});

describe("IPL comparisons", () => {
  it("sends one shared IPL season for both players", async () => {
    const { calls } = mockApi((url) => {
      if (url.pathname === "/api/v1/compare") return { body: comparison() };
      if (url.pathname === "/api/v1/coverage") return { body: { coverage: iplCoverage, source } };
      if (url.pathname.startsWith("/api/v1/players/")) return { body: profile };
      return undefined;
    });
    renderAt("/compare?a=ba607b88&b=a343262c&format=ipl&season=2016", "/compare", <ComparePage />);
    await screen.findByText(/applied to both players/i);
    const call = calls.find((c) => c.pathname === "/api/v1/compare")!.searchParams;
    expect([call.get("format"), call.get("season"), call.get("from")]).toEqual([
      "ipl",
      "2016",
      null,
    ]);
    expect(screen.getByLabelText("IPL season")).toHaveValue("2016");
  });
});
