/**
 * Authentication state for the app. Session cookies are HttpOnly (JavaScript never sees the
 * tokens); this context only knows who is logged in and keeps the CSRF token in memory.
 *
 * On load: GET /auth/session; if the access token expired, POST /auth/refresh once.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { ApiError, onSessionExpired, refreshSession, setCsrfToken } from "../api/client";
import type { SessionResponse, UserOut } from "../api/endpoints";
import { auth } from "../api/endpoints";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

export interface AuthState {
  status: AuthStatus;
  user: UserOut | null;
  /** Set when a session ended unexpectedly (expired or revoked); cleared on the next login. */
  expired: boolean;
  /** True right after the user deliberately logged out (protected pages then go home). */
  signedOut: boolean;
  login: (email: string, password: string) => Promise<UserOut>;
  register: (email: string, password: string, displayName?: string) => Promise<UserOut>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
  /** Forget a session the server has already ended (password reset, account deletion). */
  forgetSession: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<UserOut | null>(null);
  const [expired, setExpired] = useState(false);
  const [signedOut, setSignedOut] = useState(false);

  const accept = useCallback((session: SessionResponse) => {
    setCsrfToken(session.csrf_token);
    setUser(session.user);
    setStatus("authenticated");
    setExpired(false);
    setSignedOut(false);
    return session.user;
  }, []);

  const clear = useCallback((wasExpired: boolean, deliberate = false) => {
    setCsrfToken(null);
    setUser(null);
    setStatus("anonymous");
    setExpired(wasExpired);
    setSignedOut(deliberate);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const session = await auth.session();
        if (!cancelled) accept(session);
      } catch (error) {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 401) {
          const refreshed = await refreshSession();
          if (cancelled) return;
          if (refreshed) accept(refreshed as SessionResponse);
          else clear(false);
        } else {
          clear(false); // API unavailable: browse anonymously; public pages still work.
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [accept, clear]);

  useEffect(() => onSessionExpired(() => clear(true)), [clear]);

  const value = useMemo<AuthState>(
    () => ({
      status,
      user,
      expired,
      signedOut,
      login: async (email, password) => accept(await auth.login(email, password)),
      register: async (email, password, displayName) =>
        accept(await auth.register(email, password, displayName)),
      logout: async () => {
        try {
          await auth.logout();
        } finally {
          clear(false, true);
        }
      },
      logoutAll: async () => {
        await auth.logoutAll();
        clear(false, true);
      },
      forgetSession: () => clear(false, true),
    }),
    [status, user, expired, signedOut, accept, clear],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

/** Only internal paths are accepted as a post-login destination (no open redirects). */
export function safeNext(next: string | null | undefined, fallback = "/account"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) {
    return fallback;
  }
  return next;
}
