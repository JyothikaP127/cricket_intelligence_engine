import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";

import { useAuth } from "../auth/AuthContext";

const NAV = [
  { to: "/", label: "Home", end: true },
  { to: "/players", label: "Players" },
  { to: "/compare", label: "Compare" },
  { to: "/matches", label: "Matches" },
  { to: "/coverage", label: "Coverage & About" },
];

export const ATTRIBUTION_TEXT = "Ball-by-ball data from Cricsheet, licensed under ODC-BY 1.0.";

function navClass({ isActive }: { isActive: boolean }) {
  return `block rounded-md px-3 py-2 text-sm font-medium ${
    isActive ? "bg-pitch-900 text-white" : "text-pitch-50 hover:bg-pitch-800"
  }`;
}

function AccountNav({ className = "flex gap-1" }: { className?: string }) {
  const { status, user } = useAuth();
  if (status === "loading") return null;
  const items =
    status === "authenticated"
      ? [
          { to: "/favorites", label: "Favourites" },
          { to: "/saved", label: "Saved" },
          { to: "/account", label: user?.display_name || "Account" },
        ]
      : [
          { to: "/login", label: "Log in" },
          { to: "/register", label: "Register" },
        ];
  return (
    <ul className={className}>
      {items.map((item) => (
        <li key={item.to}>
          <NavLink to={item.to} className={navClass}>
            {item.label}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

export default function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const [lastPath, setLastPath] = useState(location.pathname);
  if (location.pathname !== lastPath) {
    // Close the mobile menu after navigating.
    setLastPath(location.pathname);
    setOpen(false);
  }

  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <header className="bg-pitch-700 text-white shadow">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3">
          <NavLink to="/" className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <span
              aria-hidden="true"
              className="inline-block h-6 w-6 rounded-full border-2 border-white bg-leather-600"
            />
            Cricket Intelligence
          </NavLink>
          <button
            type="button"
            className="rounded-md border border-pitch-100/40 px-3 py-1.5 text-sm md:hidden"
            aria-expanded={open}
            aria-controls="primary-nav"
            onClick={() => setOpen((o) => !o)}
          >
            Menu
          </button>
          <nav aria-label="Primary" className="hidden md:block">
            <ul className="flex gap-1">
              {NAV.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end={item.end} className={navClass}>
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <nav aria-label="Account" className="hidden md:block">
            <AccountNav />
          </nav>
        </div>
        {open && (
          <nav
            id="primary-nav"
            aria-label="Primary (mobile)"
            className="border-t border-pitch-600 md:hidden"
          >
            <ul className="mx-auto max-w-6xl space-y-1 px-4 py-2">
              {NAV.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end={item.end} className={navClass}>
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
            <AccountNav className="mx-auto max-w-6xl space-y-1 border-t border-pitch-600 px-4 py-2" />
          </nav>
        )}
      </header>

      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:py-8">
        <Outlet />
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-4 text-sm text-slate-600 sm:flex-row sm:justify-between">
          <p>
            Ball-by-ball data from{" "}
            <a
              className="font-medium text-pitch-800 underline"
              href="https://cricsheet.org"
              target="_blank"
              rel="noreferrer"
            >
              Cricsheet
            </a>
            , licensed under the{" "}
            <a
              className="font-medium text-pitch-800 underline"
              href="http://opendatacommons.org/licenses/by/1.0/"
              target="_blank"
              rel="noreferrer"
            >
              Open Data Commons Attribution License 1.0
            </a>
            .
          </p>
          <p>Statistics cover imported matches only — not complete career records.</p>
        </div>
      </footer>
    </div>
  );
}
