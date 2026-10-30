import { api } from "../api/endpoints";
import type { PickerOption } from "../components/EntityPicker";
import { keyOf } from "./filters";
import { useApi } from "./useApi";

export const PLAYER_ID = /^[0-9a-f]{8}$/;

/** A picker option for a player ID taken from the URL (the name comes from the profile API). */
export function usePlayerOption(id: string | null): PickerOption | null {
  const profile = useApi(id && PLAYER_ID.test(id) ? keyOf("player", id) : null, (signal) =>
    api.player(id!, signal),
  );
  if (!id || !profile.data) return null;
  return { id, label: profile.data.unique_name };
}
