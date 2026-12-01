// frontend/src/components/layout/Navbar.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Navbar } from './Navbar';

const renderNav = () =>
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><Navbar /></MemoryRouter></QueryClientProvider>);
const href = (name: RegExp) => screen.getAllByRole('link', { name })[0].getAttribute('href');

describe('Navbar', () => {
  it('links to the saved shopping lists', () => {
    renderNav();
    expect(href(/Nákupní seznamy/)).toBe('/seznamy');
  });

  // Site journey audit 2026-11-30: the app menu had no way to search or browse recipes.
  it('leads with search and the recipe catalogue, plans live on their own page', () => {
    renderNav();
    expect(href(/Co uvařit/)).toBe('/');
    expect(href(/^Recepty$/)).toBe('/recepty/');
    expect(href(/Moje plány/)).toBe('/plany');
  });
});
