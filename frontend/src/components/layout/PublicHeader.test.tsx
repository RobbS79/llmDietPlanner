import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PublicHeader } from './PublicHeader';

const renderHeader = () =>
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PublicHeader /></MemoryRouter></QueryClientProvider>);

describe('PublicHeader', () => {
  beforeEach(() => { localStorage.clear(); });

  it('invites a visitor to log in', () => {
    renderHeader();
    expect(screen.getAllByRole('link', { name: 'Přihlásit se' }).length).toBeGreaterThan(0);
  });

  // Site journey audit 2026-11-30: signed-in users on public pages were asked to log in again.
  it('shows the app menu to a signed-in user instead of "log in"', async () => {
    localStorage.setItem('refresh_token', 'r');
    renderHeader();
    expect((await screen.findAllByRole('link', { name: /Moje plány/ }))[0]).toHaveAttribute('href', '/plany');
    expect(screen.queryByRole('link', { name: 'Přihlásit se' })).toBeNull();
  });
});
