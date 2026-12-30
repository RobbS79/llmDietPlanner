import { describe, expect, it } from 'vitest';
import {
  allergyLabel, dietLabel, mealsLabel, peopleLabel, planTitle, plural, refusal, setMealCount, setPeople,
  setTime, showWholeWeek, splitList, timeLabel, type Reading,
} from './planV1';

const reading = (over: Partial<Reading> = {}): Reading => ({
  kind: 'normal', label: null, table_style: null, dishes: null, courses: [], host_included: false,
  people_asked: null, people_note: null, unsupported_message: null, meals: { dinner: 1 }, people: 4,
  max_time_minutes: 30, diets: [], allergies: [], unhandled_allergies: [], allergy_notes: [],
  guessed: [], understood: true, ...over,
});

describe('chip labels', () => {
  it('uses Czech plurals', () => {
    expect(plural(1, 'večeře', 'večeře', 'večeří')).toBe('1 večeře');
    expect(mealsLabel({ dinner: 3 })).toBe('3 večeře');
    expect(mealsLabel({ dinner: 5 })).toBe('5 večeří');
    expect(mealsLabel({ breakfast: 2, dinner: 5 })).toBe('2 snídaně, 5 večeří');
    expect(mealsLabel({ lunch: 1 })).toBe('1 oběd');
  });

  it('says "pro 6, i s tebou" when the host was added (product decision)', () => {
    expect(peopleLabel(reading({ people: 6 }))).toBe('pro 6');
    expect(peopleLabel(reading({ people: 7, host_included: true }))).toBe('pro 7, i s tebou');
  });

  it('labels time, diets and allergies', () => {
    expect(timeLabel(30)).toBe('do 30 min');
    expect(timeLabel(null)).toBe('bez limitu');
    expect(dietLabel({ tag: 'vegetarian', people: 1 })).toBe('1 vegetarián');
    expect(dietLabel({ tag: 'vegetarian', people: null })).toBe('bez masa');
    expect(allergyLabel('nuts')).toBe('bez ořechů');
  });

  it('titles a barbecue by its own word', () => {
    expect(planTitle(reading({ kind: 'table', label: 'Grilovačka', people: 6 }))).toBe('Grilovačka pro 6');
    expect(planTitle(reading({ people: 2 }))).toBe('Tvůj plán pro 2');
  });
});

describe('editing the reading', () => {
  it('an edited value is no longer a guess', () => {
    const r = reading({ guessed: ['people', 'meals', 'max_time_minutes'] });
    expect(setPeople(r, 5).guessed).toEqual(['meals', 'max_time_minutes']);
    expect(setMealCount(r, 3).guessed).toEqual(['people', 'max_time_minutes']);
    expect(setTime(r, null).guessed).toEqual(['people', 'meals']);
  });

  it('keeps people within 1..20 and drops the "i s tebou" note', () => {
    const r = reading({ people: 7, host_included: true });
    expect(setPeople(r, 0).people).toBe(1);
    expect(setPeople(r, 99).people).toBe(20);
    expect(setPeople(r, 8).host_included).toBe(false);
  });

  it('a part-group diet becomes everyone when the group shrinks to it', () => {
    const r = reading({ people: 3, diets: [{ tag: 'vegetarian', people: 1 }] });
    expect(setPeople(r, 1).diets).toEqual([{ tag: 'vegetarian', people: null }]);
    expect(setPeople(r, 6).diets).toEqual([{ tag: 'vegetarian', people: 1 }]);
  });

  it('meal count stays within 1..14 on the slot that has meals', () => {
    expect(setMealCount(reading({ meals: { lunch: 2 } }), 30).meals).toEqual({ lunch: 14 });
  });

  it('offers "celý týden" only beside a guessed meal count', () => {
    expect(showWholeWeek(reading({ guessed: ['meals'] }))).toBe(true);
    expect(showWholeWeek(reading())).toBe(false);
    expect(showWholeWeek(reading({ guessed: ['meals'], meals: { dinner: 7 } }))).toBe(false);
  });
});

describe('list and errors', () => {
  it('puts deals first', () => {
    const deal = { canonical: 'garlic', shop: 'Tesco', display_name: 'Česnek', valid_until: '2026-12-31' };
    const lines = [
      { name: 'rýže', canonical: 'rice', amount: 200, unit: 'g', needed_by: 1, dishes: [], deal: null },
      { name: 'česnek', canonical: 'garlic', amount: 3, unit: 'ks', needed_by: 1, dishes: [], deal },
    ];
    const { deals, rest } = splitList(lines);
    expect(deals.map((l) => l.name)).toEqual(['česnek']);
    expect(rest.map((l) => l.name)).toEqual(['rýže']);
  });

  it('reads a refusal code from the server', () => {
    const err = { response: { data: { code: 'EMAIL_REQUIRED', error: 'Druhý plán…' } } };
    expect(refusal(err)).toEqual({ code: 'EMAIL_REQUIRED', message: 'Druhý plán…', siteKey: undefined });
    expect(refusal(new Error('network'))).toBeNull();
  });
});
