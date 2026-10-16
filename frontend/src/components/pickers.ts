import { api } from "../api/endpoints";
import { formatLabel } from "../lib/format";
import type { PickerOption } from "./EntityPicker";

export async function searchPlayerOptions(q: string, signal: AbortSignal): Promise<PickerOption[]> {
  const res = await api.searchPlayers(q, { page_size: 10 }, signal);
  return res.items.map((p) => ({
    id: p.id,
    label: p.unique_name,
    detail: `${p.formats.map(formatLabel).join(", ") || "no matches"} · ${p.matches} matches`,
  }));
}

export async function searchTeamOptions(q: string, signal: AbortSignal): Promise<PickerOption[]> {
  const res = await api.teams(q, { page_size: 10 }, signal);
  return res.items.map((t) => ({
    id: String(t.id),
    label: t.name,
    detail: `${t.matches} matches`,
  }));
}

export async function searchVenueOptions(q: string, signal: AbortSignal): Promise<PickerOption[]> {
  const res = await api.venues(q, { page_size: 10 }, signal);
  return res.items.map((v) => ({
    id: String(v.id),
    label: v.name,
    detail: [v.city, `${v.matches} matches`].filter(Boolean).join(" · "),
  }));
}
