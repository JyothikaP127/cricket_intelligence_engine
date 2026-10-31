import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import type { SavedComparison } from "../api/endpoints";
import { me } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import PlayerAvatar from "../components/PlayerAvatar";
import {
  Card,
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
  Pagination,
  buttonClass,
  inputClass,
  labelClass,
  secondaryButtonClass,
} from "../components/ui";
import { keyOf } from "../lib/filters";
import { date, dateRange, formatLabel } from "../lib/format";
import { useApi } from "../lib/useApi";
import { FormError, MIN_PASSWORD, ProblemList, newPasswordProblems } from "./AuthPages";
import { ComparisonResult } from "./ComparePage";

export function AccountPage() {
  const { user, logout, logoutAll } = useAuth();
  const [error, setError] = useState<unknown>(null);
  if (!user) return null;
  return (
    <div className="space-y-6">
      <PageHeader
        title="Your account"
        crumbs={[{ label: "Home", to: "/" }, { label: "Account" }]}
      />
      <Card title="Profile">
        <dl className="grid gap-2 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-slate-600">Email</dt>
            <dd className="font-medium">{user.email}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Display name</dt>
            <dd>{user.display_name ?? "—"}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Member since</dt>
            <dd>{date(user.created_at.slice(0, 10))}</dd>
          </div>
        </dl>
      </Card>
      <div className="grid gap-4 sm:grid-cols-2">
        <Link
          to="/favorites"
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-pitch-600"
        >
          <h2 className="font-semibold">Favourite players</h2>
          <p className="mt-1 text-sm text-slate-600">Quick links to the players you follow.</p>
        </Link>
        <Link
          to="/saved"
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-pitch-600"
        >
          <h2 className="font-semibold">Saved comparisons</h2>
          <p className="mt-1 text-sm text-slate-600">
            Re-run comparisons on the latest imported data.
          </p>
        </Link>
      </div>
      <Card title="Sessions">
        <p className="mb-3 text-sm text-slate-600">
          Sessions use secure cookies and expire automatically. Log out everywhere if you used a
          shared computer.
        </p>
        {Boolean(error) && (
          <div className="mb-3">
            <ErrorState error={error} />
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <button type="button" className={buttonClass} onClick={() => void logout()}>
            Log out
          </button>
          <button
            type="button"
            className={secondaryButtonClass}
            onClick={async () => {
              try {
                await logoutAll();
              } catch (e) {
                setError(e);
              }
            }}
          >
            Log out everywhere
          </button>
        </div>
      </Card>
      <ChangePasswordCard />
      <DeleteAccountCard />
    </div>
  );
}

function ChangePasswordCard() {
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const problems = newPasswordProblems(password, confirm);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    setError(null);
    setDone(null);
    if (problems.length || !current) return;
    setBusy(true);
    try {
      const { other_sessions_ended: ended } = await me.changePassword(current, password);
      setDone(
        ended === 0
          ? "Password changed."
          : `Password changed. ${ended} other ${ended === 1 ? "session was" : "sessions were"} signed out.`,
      );
      setCurrent("");
      setPassword("");
      setConfirm("");
      setTouched(false);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Change password">
      <form onSubmit={submit} className="max-w-md space-y-4" noValidate>
        <p className="text-sm text-slate-600">
          Other devices are signed out after the change; this one stays signed in.
        </p>
        <div>
          <label htmlFor="change-current" className={labelClass}>
            Current password
          </label>
          <input
            id="change-current"
            type="password"
            autoComplete="current-password"
            className={inputClass}
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="change-new" className={labelClass}>
            New password
          </label>
          <input
            id="change-new"
            type="password"
            autoComplete="new-password"
            className={inputClass}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-describedby="change-new-hint"
          />
          <p id="change-new-hint" className="mt-1 text-xs text-slate-600">
            At least {MIN_PASSWORD} characters; avoid common passwords and your email name.
          </p>
        </div>
        <div>
          <label htmlFor="change-confirm" className={labelClass}>
            Confirm new password
          </label>
          <input
            id="change-confirm"
            type="password"
            autoComplete="new-password"
            className={inputClass}
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
        </div>
        {touched && (
          <ProblemList
            problems={current ? problems : ["Enter your current password.", ...problems]}
          />
        )}
        <FormError error={error} />
        {done && (
          <p role="status" className="text-sm font-medium text-pitch-800">
            {done}
          </p>
        )}
        <button type="submit" className={buttonClass} disabled={busy}>
          {busy ? "Changing…" : "Change password"}
        </button>
      </form>
    </Card>
  );
}

function DeleteAccountCard() {
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [confirmText, setConfirmText] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const ready = confirmText === "DELETE" && password.length > 0;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setError(null);
    setBusy(true);
    try {
      await me.deleteAccount(password);
      // The confirmation page forgets the (already ended) session once it is shown; doing it
      // here would let the route guard redirect before this navigation completes.
      navigate("/account-deleted", { replace: true, state: { accountDeleted: true } });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby="delete-account-title"
      className="rounded-2xl border border-red-200 bg-red-50/60 p-5 shadow-sm"
    >
      <h2 id="delete-account-title" className="text-lg font-semibold text-red-900">
        Delete account
      </h2>
      <p className="mt-1 text-sm text-red-900">
        This permanently deletes your account, your favourite players and your saved comparisons,
        and signs you out on every device. It cannot be undone. Cricket statistics are not affected.
      </p>
      <form onSubmit={submit} className="mt-4 max-w-md space-y-4" noValidate>
        <div>
          <label htmlFor="delete-password" className={labelClass}>
            Current password
          </label>
          <input
            id="delete-password"
            type="password"
            autoComplete="current-password"
            className={inputClass}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="delete-confirm" className={labelClass}>
            Type DELETE to confirm
          </label>
          <input
            id="delete-confirm"
            autoComplete="off"
            className={inputClass}
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
          />
        </div>
        <FormError error={error} />
        <button
          type="submit"
          disabled={!ready || busy}
          className="inline-flex items-center justify-center rounded-full bg-red-700 px-5 py-2 font-semibold text-white shadow-md hover:bg-red-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Deleting…" : "Delete my account permanently"}
        </button>
      </form>
    </section>
  );
}

export function FavoritesPage() {
  const [version, setVersion] = useState(0);
  const favorites = useApi(keyOf("favorites", version), (signal) => me.favorites(signal));
  const [error, setError] = useState<unknown>(null);
  return (
    <div className="space-y-4">
      <PageHeader
        title="Favourite players"
        crumbs={[{ label: "Account", to: "/account" }, { label: "Favourites" }]}
      />
      {Boolean(error) && <ErrorState error={error} />}
      {favorites.status === "loading" && !favorites.data && (
        <Loading label="Loading favourites" rows={5} />
      )}
      {favorites.status === "error" && (
        <ErrorState error={favorites.error} onRetry={favorites.retry} />
      )}
      {favorites.data &&
        favorites.status !== "error" &&
        (favorites.data.items.length === 0 ? (
          <EmptyState title="No favourite players yet">
            Open a{" "}
            <Link className="underline" to="/players">
              player profile
            </Link>{" "}
            and choose “Add to favourites”.
          </EmptyState>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {favorites.data.items.map((f) => (
              <li
                key={f.player.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200/80"
              >
                <span className="flex min-w-0 items-center gap-3">
                  <PlayerAvatar id={f.player.id} name={f.player.name} photo={f.photo} size="md" />
                  <span className="min-w-0">
                    <Link
                      className="font-semibold text-pitch-800 hover:underline"
                      to={`/players/${f.player.id}`}
                    >
                      {f.player.name}
                    </Link>
                    <span className="block text-sm text-slate-600">
                      {f.formats.length
                        ? f.formats.map(formatLabel).join(" · ")
                        : "No imported matches"}{" "}
                      · {f.matches} {f.matches === 1 ? "match" : "matches"} · last{" "}
                      {date(f.last_match_date)}
                    </span>
                  </span>
                </span>
                <button
                  type="button"
                  className={secondaryButtonClass}
                  aria-label={`Remove ${f.player.name} from favourites`}
                  onClick={async () => {
                    setError(null);
                    try {
                      await me.removeFavorite(f.player.id);
                      setVersion((v) => v + 1);
                    } catch (e) {
                      setError(e);
                    }
                  }}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ))}
    </div>
  );
}

export function compareLink(s: SavedComparison): string {
  const p = new URLSearchParams({
    a: s.player_a.id,
    b: s.player_b.id,
    format: s.filters.format,
    saved: String(s.id),
  });
  const extra: Record<string, string | number | null | undefined> = {
    from: s.filters.from,
    to: s.filters.to,
    opponent: s.filters.opponent?.id,
    venue: s.filters.venue?.id,
    innings: s.filters.innings,
    phase: s.filters.phase,
  };
  for (const [k, v] of Object.entries(extra))
    if (v !== null && v !== undefined) p.set(k, String(v));
  return `/compare?${p.toString()}`;
}

function filterSummary(s: SavedComparison): string {
  const f = s.filters;
  return [
    formatLabel(f.format),
    f.from || f.to ? dateRange(f.from ?? null, f.to ?? null) : "all dates",
    f.opponent ? `v ${f.opponent.name}` : null,
    f.venue ? `at ${f.venue.name}` : null,
    f.innings ? `innings ${f.innings}` : null,
    f.phase ? `${f.phase} overs` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function SavedComparisonsPage() {
  const [page, setPage] = useState(1);
  const [version, setVersion] = useState(0);
  const list = useApi(keyOf("saved", page, version), (signal) =>
    me.comparisons({ page, page_size: 20 }, signal),
  );
  const [error, setError] = useState<unknown>(null);
  return (
    <div className="space-y-4">
      <PageHeader
        title="Saved comparisons"
        subtitle="Each one is recalculated from the current data when you open it."
        crumbs={[{ label: "Account", to: "/account" }, { label: "Saved comparisons" }]}
      />
      {Boolean(error) && <ErrorState error={error} />}
      {list.status === "loading" && !list.data && (
        <Loading label="Loading saved comparisons" rows={5} />
      )}
      {list.status === "error" && <ErrorState error={list.error} onRetry={list.retry} />}
      {list.data &&
        list.status !== "error" &&
        (list.data.items.length === 0 ? (
          <EmptyState title="No saved comparisons yet">
            Run a{" "}
            <Link className="underline" to="/compare">
              comparison
            </Link>{" "}
            and choose “Save comparison”.
          </EmptyState>
        ) : (
          <>
            <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white shadow-sm">
              {list.data.items.map((s) => (
                <li
                  key={s.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                >
                  <span>
                    <Link
                      className="font-semibold text-pitch-800 hover:underline"
                      to={`/saved/${s.id}`}
                    >
                      {s.title ?? `${s.player_a.name} v ${s.player_b.name}`}
                    </Link>
                    <span className="block text-sm text-slate-600">
                      {s.player_a.name} v {s.player_b.name} · {filterSummary(s)}
                    </span>
                  </span>
                  <button
                    type="button"
                    className={secondaryButtonClass}
                    aria-label={`Delete ${s.title ?? "comparison"}`}
                    onClick={async () => {
                      setError(null);
                      try {
                        await me.deleteComparison(s.id);
                        setVersion((v) => v + 1);
                      } catch (e) {
                        setError(e);
                      }
                    }}
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
            <Pagination
              meta={list.data.pagination}
              onPage={setPage}
              label="Saved comparison pages"
            />
          </>
        ))}
    </div>
  );
}

export function SavedComparisonPage() {
  const { comparisonId = "" } = useParams();
  const id = Number(comparisonId);
  const navigate = useNavigate();
  const [version, setVersion] = useState(0);
  const result = useApi(
    Number.isInteger(id) && id > 0 ? keyOf("saved-result", id, version) : null,
    (signal) => me.comparisonResult(id, signal),
  );
  const [title, setTitle] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (!Number.isInteger(id) || id <= 0) return <EmptyState title="Saved comparison not found" />;
  if (result.status === "error") {
    return (
      <div>
        <PageHeader
          title="Saved comparison"
          crumbs={[{ label: "Saved comparisons", to: "/saved" }, { label: comparisonId }]}
        />
        <ErrorState error={result.error} onRetry={result.retry} />
      </div>
    );
  }
  if (!result.data) return <Loading label="Re-running comparison" rows={8} />;
  const saved = result.data.saved;
  const heading = saved.title ?? `${saved.player_a.name} v ${saved.player_b.name}`;

  return (
    <div className="space-y-6">
      <PageHeader
        title={heading}
        subtitle="Recalculated now from the imported data (results are never stored)."
        crumbs={[{ label: "Saved comparisons", to: "/saved" }, { label: heading }]}
        actions={
          <Link className={secondaryButtonClass} to={compareLink(saved)}>
            Edit filters
          </Link>
        }
      />
      <Card title="Title">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            try {
              await me.updateComparison(saved.id, { title: title ?? saved.title });
              setTitle(null);
              setVersion((v) => v + 1);
            } catch (err) {
              setError(err);
            } finally {
              setBusy(false);
            }
          }}
        >
          <div className="min-w-64 flex-1">
            <label htmlFor="saved-title" className={labelClass}>
              Title (optional)
            </label>
            <input
              id="saved-title"
              className={inputClass}
              maxLength={120}
              value={title ?? saved.title ?? ""}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <button type="submit" className={buttonClass} disabled={busy || title === null}>
            Save title
          </button>
          <button
            type="button"
            className={secondaryButtonClass}
            onClick={async () => {
              setError(null);
              try {
                await me.deleteComparison(saved.id);
                navigate("/saved");
              } catch (err) {
                setError(err);
              }
            }}
          >
            Delete
          </button>
        </form>
        {Boolean(error) && (
          <div className="mt-3">
            <ErrorState error={error} />
          </div>
        )}
        <p className="mt-2 text-xs text-slate-600">
          Saved {date(saved.created_at.slice(0, 10))} · updated{" "}
          {date(saved.updated_at.slice(0, 10))}
        </p>
      </Card>
      <ComparisonResult data={result.data.result} />
    </div>
  );
}
