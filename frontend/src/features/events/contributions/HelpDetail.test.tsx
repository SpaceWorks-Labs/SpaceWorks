import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { activatePseudoLocale, pseudo } from '../../../test/pseudoLocale';
import { HelpDetail } from './HelpDetail';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('../../../lib/api', async original => ({
  ...(await original<typeof import('../../../lib/api')>()), staffRequest: request, memberRequest: request,
}));

let restoreLocale: (() => void) | undefined;
afterEach(() => restoreLocale?.());

it('shows translated help status and actions, with an accessible reason when a note is required', async () => {
  restoreLocale = activatePseudoLocale([
    'Claimed', 'Release request', 'Renew claim', 'Cancel help request', 'Resolve request', 'Reopen request',
    'Add a short note first.',
  ]);
  request.mockResolvedValueOnce({
    id: 601, event_id: 42, version: 1, state: 'claimed', category: 'Soldering',
    summary: 'Check the connector.', allowed_actions: ['release', 'resolve', 'reopen', 'cancel', 'renew'],
  }).mockResolvedValueOnce({ count: 0, next: null, previous: null, results: [] });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <HelpDetail scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} helpId={601} surface="admin" onClose={vi.fn()} />
  </QueryClientProvider>);

  expect(await screen.findByText(pseudo('Claimed'))).toBeVisible();
  expect(screen.getByRole('button', { name: pseudo('Release request') })).toBeEnabled();
  expect(screen.getByRole('button', { name: pseudo('Release request') })).not.toHaveAttribute('aria-disabled');
  expect(screen.getByRole('button', { name: pseudo('Renew claim') })).toBeEnabled();
  expect(screen.getByRole('button', { name: pseudo('Renew claim') })).not.toHaveAttribute('aria-disabled');
  expect(screen.getByRole('button', { name: pseudo('Cancel help request') })).toBeEnabled();
  expect(screen.getByRole('button', { name: pseudo('Cancel help request') })).not.toHaveAttribute('aria-disabled');
  const resolve = screen.getByRole('button', { name: pseudo('Resolve request') });
  const reopen = screen.getByRole('button', { name: pseudo('Reopen request') });
  // A blocked action stays focusable with its reason (aria-disabled), so its reason can be read.
  expect(resolve).toHaveAttribute('aria-disabled', 'true');
  expect(reopen).toHaveAttribute('aria-disabled', 'true');
  expect(resolve).toHaveAccessibleDescription(pseudo('Add a short note first.'));
  fireEvent.change(screen.getByLabelText('Resolution note'), { target: { value: 'Connector checked.' } });
  expect(resolve).toBeEnabled();
  expect(resolve).not.toHaveAttribute('aria-disabled');
  expect(reopen).toHaveAttribute('aria-disabled', 'true');
  expect(await screen.findByText('No messages yet')).toBeVisible();
});

it('clears the resolution note on success and requires a fresh reopening reason', async () => {
  let resolved = false;
  request.mockReset().mockImplementation(async (path, init) => {
    if (init?.method === 'POST') { resolved = true; return { id: 601 }; }
    if (path.includes('comments')) return { count: 0, results: [] };
    return { id: 601, event_id: 42, version: resolved ? 2 : 1, state: resolved ? 'resolved' : 'claimed',
      category: 'Soldering', summary: 'Check the connector.', allowed_actions: resolved ? ['reopen'] : ['resolve'] };
  });
  render(<QueryClientProvider client={new QueryClient()}>
    <HelpDetail scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} helpId={601} onClose={vi.fn()} />
  </QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText('Resolution note'), { target: { value: 'Connector checked.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Resolve request' }));
  expect(await screen.findByLabelText('Reason for reopening')).toHaveValue('');
  expect(screen.getByRole('button', { name: 'Reopen request' })).toHaveAttribute('aria-disabled', 'true');
});
