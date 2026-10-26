import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { beforeAll, describe, expect, it } from "vitest";

import App from "../App";
import { comparison, profile, statsResponse } from "../test/fixtures";
import { errorBody, mockApi, type Handler } from "../test/utils";
import { AuthProvider, safeNext } from "./AuthContext";

// These tests render the whole app, whose pages are lazily loaded route chunks. In a test run
// each chunk is compiled on first use, which can take seconds when every worker is busy; that
// delay used to fall inside the assertions' wait windows and made the tests flaky. Loading the
// modules once up front means React.lazy resolves them from the module cache, so the tests
// measure the auth flows rather than on-demand compilation.
beforeAll(async () => {
  await Promise.all([
    import("../pages/AuthPages"),
    import("../pages/AccountPages"),
    import("../pages/ComparePage"),
    import("../pages/PlayerPage"),
  ]);
}, 60_000);

const CSRF = "c".repeat(64);
const session = {
  user: {
    id: 1,
    email: "fan@example.com",
    display_name: "Fan",
    created_at: "2026-10-17T10:00:00Z",
  },
  csrf_token: CSRF,
};

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

function renderApp(path: string, handler: Handler) {
  const api = mockApi(handler);
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
        <LocationProbe />
      </AuthProvider>
    </MemoryRouter>,
  );
  return api;
}

const loggedIn: Handler = (url) =>
  url.pathname === "/api/v1/auth/session" ? { body: session } : undefined;
const favoritesBody = (ids: string[]) => ({
  items: ids.map((id) => ({
    player: { id, name: id === "ba607b88" ? "V Kohli" : "JE Root" },
    formats: ["odi"],
    matches: 5,
    last_match_date: "2024-03-01",
    added_at: "2026-10-17T10:00:00Z",
  })),
  total: ids.length,
});

describe("authentication flows", () => {
  it("redirects anonymous visitors from protected pages to login and back after logging in", async () => {
    const { authCalls } = renderApp("/favorites", (url, req) => {
      if (url.pathname === "/api/v1/auth/login" && req.method === "POST") return { body: session };
      if (url.pathname === "/api/v1/me/favorites") return { body: favoritesBody([]) };
      return undefined;
    });
    expect(await screen.findByRole("heading", { name: "Log in" })).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/login?next=%2Ffavorites");
    expect(screen.getByText(/log in to continue/i)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Email"), "fan@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Correct horse battery 9");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    // The favourites page is a lazily loaded route chunk (preloaded above).
    expect(
      await screen.findByRole("heading", { name: "Favourite players" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/favorites");
    const login = authCalls.find((c) => c.url.pathname === "/api/v1/auth/login")!;
    expect(login.body).toEqual({ email: "fan@example.com", password: "Correct horse battery 9" });
    // The nav now shows account links instead of "Log in".
    expect(screen.getAllByRole("link", { name: "Fan" }).length).toBeGreaterThan(0);
  }, 30_000); // renders the whole app with lazily loaded routes

  it("shows one generic message for failed logins and clears the password", async () => {
    renderApp("/login", (url) =>
      url.pathname === "/api/v1/auth/login"
        ? { status: 401, body: errorBody("invalid_credentials", "Invalid email or password.") }
        : undefined,
    );
    await userEvent.type(await screen.findByLabelText("Email"), "fan@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong password");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    // The header's home link carries the public site name.
    expect(screen.getByRole("link", { name: "Cricket Atlas" })).toHaveAttribute("href", "/");
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("validates registration locally and shows server password rules", async () => {
    const { authCalls } = renderApp("/register", (url) =>
      url.pathname === "/api/v1/auth/register"
        ? {
            status: 422,
            body: {
              error: {
                code: "weak_password",
                message: "Choose a stronger password.",
                request_id: "r1",
                details: [{ loc: ["body", "password"], msg: "This password is too common." }],
              },
            },
          }
        : undefined,
    );
    await userEvent.type(await screen.findByLabelText("Email"), "not-an-email");
    await userEvent.type(screen.getByLabelText("Password"), "short");
    await userEvent.type(screen.getByLabelText("Confirm password"), "different");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    const problems = await screen.findByRole("alert");
    expect(problems).toHaveTextContent("valid email");
    expect(problems).toHaveTextContent("at least 12");
    expect(problems).toHaveTextContent("do not match");
    expect(authCalls.some((c) => c.url.pathname === "/api/v1/auth/register")).toBe(false);

    await userEvent.clear(screen.getByLabelText("Email"));
    await userEvent.type(screen.getByLabelText("Email"), "fan@example.com");
    await userEvent.clear(screen.getByLabelText("Password"));
    await userEvent.type(screen.getByLabelText("Password"), "password1234");
    await userEvent.clear(screen.getByLabelText("Confirm password"));
    await userEvent.type(screen.getByLabelText("Confirm password"), "password1234");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("This password is too common.")).toBeInTheDocument();
  });

  it("restores a session on load, refreshing an expired access token once", async () => {
    const { authCalls } = renderApp("/account", (url) => {
      if (url.pathname === "/api/v1/auth/session")
        return { status: 401, body: errorBody("session_expired", "expired") };
      if (url.pathname === "/api/v1/auth/refresh") return { body: session };
      return undefined;
    });
    expect(await screen.findByText("fan@example.com")).toBeInTheDocument();
    expect(authCalls.filter((c) => c.url.pathname === "/api/v1/auth/refresh")).toHaveLength(1);
  });

  it("sends the user to login when the session expires mid-use", async () => {
    renderApp("/favorites", (url) => {
      if (url.pathname === "/api/v1/auth/session") return { body: session };
      if (url.pathname === "/api/v1/me/favorites")
        return { status: 401, body: errorBody("session_expired", "Your session has ended.") };
      if (url.pathname === "/api/v1/auth/refresh")
        return { status: 401, body: errorBody("session_revoked", "ended") };
      return undefined;
    });
    expect(
      await screen.findByText(/your session has ended\. please log in again/i),
    ).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/login?next=%2Ffavorites");
  });

  it("logs out and returns to anonymous navigation", async () => {
    const { authCalls } = renderApp("/account", (url) => {
      if (url.pathname === "/api/v1/auth/session") return { body: session };
      if (url.pathname === "/api/v1/auth/logout") return { status: 204, body: null };
      return undefined;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Log out" }));
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/$/));
    const logout = authCalls.find((c) => c.url.pathname === "/api/v1/auth/logout")!;
    expect(logout.headers["X-CSRF-Token"]).toBe(CSRF);
    expect((await screen.findAllByRole("link", { name: "Log in" })).length).toBeGreaterThan(0);
  });

  it("only accepts internal post-login destinations", () => {
    expect(safeNext("/saved/3?x=1")).toBe("/saved/3?x=1");
    for (const bad of ["https://evil.example", "//evil.example", "/\\evil", "", null]) {
      expect(safeNext(bad)).toBe("/account");
    }
  });
});

describe("favourites", () => {
  it("lists favourites, removes one with the CSRF header, and shows the empty state", async () => {
    let ids = ["ba607b88", "a343262c"];
    const { authCalls } = renderApp("/favorites", (url, req) => {
      if (url.pathname === "/api/v1/auth/session") return { body: session };
      if (url.pathname === "/api/v1/me/favorites") return { body: favoritesBody(ids) };
      if (url.pathname.startsWith("/api/v1/me/favorites/") && req.method === "DELETE") {
        ids = ids.filter((id) => !url.pathname.endsWith(id));
        return { status: 204, body: null };
      }
      return undefined;
    });
    expect(await screen.findByRole("link", { name: "V Kohli" })).toHaveAttribute(
      "href",
      "/players/ba607b88",
    );
    await userEvent.click(screen.getByRole("button", { name: "Remove V Kohli from favourites" }));
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "V Kohli" })).not.toBeInTheDocument(),
    );
    const del = authCalls.find((c) => c.method === "DELETE")!;
    expect(del.headers["X-CSRF-Token"]).toBe(CSRF);
    await userEvent.click(screen.getByRole("button", { name: "Remove JE Root from favourites" }));
    expect(await screen.findByText(/no favourite players yet/i)).toBeInTheDocument();
  });

  it("shows an error with retry when favourites cannot load", async () => {
    renderApp("/favorites", (url) => {
      if (url.pathname === "/api/v1/auth/session") return { body: session };
      if (url.pathname === "/api/v1/me/favorites")
        return { status: 503, body: errorBody("database_unavailable", "down") };
      return undefined;
    });
    expect(await screen.findByText(/statistics service is unavailable/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("adds a favourite from a player profile; anonymous visitors see a login prompt", async () => {
    let ids: string[] = [];
    const handler: Handler = (url, req) => {
      if (url.pathname === "/api/v1/players/ba607b88") return { body: profile };
      if (url.pathname === "/api/v1/players/ba607b88/stats") return { body: statsResponse("odi") };
      if (url.pathname === "/api/v1/me/favorites") return { body: favoritesBody(ids) };
      if (url.pathname === "/api/v1/me/favorites/ba607b88" && req.method === "PUT") {
        ids = ["ba607b88"];
        return {
          status: 201,
          body: { player: { id: "ba607b88", name: "V Kohli" }, created: true },
        };
      }
      return loggedIn(url, req);
    };
    const { authCalls } = renderApp("/players/ba607b88", handler);
    await userEvent.click(
      await screen.findByRole("button", { name: /add v kohli to favourites/i }),
    );
    expect(await screen.findByRole("button", { name: /in favourites/i })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(authCalls.find((c) => c.method === "PUT")!.headers["X-CSRF-Token"]).toBe(CSRF);
  });

  it("asks anonymous visitors to log in instead of showing the button", async () => {
    renderApp("/players/ba607b88", (url) => {
      if (url.pathname === "/api/v1/players/ba607b88") return { body: profile };
      if (url.pathname === "/api/v1/players/ba607b88/stats") return { body: statsResponse("odi") };
      return undefined;
    });
    const prompt = await screen.findByText(/to save favourite players/i);
    expect(within(prompt).getByRole("link", { name: "Log in" })).toHaveAttribute(
      "href",
      "/login?next=%2Fplayers%2Fba607b88",
    );
  });
});

describe("saved comparisons", () => {
  const saved = {
    id: 7,
    title: "Openers",
    player_a: { id: "ba607b88", name: "V Kohli" },
    player_b: { id: "a343262c", name: "JE Root" },
    filters: comparison().filters,
    created_at: "2026-10-17T10:00:00Z",
    updated_at: "2026-10-17T10:00:00Z",
  };

  it("saves the shared filters shown on the compare page (configuration only)", async () => {
    const { authCalls } = renderApp(
      "/compare?a=ba607b88&b=a343262c&format=odi&from=2023-01-01&to=2024-12-31",
      (url, req) => {
        if (url.pathname === "/api/v1/compare") return { body: comparison() };
        if (url.pathname.startsWith("/api/v1/players/")) return { body: profile };
        if (url.pathname === "/api/v1/me/comparisons" && req.method === "POST")
          return { status: 201, body: saved };
        return loggedIn(url, req);
      },
    );
    await userEvent.type(await screen.findByLabelText("Title (optional)"), "Openers");
    await userEvent.click(screen.getByRole("button", { name: "Save comparison" }));
    expect(await screen.findByRole("link", { name: /open saved comparison/i })).toHaveAttribute(
      "href",
      "/saved/7",
    );
    const post = authCalls.find(
      (c) => c.method === "POST" && c.url.pathname === "/api/v1/me/comparisons",
    )!;
    expect(post.headers["X-CSRF-Token"]).toBe(CSRF);
    expect(post.body).toEqual({
      title: "Openers",
      player_a: "ba607b88",
      player_b: "a343262c",
      format: "odi",
      from: "2023-01-01",
      to: "2024-12-31",
      opponent: null,
      venue: null,
      innings: null,
      phase: null,
    });
  });

  it("lists, re-runs, renames and deletes saved comparisons", async () => {
    let items = [saved];
    const { authCalls } = renderApp("/saved", (url, req) => {
      if (url.pathname === "/api/v1/me/comparisons")
        return {
          body: {
            items,
            pagination: {
              page: 1,
              page_size: 20,
              total: items.length,
              total_pages: 1,
              has_next: false,
            },
          },
        };
      if (url.pathname === "/api/v1/me/comparisons/7/result")
        return { body: { saved: items[0], result: comparison() } };
      if (url.pathname === "/api/v1/me/comparisons/7" && req.method === "PATCH") {
        items = [{ ...saved, title: (req.body as { title: string }).title }];
        return { body: items[0] };
      }
      if (url.pathname === "/api/v1/me/comparisons/7" && req.method === "DELETE") {
        items = [];
        return { status: 204, body: null };
      }
      return loggedIn(url, req);
    });
    await userEvent.click(await screen.findByRole("link", { name: "Openers" }));
    expect(await screen.findByText(/applied to both players/i)).toBeInTheDocument(); // re-run result
    const title = screen.getByLabelText("Title (optional)");
    await userEvent.clear(title);
    await userEvent.type(title, "Renamed");
    await userEvent.click(screen.getByRole("button", { name: "Save title" }));
    await waitFor(() => expect(authCalls.some((c) => c.method === "PATCH")).toBe(true));
    expect(authCalls.find((c) => c.method === "PATCH")!.body).toEqual({ title: "Renamed" });
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByText(/no saved comparisons yet/i)).toBeInTheDocument();
  });

  it("shows not found for a comparison owned by someone else", async () => {
    renderApp("/saved/99", (url, req) =>
      url.pathname === "/api/v1/me/comparisons/99/result"
        ? {
            status: 404,
            body: errorBody("comparison_not_found", "No saved comparison with this ID."),
          }
        : loggedIn(url, req),
    );
    expect(await screen.findByText("No saved comparison with this ID.")).toBeInTheDocument();
  });
});
