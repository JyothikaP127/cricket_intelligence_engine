import { describe, expect, it } from "vitest";

import { dateRangeError, positiveInt, readStatsFilters, validDate, withParams } from "./filters";
import {
  INTERNATIONAL_FORMATS,
  UNAVAILABLE,
  date,
  dismissalText,
  figures,
  formatLabel,
  highestScore,
  int,
  iplSeasons,
  num,
  seasonRange,
  percent,
} from "./format";

describe("null values are never shown as zero", () => {
  it.each([null, undefined])("renders %s as an em dash", (value) => {
    expect(num(value)).toBe(UNAVAILABLE);
    expect(int(value)).toBe(UNAVAILABLE);
    expect(percent(value)).toBe(UNAVAILABLE);
    expect(highestScore(value, null)).toBe(UNAVAILABLE);
    expect(figures(value, 20)).toBe(UNAVAILABLE);
    expect(date(value)).toBe(UNAVAILABLE);
  });

  it("keeps genuine zeros as zeros", () => {
    expect(num(0)).toBe("0.00");
    expect(int(0)).toBe("0");
    expect(figures(0, 31)).toBe("0/31");
    expect(highestScore(0, false)).toBe("0");
  });
});

describe("formatting", () => {
  it("formats cricket notation", () => {
    expect(highestScore(166, true)).toBe("166*");
    expect(num(64.583, 2)).toBe("64.58");
    expect(formatLabel("t20i")).toBe("T20I");
    expect(formatLabel("ipl")).toBe("IPL");
    expect(formatLabel("all")).toBe("All international formats (combined)");
    expect(date("2024-01-03")).toBe("3 Jan 2024");
  });

  it.each([
    [
      {
        dismissal_kind: "caught",
        bowler: { id: "b", name: "Bowler" },
        fielders: [{ id: "f", name: "Fielder" }],
      },
      "c Fielder b Bowler",
    ],
    [
      { dismissal_kind: "caught and bowled", bowler: { id: "b", name: "Bowler" }, fielders: [] },
      "c & b Bowler",
    ],
    [{ dismissal_kind: "bowled", bowler: { id: "b", name: "Bowler" }, fielders: [] }, "b Bowler"],
    [{ dismissal_kind: "lbw", bowler: { id: "b", name: "Bowler" }, fielders: [] }, "lbw b Bowler"],
    [
      {
        dismissal_kind: "stumped",
        bowler: { id: "b", name: "Bowler" },
        fielders: [{ id: "k", name: "Keeper" }],
      },
      "st Keeper b Bowler",
    ],
    [
      { dismissal_kind: "run out", bowler: null, fielders: [{ id: "a", name: "A" }, null] },
      "run out (A/sub)",
    ],
    [{ dismissal_kind: "timed out", bowler: null, fielders: [] }, "timed out"],
    [{ dismissal_kind: "retired hurt", bowler: null, fielders: [] }, "retired hurt"],
    [{ dismissal_kind: null, bowler: null, fielders: [] }, "not out"],
  ])("dismissal text %#", (row, expected) => {
    expect(dismissalText({ not_out: row.dismissal_kind === null, ...row })).toBe(expected);
  });
});

describe("filter validation", () => {
  it("rejects invalid dates, ranges and numbers before any request", () => {
    expect(validDate("2024-02-30x")).toBeUndefined();
    expect(validDate("2024-02-01")).toBe("2024-02-01");
    expect(dateRangeError("2024-02-01", "2024-01-01")).toMatch(/must not be earlier/);
    expect(dateRangeError("2024-01-01", "2024-01-01")).toBeNull();
    expect(positiveInt("0")).toBeUndefined();
    expect(positiveInt("5", 4)).toBeUndefined();
    expect(positiveInt("3", 4)).toBe(3);
  });

  it("reads only valid shared filters from the URL", () => {
    const filters = readStatsFilters(
      new URLSearchParams("format=T20&from=2024-01-01&innings=9&opponent=13"),
    );
    expect(filters).toEqual({
      format: undefined,
      from: "2024-01-01",
      to: undefined,
      opponent: 13,
      venue: undefined,
      innings: undefined,
    });
  });

  it("drops empty values and resets the page when a filter changes", () => {
    const next = withParams(new URLSearchParams("q=a&page=3&format=odi"), {
      format: "",
      from: "2024-01-01",
    });
    expect(next.toString()).toBe("q=a&from=2024-01-01");
  });

  it("lists IPL seasons from 2008 and turns a season into its calendar year", () => {
    expect(iplSeasons("2026-05-31")).toEqual(Array.from({ length: 19 }, (_, i) => 2026 - i));
    expect(iplSeasons(null)).toEqual([]);
    expect(seasonRange(2020)).toEqual({ from: "2020-01-01", to: "2020-12-31" });
    expect(INTERNATIONAL_FORMATS).not.toContain("ipl");
  });
});
