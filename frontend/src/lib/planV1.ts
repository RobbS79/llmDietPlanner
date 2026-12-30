// frontend/src/lib/planV1.ts
// One sentence in, plan out (KAN-2325). The reading is what we understood;
// the visitor edits it with chips and the plan is rebuilt as a free preview.
// The plan is saved (and counts as the free plan) when the list is opened.
import { api } from './api';
import type { DealItem } from './discover';

export type Slot = 'breakfast' | 'lunch' | 'dinner' | 'small_meal' | 'snack';
export type Diet = { tag: string; people: number | null };
export type Reading = {
  kind: 'normal' | 'courses' | 'table' | 'unsupported';
  label: string | null;
  table_style: string | null;
  dishes: number | null;
  courses: string[];
  host_included: boolean;
  people_asked: number | null;
  people_note: string | null;
  unsupported_message: string | null;
  meals: Partial<Record<Slot, number>>;
  people: number;
  max_time_minutes: number | null;
  diets: Diet[];
  allergies: string[];
  unhandled_allergies: string[];
  allergy_notes: string[];
  guessed: string[];
  understood: boolean;
};
export type DishCard = { id: number; slug: string; name: string; image_url: string; minutes: number | null;
  deals: { matched: number; total: number; names: string[]; items: DealItem[] } };
export type Dish = { role: 'main' | 'diet_main' | 'side'; recipe_id: number | null; side_key?: string | null;
  name: string; people: number | null; dietary_tags: string[]; diet: string | null; nearest: boolean;
  card: DishCard | null };
export type PlanMeal = { meal_identifier: string | null; slot: Slot; index: number; kind: string;
  label: string | null; dishes: Dish[] };
export type PlanLine = { name: string; canonical: string; amount: number | null; unit: string;
  needed_by: number; dishes: string[]; deal: DealItem | null };
export type Plan = { id: number | null; guest: boolean; reading: Reading; notes: string[]; not_yet: boolean;
  meals: PlanMeal[]; shopping_list: PlanLine[]; expires_at: string | null };

export const MAX_PEOPLE = 20;
export const MAX_PER_SLOT = 14;
export const WHOLE_WEEK = 7;
export const TIME_CHOICES = [20, 30, 45, null] as const;

export const readSentence = async (text: string): Promise<Reading> =>
  (await api.post('/plan/read/', { text })).data.data;
export const previewPlan = async (text: string, reading: Reading, seed: number): Promise<Plan> =>
  (await api.post('/plan/preview/', { text, reading, seed })).data.data;
export const savePlan = async (text: string, reading: Reading, seed: number, turnstile?: string): Promise<Plan> =>
  (await api.post('/plan/', { text, reading, seed, turnstile })).data.data;
export const getPlan = async (id: number): Promise<Plan> => (await api.get(`/plan/${id}/`)).data.data;

export const newSeed = () => Math.floor(Math.random() * 2 ** 31);

/** Czech plural: 1 / 2-4 / 5+. */
export const plural = (n: number, one: string, few: string, many: string) =>
  `${n} ${n === 1 ? one : n >= 2 && n <= 4 ? few : many}`;

const SLOT_WORDS: Record<Slot, [string, string, string]> = {
  breakfast: ['snídaně', 'snídaně', 'snídaní'],
  lunch: ['oběd', 'obědy', 'obědů'],
  dinner: ['večeře', 'večeře', 'večeří'],
  small_meal: ['svačina', 'svačiny', 'svačin'],
  snack: ['svačinka', 'svačinky', 'svačinek'],
};
export const SLOT_ORDER: Slot[] = ['breakfast', 'lunch', 'dinner', 'small_meal', 'snack'];

export const mealsLabel = (meals: Reading['meals']) =>
  SLOT_ORDER.filter((s) => (meals[s] ?? 0) > 0).map((s) => plural(meals[s] as number, ...SLOT_WORDS[s])).join(', ');

/** "pro 6", or "pro 6, i s tebou" when the host was added to the guests. */
export const peopleLabel = (r: Reading) => `pro ${r.people}${r.host_included ? ', i s tebou' : ''}`;
export const timeLabel = (minutes: number | null) => (minutes ? `do ${minutes} min` : 'bez limitu');

const DIET_WORDS: Record<string, { all: string; some: (n: number) => string }> = {
  vegetarian: { all: 'bez masa', some: (n) => plural(n, 'vegetarián', 'vegetariáni', 'vegetariánů') },
  vegan: { all: 'vegansky', some: (n) => plural(n, 'vegan', 'vegani', 'veganů') },
  gluten_free: { all: 'bez lepku', some: (n) => `${n} bez lepku` },
  dairy_free: { all: 'bez mléka', some: (n) => `${n} bez mléka` },
  low_carb: { all: 'málo sacharidů', some: (n) => `${n} málo sacharidů` },
};
export const dietLabel = (d: Diet) => {
  const words = DIET_WORDS[d.tag];
  if (!words) return d.tag;
  return d.people ? words.some(d.people) : words.all;
};

const ALLERGY_WORDS: Record<string, string> = {
  nuts: 'bez ořechů', peanut: 'bez arašídů', soy: 'bez sóji', sesame: 'bez sezamu', egg: 'bez vajec',
  fish: 'bez ryb', shellfish: 'bez korýšů a měkkýšů', gluten: 'bez lepku',
};
export const allergyLabel = (a: string) => ALLERGY_WORDS[a] ?? a;

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const unguess = (r: Reading, key: string) => r.guessed.filter((g) => g !== key);

/** The main slot of a reading: the one with meals, else dinner. */
export const mainSlot = (r: Reading): Slot => SLOT_ORDER.find((s) => (r.meals[s] ?? 0) > 0) ?? 'dinner';

export function setPeople(r: Reading, people: number): Reading {
  const n = clamp(Math.round(people), 1, MAX_PEOPLE);
  // A part-group diet can never cover more people than eat.
  const diets = r.diets.map((d) => (d.people && d.people >= n ? { ...d, people: null } : d));
  return { ...r, people: n, people_asked: null, people_note: null, host_included: false, diets,
    guessed: unguess(r, 'people') };
}

export function setMealCount(r: Reading, count: number): Reading {
  const slot = mainSlot(r);
  return { ...r, meals: { ...r.meals, [slot]: clamp(Math.round(count), 1, MAX_PER_SLOT) }, guessed: unguess(r, 'meals') };
}

export function setTime(r: Reading, minutes: number | null): Reading {
  return { ...r, max_time_minutes: minutes, guessed: unguess(r, 'max_time_minutes') };
}

export const removeDiet = (r: Reading, tag: string): Reading => ({ ...r, diets: r.diets.filter((d) => d.tag !== tag) });

export const isGuessed = (r: Reading, key: string) => r.guessed.includes(key);

/** One-tap "celý týden" next to a guessed meal count (owner, 2026-12-27). */
export const showWholeWeek = (r: Reading) =>
  r.kind === 'normal' && isGuessed(r, 'meals') && (r.meals[mainSlot(r)] ?? 0) < WHOLE_WEEK;

export const planTitle = (r: Reading) => `${r.kind === 'table' && r.label ? r.label : 'Tvůj plán'} pro ${r.people}`;

export function dishPeople(d: Dish): string {
  return d.people ? `pro ${d.people}` : '';
}

/** Deals first, then the rest, each alphabetical (the server already sorts). */
export const splitList = (lines: PlanLine[]) => ({
  deals: lines.filter((l) => l.deal), rest: lines.filter((l) => !l.deal),
});

export const countMeals = (p: Plan) => p.meals.filter((m) => m.dishes.length > 0).length;

/** Error code from a refused save, with its Czech message from the server. */
export function refusal(err: unknown): { code: string; message: string; siteKey?: string } | null {
  const data = (err as { response?: { data?: { code?: string; error?: string; site_key?: string } } })?.response?.data;
  return data?.code ? { code: data.code, message: data.error ?? '', siteKey: data.site_key } : null;
}
