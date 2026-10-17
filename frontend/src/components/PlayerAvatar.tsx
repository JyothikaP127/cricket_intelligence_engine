import { useState } from "react";

import type { PlayerPhoto } from "../api/endpoints";

const SIZES = {
  sm: "h-10 w-10 text-sm",
  md: "h-14 w-14 text-base",
  lg: "h-20 w-20 text-xl",
  xl: "h-28 w-28 text-3xl sm:h-32 sm:w-32",
} as const;

// Calm gradients for the initials fallback; picked from the player ID so it is stable.
const FALLBACKS = [
  "from-pitch-500 to-pitch-800",
  "from-sky-500 to-sky-800",
  "from-ball-500 to-ball-800",
  "from-violet-500 to-violet-800",
  "from-teal-500 to-teal-800",
  "from-amber-600 to-orange-800",
];

export function initials(name: string): string {
  const parts = name
    .replace(/\([^)]*\)/g, "") // Cricsheet disambiguation, e.g. "Shivam Sharma (3)"
    .replace(/\b(jnr|snr|jr|sr)\b\.?/gi, "")
    .split(/\s+/)
    .filter((part) => /^\p{L}/u.test(part));
  const first = parts[0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1] ?? "") : "";
  const letters = (first.charAt(0) + (last ? last.charAt(0) : first.charAt(1))).toUpperCase();
  return letters || "?";
}

function hash(value: string): number {
  let h = 0;
  for (const ch of value) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

/**
 * A player's photo (verified Wikimedia Commons image) or, when there is none or it fails to
 * load, a coloured initials avatar. Pass `alt` only where the photo is the main image of the
 * page; next to the player's name the image is decorative (empty alt, no duplicate announcement).
 */
export default function PlayerAvatar({
  id,
  name,
  photo,
  size = "md",
  alt = "",
  className = "",
}: {
  id: string;
  name: string;
  photo?: PlayerPhoto | null;
  size?: keyof typeof SIZES;
  alt?: string;
  className?: string;
}) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const url = photo?.thumbnail_url;
  const showPhoto = Boolean(url) && failedUrl !== url;
  const base = `relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full ring-2 ring-white shadow-md ${SIZES[size]} ${className}`;

  if (showPhoto) {
    return (
      <span className={`${base} bg-slate-200`}>
        <img
          src={url}
          alt={alt}
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          className="h-full w-full object-cover object-top"
          onError={() => setFailedUrl(url ?? null)}
          data-testid="player-photo"
        />
      </span>
    );
  }
  return (
    <span
      className={`${base} bg-gradient-to-br font-bold tracking-wide text-white ${FALLBACKS[hash(id) % FALLBACKS.length]}`}
      role={alt ? "img" : undefined}
      aria-label={alt ? `${name} (no photo available)` : undefined}
      aria-hidden={alt ? undefined : true}
      data-testid="player-initials"
    >
      {initials(name)}
    </span>
  );
}

/** Attribution required by the photo's licence (author, licence, source file). */
export function PhotoCredit({ photo, className = "" }: { photo: PlayerPhoto; className?: string }) {
  return (
    <p className={`text-xs text-slate-600 ${className}`}>
      Photo:{" "}
      <a
        href={photo.file_page_url}
        target="_blank"
        rel="noreferrer"
        className="underline decoration-slate-400 underline-offset-2 hover:text-slate-900"
      >
        {photo.author || "see file page"}
      </a>
      {" · "}
      {photo.license_url ? (
        <a
          href={photo.license_url}
          target="_blank"
          rel="noreferrer license"
          className="underline decoration-slate-400 underline-offset-2 hover:text-slate-900"
        >
          {photo.license}
        </a>
      ) : (
        photo.license
      )}
      {" · Wikimedia Commons"}
    </p>
  );
}

/** Short credit for a tooltip where there is no room for the full line. */
export function photoTitle(photo: PlayerPhoto | null | undefined): string | undefined {
  if (!photo) return undefined;
  return `Photo: ${photo.author || "Wikimedia Commons"} (${photo.license}, Wikimedia Commons)`;
}
