import { render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';

import { App } from './App';

afterEach(() => {
  vi.unstubAllGlobals();
});

test('shows that the service is online', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"status":"ok"}')));
  render(<App />);
  expect(screen.getByRole('heading', { name: 'Twiggy Genie' })).toBeInTheDocument();
  expect(await screen.findByText('Service is online')).toBeInTheDocument();
});

test('shows that the service is offline when it cannot be reached', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
  render(<App />);
  expect(await screen.findByText('Service is offline')).toBeInTheDocument();
});

test('shows that the service is offline when it returns an error', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 503 })));
  render(<App />);
  expect(await screen.findByText('Service is offline')).toBeInTheDocument();
});
