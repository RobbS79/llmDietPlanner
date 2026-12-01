// Signed-in home for a brand-new account (owner choice 2026-11-30): popular
// recipes right away, so the page never feels empty.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as client from '@/lib/discover';
import * as lists from '@/lib/savedLists';
import { api } from '@/lib/api';
import { readBasket } from '@/lib/basket';
import { Landing } from './Landing';

const card = (id: number, name: string) => ({ id, slug: String(id), name, image_url: '/x.webp', minutes: 20, kcal: 500,
  deals: { matched: 1, total: 3, names: ['cibule'], items: [] } });

const renderHome = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><Landing /></MemoryRouter>
  </QueryClientProvider>);

describe('Signed-in home, first visit', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
    vi.spyOn(client, 'getWeekDeals').mockResolvedValue([]);
    vi.spyOn(lists, 'fetchSavedLists').mockResolvedValue({ lists: [], allowance: { can_save: true, used: 0, limit: 3 } });
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: [] } });
  });

  it('shows popular recipes a new user can pick straight away', async () => {
    localStorage.setItem('refresh_token', 'r');
    vi.spyOn(client, 'getPopularRecipes').mockResolvedValue([card(1, 'Kulajda'), card(2, 'Halušky')]);
    renderHome();
    expect(await screen.findByRole('heading', { name: 'Oblíbené recepty' })).toBeInTheDocument();
    expect(screen.getByText('Kulajda')).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: /Chci tohle/ })[0]);
    expect(readBasket().recipeIds).toEqual([1]);
  });

  it('shows three popular dishes first and reveals the rest on request', async () => {
    localStorage.setItem('refresh_token', 'r');
    vi.spyOn(client, 'getPopularRecipes').mockResolvedValue(
      [card(1, 'Kulajda'), card(2, 'Halušky'), card(3, 'Svíčková'), card(4, 'Guláš'), card(5, 'Pizza'), card(6, 'Rizoto')]);
    renderHome();
    expect(await screen.findByText('Kulajda')).toBeInTheDocument();
    expect(screen.queryByText('Guláš')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Zobrazit další' }));
    expect(screen.getByText('Rizoto')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Zobrazit další' })).toBeNull();
  });

  it('does not show them to a visitor who is not signed in', async () => {
    const popular = vi.spyOn(client, 'getPopularRecipes').mockResolvedValue([card(1, 'Kulajda')]);
    renderHome();
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('heading', { name: 'Oblíbené recepty' })).toBeNull();
    expect(popular).not.toHaveBeenCalled();
  });
});
