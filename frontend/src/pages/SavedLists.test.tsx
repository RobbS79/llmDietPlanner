// frontend/src/pages/SavedLists.test.tsx
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { SavedLists } from './SavedLists';

const list = (id: number, extra = {}) => ({
  id, recipe_ids: [1, 2], people: 2, at_home: [], query: '', created_at: '2026-11-28T10:00:00+00:00',
  recipes: [{ id: 1, name: 'Kuře s rýží', image_url: '/a.webp' }, { id: 2, name: 'Čočková polévka', image_url: '/b.webp' }],
  ...extra,
});

const mount = () => render(
  <QueryClientProvider client={new QueryClient()}><MemoryRouter><SavedLists /></MemoryRouter></QueryClientProvider>,
);

describe('SavedLists', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows each saved list with its dishes and opens it on the shopping list page', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: {
      lists: [list(7, { query: 'něco s kuřetem' }), list(5)],
      allowance: { can_save: true, used: 2, limit: 3 },
    } } });
    mount();
    expect(await screen.findByRole('heading', { name: 'Nákupní seznamy', level: 1 })).toBeInTheDocument();
    const named = await screen.findByRole('link', { name: /něco s kuřetem/ });
    expect(named).toHaveAttribute('href', '/nakup?seznam=7');
    // Without a query the dishes name the list.
    expect(screen.getByRole('link', { name: /Kuře s rýží, Čočková polévka/ })).toHaveAttribute('href', '/nakup?seznam=5');
    expect(screen.getAllByText(/2 jídla · pro 2 lidi · 28\. 11\./)).toHaveLength(2);
    expect(screen.getByText('Tento měsíc máš uložené 2 ze 3.')).toBeInTheDocument();
  });

  it('does not count lists for a subscriber', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: {
      lists: [list(7)], allowance: { can_save: true, used: 9, limit: null },
    } } });
    mount();
    await screen.findByRole('link', { name: /Kuře s rýží/ });
    expect(screen.queryByText(/Tento měsíc/)).toBeNull();
  });

  it('points to recipes when nothing is saved yet', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: { lists: [], allowance: { can_save: true, used: 0, limit: 3 } } } });
    mount();
    expect(await screen.findByText(/Zatím tu nemáš žádný uložený seznam/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Najdi si recepty' })).toHaveAttribute('href', '/hledat');
  });
});
