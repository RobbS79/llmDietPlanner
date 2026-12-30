import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as lib from '@/lib/planV1';
import type { Plan, Reading } from '@/lib/planV1';
import { OneSentencePlan } from './OneSentencePlan';
import { SavedSentencePlan } from './SavedSentencePlan';

const reading = (over: Partial<Reading> = {}): Reading => ({
  kind: 'normal', label: null, table_style: null, dishes: null, courses: [], host_included: false,
  people_asked: null, people_note: null, unsupported_message: null, meals: { dinner: 1 }, people: 4,
  max_time_minutes: 30, diets: [], allergies: ['nuts'], unhandled_allergies: [],
  allergy_notes: ['Hlídáme: ořechy. Přesto zkontroluj složení.'], guessed: ['meals', 'max_time_minutes'],
  understood: true, ...over,
});

const card = (id: number, name: string) => ({ id, slug: `r-${id}`, name, image_url: `/img/${id}.webp`, minutes: 25,
  deals: { matched: 1, total: 4, names: ['máslo'], items: [] } });

const plan = (r: Reading, over: Partial<Plan> = {}): Plan => ({
  id: null, guest: true, reading: r, notes: ['Hlídáme: ořechy. Přesto zkontroluj složení.'], not_yet: false,
  meals: [{ meal_identifier: null, slot: 'dinner', index: 0, kind: 'normal', label: null, dishes: [
    { role: 'main', recipe_id: 1, name: 'Treska na smetaně', people: r.people, dietary_tags: [], diet: null, nearest: false, card: card(1, 'Treska na smetaně') },
    { role: 'side', recipe_id: null, side_key: 'brambory', name: 'vařené brambory', people: r.people, dietary_tags: [], diet: null, nearest: false, card: null },
  ] }],
  shopping_list: [
    { name: 'treska', canonical: 'cod', amount: 600, unit: 'g', needed_by: 1, dishes: ['Treska na smetaně'], deal: null },
    { name: 'máslo', canonical: 'butter', amount: 50, unit: 'g', needed_by: 1, dishes: ['Treska na smetaně'],
      deal: { canonical: 'butter', shop: 'Lidl', display_name: 'Máslo', valid_until: '2027-01-05T05:59:59+00:00' } },
  ],
  expires_at: null, ...over,
});

const renderAt = (path: string) => render(
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/novy-plan" element={<OneSentencePlan />} />
        <Route path="/novy-plan/:id" element={<SavedSentencePlan />} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider>,
);

describe('OneSentencePlan', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.restoreAllMocks());

  it('reads the sentence, shows what we understood and the plan', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading());
    vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    renderAt('/novy-plan');
    await userEvent.type(screen.getByLabelText('Napiš, co potřebuješ'), 'Večeře pro 4, syn má alergii na ořechy');
    await userEvent.click(screen.getByRole('button', { name: 'Sestavit plán' }));
    expect(await screen.findByText('Takhle jsme to pochopili')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Tvůj plán pro 4' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /1 večeře \(odhad\)/ })).toHaveClass('border-dashed');
    expect(screen.getByRole('button', { name: 'pro 4' })).not.toHaveClass('border-dashed');
    expect(screen.getByText('bez ořechů')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /bez ořechů/ })).toBeNull(); // an allergy can't be tapped away
    expect(screen.getByText('Hlídáme: ořechy. Přesto zkontroluj složení.')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Treska na smetaně' })).toBeInTheDocument();
    expect(screen.getByText('pro 4 · 25 min')).toBeInTheDocument();
    expect(screen.getByText('1 z 4 surovin ve slevě')).toBeInTheDocument();
    expect(screen.getByText('+ vařené brambory pro 4')).toBeInTheDocument();
  });

  it('a chip edit rebuilds the plan with the same seed and is no longer a guess', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading({ guessed: ['people'] }));
    const prev = vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    renderAt('/novy-plan');
    await userEvent.click(screen.getByRole('button', { name: 'Večeře pro 4, syn má alergii na ořechy.' }));
    await userEvent.click(await screen.findByRole('button', { name: /pro 4 \(odhad\)/ }));
    const open = screen.getByRole('button', { name: /pro 4 \(odhad\)/ });
    expect(open).toHaveAttribute('aria-expanded', 'true');
    expect(open).toHaveClass('bg-green', 'text-white');
    expect(open).not.toHaveClass('bg-white');
    await userEvent.click(screen.getByRole('button', { name: 'Více' }));
    await waitFor(() => expect(prev).toHaveBeenCalledTimes(2));
    const [, edited, seed] = prev.mock.calls[1];
    expect(edited.people).toBe(5);
    expect(edited.guessed).toEqual([]);
    expect(seed).toBe(prev.mock.calls[0][2]);
    expect(await screen.findByRole('heading', { name: 'Tvůj plán pro 5' })).toBeInTheDocument();
  });

  it('offers "celý týden" beside a guessed meal count', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading());
    const prev = vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    renderAt('/novy-plan');
    await userEvent.click(screen.getByRole('button', { name: 'Večeře pro 4, syn má alergii na ořechy.' }));
    await userEvent.click(await screen.findByRole('button', { name: 'celý týden' }));
    await waitFor(() => expect(prev.mock.calls.at(-1)?.[1].meals).toEqual({ dinner: 7 }));
  });

  it('says "pro 7, i s tebou" when the host was counted', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading({ people: 7, host_included: true, kind: 'table', label: 'Grilovačka', table_style: 'grill' }));
    vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    renderAt('/novy-plan');
    await userEvent.click(screen.getByRole('button', { name: /griluju/ }));
    expect(await screen.findByRole('button', { name: 'pro 7, i s tebou' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Grilovačka pro 7' })).toBeInTheDocument();
    expect(screen.getByText('1 grilovačka')).toBeInTheDocument();
  });

  it('a kind we cannot do yet shows the message and no list button', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading({ kind: 'table', label: 'Tapas', table_style: 'small_plates' }));
    vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r, { not_yet: true, meals: [], notes: ['Tenhle druh jídla zatím neumíme.'] }));
    renderAt('/novy-plan');
    await userEvent.type(screen.getByLabelText('Napiš, co potřebuješ'), 'Tapas pro 6');
    await userEvent.click(screen.getByRole('button', { name: 'Sestavit plán' }));
    expect(await screen.findByText('Tenhle druh jídla zatím neumíme.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Nákupní seznam' })).toBeNull();
  });

  it('"Nákupní seznam" saves with the previewed seed and opens the saved plan', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading());
    const prev = vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    const save = vi.spyOn(lib, 'savePlan').mockImplementation(async (_t, r) => plan(r, { id: 42 }));
    vi.spyOn(lib, 'getPlan').mockResolvedValue(plan(reading(), { id: 42, expires_at: '2027-01-29T10:00:00Z' }));
    renderAt('/novy-plan');
    await userEvent.click(screen.getByRole('button', { name: 'Večeře pro 4, syn má alergii na ořechy.' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Nákupní seznam' }));
    expect(save.mock.calls[0][2]).toBe(prev.mock.calls[0][2]);
    expect(await screen.findByRole('heading', { name: 'Nákup na 1 jídlo' })).toBeInTheDocument();
  });

  it('a second guest plan asks for an email, in Czech from the server', async () => {
    vi.spyOn(lib, 'readSentence').mockResolvedValue(reading());
    vi.spyOn(lib, 'previewPlan').mockImplementation(async (_t, r) => plan(r));
    vi.spyOn(lib, 'savePlan').mockRejectedValue({ response: { status: 403, data: { code: 'EMAIL_REQUIRED', error: 'Druhý plán zdarma ti pošleme na e-mail. Zadej ho prosím.' } } });
    renderAt('/novy-plan');
    await userEvent.click(screen.getByRole('button', { name: 'Večeře pro 4, syn má alergii na ořechy.' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Nákupní seznam' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Druhý plán zdarma ti pošleme na e-mail.');
  });

  it('while the feature is off it says so', async () => {
    vi.spyOn(lib, 'readSentence').mockRejectedValue({ response: { status: 404, data: {} } });
    renderAt('/novy-plan');
    await userEvent.type(screen.getByLabelText('Napiš, co potřebuješ'), 'Večeře');
    await userEvent.click(screen.getByRole('button', { name: 'Sestavit plán' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Plánování z jedné věty ještě spouštíme.');
  });
});

describe('SavedSentencePlan', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.restoreAllMocks());

  it('shows deals first and remembers ticks', async () => {
    vi.spyOn(lib, 'getPlan').mockResolvedValue(plan(reading(), { id: 9, expires_at: '2027-01-29T10:00:00Z' }));
    renderAt('/novy-plan/9');
    expect(await screen.findByText('Tento týden v akci')).toBeInTheDocument();
    const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent);
    expect(headings).toEqual(['Tento týden v akci', 'Ostatní']);
    expect(screen.getByText(/V akci: Lidl, do 5\. 1\./)).toBeInTheDocument();
    const butter = screen.getByRole('button', { name: 'máslo: mám' });
    await userEvent.click(butter);
    expect(butter).toHaveAttribute('aria-pressed', 'true');
    expect(JSON.parse(localStorage.getItem('uvarto:plan-ticks:9') ?? '[]')).toEqual(['butter|g']);
    expect(screen.getByText(/Plán najdeš v tomhle prohlížeči do 29\. 1\.$/)).toBeInTheDocument();
  });

  it('a plan from another browser is "not found", with the reason', async () => {
    vi.spyOn(lib, 'getPlan').mockRejectedValue({ response: { status: 404 } });
    renderAt('/novy-plan/9');
    expect(await screen.findByRole('heading', { name: 'Tenhle plán jsme nenašli' })).toBeInTheDocument();
  });
});
