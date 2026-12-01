import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as lists from '@/lib/savedLists';
import { api } from '@/lib/api';
import { YourStuff } from './YourStuff';

const renderIt = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><YourStuff /></MemoryRouter>
  </QueryClientProvider>);

const list = { id: 5, recipe_ids: [1, 2], people: 2, at_home: [], query: 'z cukety', created_at: '2026-11-28T10:00:00Z',
  recipes: [{ id: 1, name: 'Cuketové placky', image_url: '/a.webp' }, { id: 2, name: 'Rizoto', image_url: '/b.webp' }] };

describe('YourStuff (signed-in home)', () => {
  beforeEach(() => { vi.restoreAllMocks(); });

  it('reopens the last shopping list and the latest plan', async () => {
    vi.spyOn(lists, 'fetchSavedLists').mockResolvedValue({ lists: [list], allowance: { can_save: true, used: 1, limit: 3 } });
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: [{ id: 9, prompt: 'Týden bez masa', status: 'completed', created_at: '2026-11-29T10:00:00Z' }] } });
    renderIt();
    expect(await screen.findByRole('link', { name: /z cukety/ })).toHaveAttribute('href', '/nakup?seznam=5');
    expect(await screen.findByRole('link', { name: /Týden bez masa/ })).toHaveAttribute('href', '/plan/9');
    // The plan is titled by its date; the prompt is only the subtitle.
    expect(screen.getByRole('link', { name: /Plán z 29\. 11\./ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Všechny plány/ })).toHaveAttribute('href', '/plany');
  });

  it('shows nothing for a brand-new account, so search stays the first step', async () => {
    vi.spyOn(lists, 'fetchSavedLists').mockResolvedValue({ lists: [], allowance: { can_save: true, used: 0, limit: 3 } });
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: [] } });
    const { container } = renderIt();
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
