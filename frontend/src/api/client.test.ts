import { describe, expect, it } from "vitest";

import { mockApi, networkDown } from "../test/utils";
import { ApiError, apiGet, buildUrl } from "./client";
import { api } from "./endpoints";

describe("buildUrl", () => {
  it("omits empty values so only meaningful parameters reach the strict API", () => {
    expect(buildUrl("/players", { q: "kohli", page: 2, from: "", to: undefined, x: null })).toBe(
      "/api/v1/players?q=kohli&page=2",
    );
    expect(buildUrl("/coverage")).toBe("/api/v1/coverage");
  });
});

describe("apiGet", () => {
  it("returns parsed JSON for successful responses", async () => {
    mockApi(() => ({ body: { ok: true } }));
    await expect(apiGet<{ ok: boolean }>("/coverage")).resolves.toEqual({ ok: true });
  });

  it("parses the API error envelope including the request ID", async () => {
    mockApi(() => ({
      status: 422,
      body: {
        error: {
          code: "invalid_date_range",
          message: "'to' must not be earlier than 'from'.",
          request_id: "abc",
        },
      },
    }));
    const error = await apiGet("/players/x/stats").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: "invalid_date_range", requestId: "abc" });
    expect((error as ApiError).isUnavailable).toBe(false);
  });

  it("reports an unreachable backend as unavailable", async () => {
    networkDown();
    const error = (await apiGet("/coverage").catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("network_error");
    expect(error.isUnavailable).toBe(true);
  });

  it("treats 503 database_unavailable as unavailable", async () => {
    mockApi(() => ({
      status: 503,
      body: { error: { code: "database_unavailable", message: "down" } },
    }));
    const error = (await apiGet("/coverage").catch((e: unknown) => e)) as ApiError;
    expect(error.isUnavailable).toBe(true);
  });
});

describe("typed endpoints", () => {
  it("sends comparison filters once, shared by both players", async () => {
    const { calls } = mockApi(() => ({ body: {} }));
    await api.compare("ba607b88", "a343262c", {
      format: "odi",
      from: "2023-01-01",
      phase: "death",
    });
    const url = calls[0]!;
    expect(url.pathname).toBe("/api/v1/compare");
    expect([...url.searchParams.keys()].sort()).toEqual([
      "format",
      "from",
      "phase",
      "player_a",
      "player_b",
    ]);
    expect(url.searchParams.getAll("format")).toEqual(["odi"]);
  });

  it("only sends combined=true when a combined total is explicitly requested", async () => {
    const { calls } = mockApi(() => ({ body: {} }));
    await api.playerStats("ba607b88", { format: "test" });
    await api.playerStats("ba607b88", { combined: true });
    expect(calls[0]!.search).toBe("?format=test");
    expect(calls[1]!.search).toBe("?combined=true");
  });
});
