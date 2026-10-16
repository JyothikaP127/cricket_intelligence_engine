import { useState } from "react";
import { Link, useLocation } from "react-router";

import type { ComparisonConfig } from "../api/endpoints";
import { me } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import { keyOf } from "../lib/filters";
import { useApi } from "../lib/useApi";
import { ErrorState, buttonClass, inputClass, labelClass, secondaryButtonClass } from "./ui";

function LoginPrompt({ action }: { action: string }) {
  const location = useLocation();
  const next = encodeURIComponent(`${location.pathname}${location.search}`);
  return (
    <p className="text-sm text-slate-600">
      <Link className="font-medium text-pitch-800 underline" to={`/login?next=${next}`}>
        Log in
      </Link>{" "}
      to {action}.
    </p>
  );
}

/** Add/remove a player from the current user's favourites (hidden detail: idempotent PUT). */
export function FavoriteButton({ playerId, playerName }: { playerId: string; playerName: string }) {
  const { status } = useAuth();
  const [version, setVersion] = useState(0);
  const favorites = useApi(status === "authenticated" ? keyOf("fav", version) : null, (signal) =>
    me.favorites(signal),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (status === "loading") return null;
  if (status === "anonymous") return <LoginPrompt action="save favourite players" />;
  const isFavorite = favorites.data?.items.some((f) => f.player.id === playerId) ?? false;
  return (
    <div>
      <button
        type="button"
        className={isFavorite ? secondaryButtonClass : buttonClass}
        aria-pressed={isFavorite}
        disabled={busy || !favorites.data}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            if (isFavorite) await me.removeFavorite(playerId);
            else await me.addFavorite(playerId);
            setVersion((v) => v + 1);
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        {isFavorite ? `★ In favourites` : `☆ Add ${playerName} to favourites`}
      </button>
      {Boolean(error) && (
        <div className="mt-2">
          <ErrorState error={error} />
        </div>
      )}
    </div>
  );
}

/** Save (or update) the comparison currently shown, storing only its configuration. */
export function SaveComparisonPanel({
  config,
  savedId,
}: {
  config: ComparisonConfig;
  savedId?: number;
}) {
  const { status } = useAuth();
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [savedAs, setSavedAs] = useState<number | null>(null);
  if (status === "loading") return null;
  if (status === "anonymous") return <LoginPrompt action="save this comparison" />;
  if (savedAs !== null) {
    return (
      <p role="status" className="text-sm text-pitch-900">
        Saved.{" "}
        <Link className="font-medium underline" to={`/saved/${savedAs}`}>
          Open saved comparison
        </Link>
      </p>
    );
  }
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const body = { ...config, title: title.trim() || undefined };
          const saved = savedId
            ? await me.updateComparison(savedId, body)
            : await me.saveComparison(body);
          setSavedAs(saved.id);
        } catch (err) {
          setError(err);
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="min-w-64 flex-1">
        <label htmlFor="save-title" className={labelClass}>
          Title (optional)
        </label>
        <input
          id="save-title"
          className={inputClass}
          maxLength={120}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="e.g. Openers 2024"
        />
      </div>
      <button type="submit" className={buttonClass} disabled={busy}>
        {savedId ? "Update saved comparison" : "Save comparison"}
      </button>
      {Boolean(error) && (
        <div className="w-full">
          <ErrorState error={error} />
        </div>
      )}
    </form>
  );
}
