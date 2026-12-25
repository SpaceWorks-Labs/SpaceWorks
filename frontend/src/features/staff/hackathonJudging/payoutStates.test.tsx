import { expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PrizePayoutsPanel } from './PrizePayoutsPanel';

const request = vi.fn();
vi.mock('../../../lib/api', async original => ({ ...(await original<object>()), staffRequest: (...args: unknown[]) => request(...args) }));

const payout = (id: number, over: object) => ({ id, prize_name: `Prize ${id}`, kind: 'payout', amount: '100.00', tds_amount: '0', net_amount: '100.00', currency: 'inr',
  method: 'upi', reference: 'U1', paid_on: '2026-11-01', recipient_id: 11, recipient_name: 'Asha Rao', allowed_actions: [], replaces_id: null, replaces_paid_on: null, ...over });

it('says that a prize was paid back, and which payout a new one replaces (screens-03-r3 F4)', async () => {
  const results = [payout(3, { state: 'paid', allowed_actions: ['reverse'], paid_on: '2026-12-02', replaces_id: 2, replaces_paid_on: '2026-11-01' }),
    payout(2, { state: 'repaid' }), payout(1, { state: 'recovery_open' })];
  request.mockImplementation(async (url: string) => url.includes('prize-payouts/') ? { count: 3, next: null, previous: null, results, awards: [] } : { currency: 'inr' });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PrizePayoutsPanel scope={{ makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' }} /></QueryClientProvider>);
  expect(await screen.findByText('Paid back')).toBeVisible();
  expect(screen.getByText('Owed back')).toBeVisible();
  expect(screen.queryByText('Reversed')).toBeNull();
  expect(screen.getByText('The winner paid this back, so it can no longer be reversed. If the team wins again, record a new payout.')).toBeVisible();
  expect(screen.getByText('Paid again: the payout of 2026-11-01 was paid back.')).toBeVisible();
  expect(screen.getAllByRole('button', { name: 'Reverse payout' })).toHaveLength(1);
});
