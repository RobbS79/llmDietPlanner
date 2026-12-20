// Site journey audit 2026-11-30, finding 5: a plan's dishes go to the same shopping list search uses.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { readBasket } from '@/lib/basket';
import { PlanToListButton } from './PlanView';

const renderIt = (ids: number[]) => render(
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={['/plan/9']}>
      <Routes>
        <Route path="/plan/:id" element={<PlanToListButton basketRecipeIds={ids} />} />
        <Route path="/nakup" element={<p>nakup</p>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider>);

describe('Plan to shopping list', () => {
  beforeEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

  it('puts the plan dishes on the shopping list and opens it', async () => {
    renderIt([4, 7]);
    await userEvent.click(screen.getByRole('button', { name: /Dát do nákupního seznamu/ }));
    expect(readBasket().recipeIds).toEqual([4, 7]);
    expect(await screen.findByText('nakup')).toBeInTheDocument();
  });

  it('is hidden when no dish can go on the list', () => {
    renderIt([]);
    expect(screen.queryByRole('button', { name: /Dát do nákupního seznamu/ })).toBeNull();
  });
});
