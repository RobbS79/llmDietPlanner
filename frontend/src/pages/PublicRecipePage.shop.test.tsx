// Site journey audit 2026-11-30, finding 4: visitors from Google could only "log in" from a
// recipe page. They can now put the dish on the shopping list and search for more.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { readBasket } from '@/lib/basket';
import { PublicRecipePage } from './PublicRecipePage';

const recipe = (over = {}) => ({ id: 97, name: 'Kari čočková polévka', slug: 'kari-cockova-polevka', description: 'Hřejivá.',
  food_category: 'polevka', image_url: '/x.webp', ingredients: [], instructions: [], servings: 2, nutritional_info: {},
  deals: { matched: 0, total: 0, deals: [] }, shopping_list: [], basket_recipe_id: 412, ...over });

const Where = () => { const l = useLocation(); return <p data-testid="where">{l.pathname + l.search}</p>; };

const renderPage = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={['/recepty/97/kari-cockova-polevka/']}>
      <Routes>
        <Route path="/recepty/:id/:slug" element={<PublicRecipePage />} />
        <Route path="/hledat" element={<Where />} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider>);

describe('Public recipe page shopping', () => {
  beforeEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

  it('puts the dish on the shopping list', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: recipe() } });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Chci tohle' }));
    expect(readBasket().recipeIds).toEqual([412]);
    expect(screen.getByRole('button', { name: 'V seznamu ✓' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nákupní seznam' })).toBeInTheDocument();
  });

  it('offers no list button when the dish is not in the search collection', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: recipe({ basket_recipe_id: null }) } });
    renderPage();
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('button', { name: 'Chci tohle' })).toBeNull();
  });

  it('searches for more recipes', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ data: { data: recipe() } });
    renderPage();
    await userEvent.type(await screen.findByRole('searchbox', { name: 'Co chceš uvařit' }), 'z cukety{enter}');
    expect(await screen.findByTestId('where')).toHaveTextContent('/hledat?q=z+cukety');
  });
});
