import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { Loading } from "../components/ui";
import { useAuth } from "./AuthContext";

/** Renders children for logged-in users; otherwise redirects to /login?next=<this page>. */
export default function RequireAuth({ children }: { children: ReactNode }) {
  const { status, signedOut } = useAuth();
  const location = useLocation();
  if (status === "loading") return <Loading label="Checking your session" />;
  if (status === "anonymous") {
    if (signedOut) return <Navigate to="/" replace />; // after a deliberate logout
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  return <>{children}</>;
}
