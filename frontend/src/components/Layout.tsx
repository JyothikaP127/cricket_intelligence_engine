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
  return `block rounded-full px-3.5 py-2 text-sm font-semibold whitespace-nowrap transition ${
    isActive
      ? "bg-pitch-800 text-white shadow-md shadow-pitch-900/20"
      : "text-pitch-950 hover:bg-pitch-100 hover:text-pitch-900"
  }`;
}

/** A cricket ball: red leather with a cream seam (decorative). */
export function BallLogo({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={className}>
      <defs>
        <radialGradient id="ball-shine" cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#ff6b6b" />
          <stop offset="55%" stopColor="#c81e2c" />
          <stop offset="100%" stopColor="#7f1018" />
        </radialGradient>
      </defs>
      <circle cx="16" cy="16" r="15" fill="url(#ball-shine)" />
      <path
        d="M7 5.5c4.5 5.5 4.5 15.5 0 21M25 5.5c-4.5 5.5-4.5 15.5 0 21"
        fill="none"
        stroke="#fff4d6"
        strokeWidth="1.6"
        strokeDasharray="2 1.6"
        strokeLinecap="round"
      />
    </svg>
  );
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
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-full focus:bg-white focus:px-4 focus:py-2 focus:font-semibold focus:shadow-lg"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-40 border-b border-pitch-100/80 bg-cream-50/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3">
          <NavLink
            to="/"
            className="flex items-center gap-2.5 rounded-full font-display text-lg font-extrabold tracking-tight text-pitch-950"
          >
            <BallLogo />
            <span>
              Cricket <span className="text-pitch-700">Intelligence</span>
            </span>
          </NavLink>
          <button
            type="button"
            className="rounded-full border border-pitch-200 bg-white px-4 py-1.5 text-sm font-semibold text-pitch-900 shadow-sm lg:hidden"
            aria-expanded={open}
            aria-controls="primary-nav"
            onClick={() => setOpen((o) => !o)}
          >
            Menu
          </button>
          <nav aria-label="Primary" className="hidden lg:block">
            <ul className="flex gap-1 rounded-full bg-white/70 p-1 ring-1 ring-pitch-100">
              {NAV.map((item) => (
                <li key={item.to}>
                  <NavLink to={item.to} end={item.end} className={navClass}>
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <nav aria-label="Account" className="hidden lg:block">
            <AccountNav />
          </nav>
        </div>
        {open && (
          <nav
            id="primary-nav"
            aria-label="Primary (mobile)"
            className="border-t border-pitch-100 bg-cream-50 lg:hidden"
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
            <AccountNav className="mx-auto max-w-6xl space-y-1 border-t border-pitch-100 px-4 py-2" />
          </nav>
        )}
      </header>

      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:py-10">
        <Outlet />
      </main>

      <footer className="mt-8 bg-pitch-950 text-pitch-50">
        <div
          aria-hidden="true"
          className="h-1.5 bg-gradient-to-r from-pitch-500 via-sun-400 to-ball-500"
        />
        <div className="mx-auto grid max-w-6xl gap-3 px-4 py-6 text-sm sm:grid-cols-2">
          <p>
            International and IPL ball-by-ball data from{" "}
            <a
              className="font-semibold text-sun-200 underline underline-offset-2 hover:text-white"
              href="https://cricsheet.org"
              target="_blank"
              rel="noreferrer"
            >
              Cricsheet
            </a>
            , licensed under the{" "}
            <a
              className="font-semibold text-sun-200 underline underline-offset-2 hover:text-white"
              href="http://opendatacommons.org/licenses/by/1.0/"
              target="_blank"
              rel="noreferrer"
            >
              Open Data Commons Attribution License 1.0
            </a>
            .
          </p>
          <p className="sm:text-right">
            Statistics cover imported matches only — not complete career records. Player photos from
            Wikimedia Commons; each photo&apos;s author and licence are credited on the
            player&apos;s profile.
          </p>
        </div>
      </footer>
    </div>
  );
}
