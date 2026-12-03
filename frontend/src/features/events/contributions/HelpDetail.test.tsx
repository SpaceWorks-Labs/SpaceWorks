import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { activatePseudoLocale, pseudo } from '../../../test/pseudoLocale';
import { HelpDetail } from './HelpDetail';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('../../../lib/api', async original => ({
  ...(await original<typeof import('../../../lib/api')>()), staffRequest: request,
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
  expect(screen.getByRole('button', { name: pseudo('Renew claim') })).toBeEnabled();
  expect(screen.getByRole('button', { name: pseudo('Cancel help request') })).toBeEnabled();
  const resolve = screen.getByRole('button', { name: pseudo('Resolve request') });
  const reopen = screen.getByRole('button', { name: pseudo('Reopen request') });
  expect(resolve).toBeDisabled();
  expect(reopen).toBeDisabled();
  expect(resolve).toHaveAccessibleDescription(pseudo('Add a short note first.'));
  fireEvent.change(screen.getByLabelText('Resolution or follow-up note'), { target: { value: 'Connector checked.' } });
  expect(resolve).toBeEnabled();
  expect(reopen).toBeEnabled();
  expect(await screen.findByText('No messages yet')).toBeVisible();
});
