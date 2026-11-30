// frontend/src/components/layout/Navbar.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Navbar } from './Navbar';

describe('Navbar', () => {
  it('links to the saved shopping lists', () => {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><Navbar /></MemoryRouter></QueryClientProvider>);
    expect(screen.getAllByRole('link', { name: /Nákupní seznamy/ })[0]).toHaveAttribute('href', '/seznamy');
  });
});
