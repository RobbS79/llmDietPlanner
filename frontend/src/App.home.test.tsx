import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { HomeRoute } from './App';

vi.mock('@/pages/Landing', () => ({ Landing: () => <h1>Co dnes uvařit?</h1> }));
vi.mock('@/pages/Dashboard', () => ({ Dashboard: () => <h1>Vaše plány</h1> }));

const Where = () => { const l = useLocation(); return <div data-testid="where">{l.pathname + l.search}</div>; };

describe('HomeRoute', () => {
  beforeEach(() => { localStorage.clear(); });

  it('sends a signed-in user with a search to /hledat, keeping the query', async () => {
    localStorage.setItem('refresh_token', 'r');
    render(
      <MemoryRouter initialEntries={['/?q=kure']}>
        <Routes>
          <Route path="/" element={<HomeRoute />} />
          <Route path="/hledat" element={<Where />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByTestId('where')).toHaveTextContent('/hledat?q=kure');
  });

  // Site journey audit 2026-11-30: the signed-in home led with plans, not the main job.
  it('gives a signed-in user the search home, not the plans list', () => {
    localStorage.setItem('refresh_token', 'r');
    render(<MemoryRouter><Routes><Route path="/" element={<HomeRoute />} /></Routes></MemoryRouter>);
    expect(screen.getByRole('heading', { name: 'Co dnes uvařit?' })).toBeInTheDocument();
    expect(screen.queryByText('Vaše plány')).toBeNull();
  });
});
