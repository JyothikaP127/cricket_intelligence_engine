import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import App from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { errorBody, mockApi, type Handler } from "../test/utils";
import { readResetToken } from "./AuthPages";

// The pages are lazily loaded route chunks; load them once so the tests measure the flows.
beforeAll(async () => {
  await Promise.all([import("./AuthPages"), import("./AccountPages")]);
}, 60_000);

afterEach(() => window.history.replaceState(null, "", "/"));

const CSRF = "c".repeat(64);
const TOKEN = "Abc_def-123".repeat(4);
const NEW_PASSWORD = "Another long passphrase 42";
const session = {
  user: {
    id: 1,
    email: "fan@example.com",
    display_name: "Fan",
    created_at: "2026-10-17T10:00:00Z",
  },
  csrf_token: CSRF,
};
const GENERIC = "If an account exists for that email, a password reset link is on its way.";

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

const loggedIn =
  (extra: Handler): Handler =>
  (url, req) =>
    url.pathname === "/api/v1/auth/session" ? { body: session } : extra(url, req);

describe("forgot password", () => {
  it("is linked from the login page and shows the same message for any email", async () => {
    const { authCalls } = renderApp("/login", (url, req) =>
      url.pathname === "/api/v1/auth/password-reset/request" && req.method === "POST"
        ? { status: 202, body: { message: GENERIC } }
        : undefined,
    );
    await userEvent.click(await screen.findByRole("link", { name: "Forgot password?" }));
    expect(
      await screen.findByRole("heading", { name: "Forgot your password?" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    const send = screen.getByRole("button", { name: "Send reset link" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Email"), "fan@example.com");
    await userEvent.click(send);
    expect(await screen.findByText(GENERIC)).toBeInTheDocument();
    const call = authCalls.find((c) => c.url.pathname.endsWith("/password-reset/request"))!;
    expect(call.body).toEqual({ email: "fan@example.com" });
  }, 30_000);

  it("explains when reset emails are not available", async () => {
    renderApp("/forgot-password", (url) =>
      url.pathname === "/api/v1/auth/password-reset/request"
        ? {
            status: 503,
            body: errorBody("email_unavailable", "Password reset by email is not available yet."),
          }
        : undefined,
    );
    await userEvent.type(await screen.findByLabelText("Email"), "fan@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/not available yet/i);
  }, 30_000);
});

describe("reset password", () => {
  it("reads the token from the fragment, removes it from the address bar and sets the password", async () => {
    window.history.replaceState(null, "", `/reset-password#token=${TOKEN}`);
    const { authCalls } = renderApp("/reset-password", (url, req) =>
      url.pathname === "/api/v1/auth/password-reset/confirm" && req.method === "POST"
        ? { status: 204, body: null }
        : undefined,
    );
    expect(
      await screen.findByRole("heading", { name: "Choose a new password" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    await waitFor(() => expect(window.location.hash).toBe(""));

    await userEvent.type(screen.getByLabelText("New password"), NEW_PASSWORD);
    await userEvent.type(screen.getByLabelText("Confirm new password"), "something else");
    await userEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(screen.getByRole("alert")).toHaveTextContent("The passwords do not match.");
    expect(authCalls.some((c) => c.url.pathname.endsWith("/confirm"))).toBe(false);

    await userEvent.clear(screen.getByLabelText("Confirm new password"));
    await userEvent.type(screen.getByLabelText("Confirm new password"), NEW_PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText(/your password was changed/i)).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/login?reset=done");
    const call = authCalls.find((c) => c.url.pathname.endsWith("/password-reset/confirm"))!;
    expect(call.body).toEqual({ token: TOKEN, password: NEW_PASSWORD });
  }, 30_000);

  it("offers a new link when the token is missing, expired or used", async () => {
    window.history.replaceState(null, "", `/reset-password#token=${TOKEN}`);
    renderApp("/reset-password", (url) =>
      url.pathname === "/api/v1/auth/password-reset/confirm"
        ? {
            status: 400,
            body: errorBody("invalid_reset_token", "This password reset link is invalid."),
          }
        : undefined,
    );
    await userEvent.type(await screen.findByLabelText("New password"), NEW_PASSWORD);
    await userEvent.type(screen.getByLabelText("Confirm new password"), NEW_PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText("This reset link cannot be used")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Request a new link" })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
  }, 30_000);

  it("accepts only well-formed tokens", () => {
    expect(readResetToken(`#token=${TOKEN}`)).toBe(TOKEN);
    expect(readResetToken("")).toBeNull();
    expect(readResetToken("#token=short")).toBeNull();
    expect(readResetToken("#token=<script>alert(1)</script>xxxxxxxxxxxx")).toBeNull();
  });
});

describe("account settings", () => {
  it("changes the password with the current one and reports signed-out devices", async () => {
    let attempts = 0;
    const { authCalls } = renderApp(
      "/account",
      loggedIn((url, req) => {
        if (url.pathname !== "/api/v1/me/password" || req.method !== "POST") return undefined;
        attempts += 1;
        return attempts === 1
          ? {
              status: 403,
              body: errorBody("incorrect_password", "Your current password is not correct."),
            }
          : { body: { other_sessions_ended: 2 } };
      }),
    );
    // Two "Current password" fields exist (change and delete); the first is the change form's.
    const [currentField] = await screen.findAllByLabelText(
      "Current password",
      {},
      { timeout: 15_000 },
    );
    await userEvent.type(currentField!, "wrong password!!");
    await userEvent.type(screen.getByLabelText("New password"), NEW_PASSWORD);
    await userEvent.type(screen.getByLabelText("Confirm new password"), NEW_PASSWORD);
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("Your current password is not correct.")).toBeInTheDocument();

    const current = screen.getAllByLabelText("Current password")[0]!;
    await userEvent.clear(current);
    await userEvent.type(current, "Correct horse battery 9");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(
      await screen.findByText("Password changed. 2 other sessions were signed out."),
    ).toBeInTheDocument();
    const call = authCalls.filter((c) => c.url.pathname === "/api/v1/me/password").at(-1)!;
    expect(call.body).toEqual({
      current_password: "Correct horse battery 9",
      new_password: NEW_PASSWORD,
    });
    expect(call.headers["X-CSRF-Token"]).toBe(CSRF);
  }, 30_000);

  it("deletes the account only after the password and DELETE are entered", async () => {
    const { authCalls } = renderApp(
      "/account",
      loggedIn((url, req) =>
        url.pathname === "/api/v1/me/delete-account" && req.method === "POST"
          ? { status: 204, body: null }
          : undefined,
      ),
    );
    const button = await screen.findByRole(
      "button",
      { name: "Delete my account permanently" },
      { timeout: 15_000 },
    );
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
    expect(button).toBeDisabled();
    await userEvent.type(
      screen.getAllByLabelText("Current password")[1]!,
      "Correct horse battery 9",
    );
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "delete");
    expect(button).toBeDisabled();
    await userEvent.clear(screen.getByLabelText("Type DELETE to confirm"));
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    await userEvent.click(button);
    expect(
      await screen.findByRole("heading", { name: "Account deleted" }, { timeout: 15_000 }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/account-deleted");
    const call = authCalls.find((c) => c.url.pathname === "/api/v1/me/delete-account")!;
    expect(call.body).toEqual({ password: "Correct horse battery 9", confirm: "DELETE" });
    expect(call.headers["X-CSRF-Token"]).toBe(CSRF);
    // Signed out: the navigation offers "Log in" again.
    expect((await screen.findAllByRole("link", { name: "Log in" })).length).toBeGreaterThan(0);
  }, 30_000);
});
