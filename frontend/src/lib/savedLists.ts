// frontend/src/lib/savedLists.ts
// Saved shopping lists read back (journey audit 2026-11-30): /seznamy lists them,
// /nakup?seznam=<id> opens one.
import { api } from './api';

export type SavedListRecipe = { id: number; name: string; image_url: string };
export type SavedList = {
  id: number; recipe_ids: number[]; people: number; at_home: string[]; query: string;
  created_at: string; recipes: SavedListRecipe[];
};
export type ListAllowance = { can_save: boolean; used: number; limit: number | null };

export const fetchSavedLists = (): Promise<{ lists: SavedList[]; allowance: ListAllowance }> =>
  api.get('/shopping-lists/').then((r) => r.data.data);

export const fetchSavedList = (id: number): Promise<SavedList> =>
  api.get(`/shopping-lists/${id}/`).then((r) => r.data.data);

// "28. 11." — day and month, Czech style.
export const savedOn = (iso: string) =>
  new Date(iso).toLocaleDateString('cs-CZ', { day: 'numeric', month: 'numeric', timeZone: 'Europe/Prague' });
