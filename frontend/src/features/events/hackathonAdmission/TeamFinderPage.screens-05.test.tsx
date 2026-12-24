// screens-05 F23: a sent join request says so and cannot be sent twice.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { TeamFinderPage } from './TeamFinderPage';
import type { ProgrammeContext } from './types';

const { request, send } = vi.hoisted(() => ({ request: vi.fn(), send: vi.fn() }));
vi.mock('../../../lib/api', async original => ({ ...(await original<typeof import('../../../lib/api')>()), memberRequest: request }));
vi.mock('./transport', async original => ({ ...(await original<typeof import('./transport')>()), CommandSession: class { send = send; } }));

it('shows Requested in place of the button after a join request', async () => {
  request.mockImplementation((path: string) => Promise.resolve(path.endsWith('/me/') ? { id: null, version: 0, opted_in: false, intro: '', skills: [] }
    : { count: 1, next: null, previous: null, results: [{ id: 8, event_id: 2, version: 3, kind: 'team', name: 'Boats', intro: '', skills: [], slots: 2 }] }));
  send.mockResolvedValue({});
  const context = { programme: { finder_enabled: true }, routes: { member_base: '/api/v1/m' }, eligibility: { eligible: true },
    makerspace: { id: 1 }, event: { id: 2 } } as unknown as ProgrammeContext;
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><TeamFinderPage context={context} accountId={3} /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole('button', { name: 'Request to join' }));
  expect(await screen.findByText('Requested. The team leader decides.')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Request to join' })).toBeNull();
  expect(send).toHaveBeenCalledTimes(1);
});
