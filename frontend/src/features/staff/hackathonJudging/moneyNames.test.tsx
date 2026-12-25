import { beforeEach, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { PrizeAwardCard } from './PrizeAwardCard';
import { PrizeClaimsPanel } from './PrizeClaimsPanel';
import { PrizePayoutsPanel } from './PrizePayoutsPanel';
import { DepositsPanel } from './DepositsPanel';
import { TeamChargesPanel } from './TeamChargesPanel';
import { PeoplesChoiceBallots } from './PeoplesChoiceBallots';
import { ProgrammeOptionsPanel } from './ProgrammeOptionsPanel';
import type { NamedShare, PayableAward } from './people';

const request = vi.fn();
vi.mock('../../../lib/api', async original => ({ ...(await original<object>()), staffRequest: (...args: unknown[]) => request(...args) }));

const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' };
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const wrap = (node: ReactNode) => render(<QueryClientProvider client={client()}>{node}</QueryClientProvider>);
const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
const share = (id: number, member_id: number, member_name: string, paid = false): NamedShare => ({ id, member_id, member_name, amount: '50.00', state: 'confirmed', paid }) as NamedShare;
const award = (shares: NamedShare[]) => ({ id: 9, prize_name: 'Best build', rank: 1, title: 'Robot', amount_per_winner: '100.00', paid: false, kind: 'cash',
  funding: 'space', value_text: '', status: 'owed', open_recoveries: 0, tax_proposal: { enabled: false, rate: '0', threshold: '0' }, shares,
  members: [{ member_id: 11, member_name: 'Asha Rao' }, { member_id: 12, member_name: 'Binu Das' }] }) as PayableAward;
const posted = () => request.mock.calls.filter(([, init]) => init?.method === 'POST');

beforeEach(() => { request.mockReset(); });

it('pays the winner the form shows after the one before is paid, with empty fields (F10)', () => {
  const record = vi.fn(); const queries = client();
  const card = (shares: NamedShare[]) => <QueryClientProvider client={queries}><PrizeAwardCard scope={scope} award={award(shares)} claims recording={false} currency="inr" onRecord={record} /></QueryClientProvider>;
  const { rerender } = render(card([share(1, 11, 'Asha Rao'), share(2, 12, 'Binu Das')]));
  fireEvent.change(screen.getByLabelText(/^Reference/), { target: { value: 'UTR1' } });
  fireEvent.change(screen.getByLabelText(/^Gross amount paid/), { target: { value: '40' } });
  fireEvent.click(screen.getByRole('button', { name: 'Record payout' }));
  expect(record).toHaveBeenLastCalledWith(expect.objectContaining({ recipient_id: 11, amount: '40', reference: 'UTR1' }));
  rerender(card([share(1, 11, 'Asha Rao', true), share(2, 12, 'Binu Das')]));
  expect(screen.getByLabelText(/^Reference/)).toHaveValue('');
  expect(screen.getByLabelText('Winner')).toHaveDisplayValue(/Binu Das/);
  fireEvent.change(screen.getByLabelText(/^Reference/), { target: { value: 'UTR2' } });
  fireEvent.click(screen.getByRole('button', { name: 'Record payout' }));
  expect(record.mock.lastCall?.[0]).toMatchObject({ recipient_id: 12, reference: 'UTR2' });
  expect(record.mock.lastCall?.[0]).not.toHaveProperty('amount');
});

it('splits a prize between named people of the team, never typed numbers (F4)', async () => {
  request.mockResolvedValue({});
  wrap(<PrizeAwardCard scope={scope} award={award([])} claims recording={false} currency="inr" onRecord={vi.fn()} />);
  fireEvent.click(screen.getByText('Record a split the team agreed'));
  fireEvent.change(screen.getByLabelText('Team member 1'), { target: { value: '11' } });
  fireEvent.change(screen.getByLabelText('Amount 1'), { target: { value: '50' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add member' }));
  expect(within(screen.getByLabelText('Team member 2')).queryByRole('option', { name: 'Asha Rao' })).toBeNull();
  fireEvent.change(screen.getByLabelText('Team member 2'), { target: { value: '12' } });
  fireEvent.change(screen.getByLabelText('Amount 2'), { target: { value: '50' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save split' }));
  await waitFor(() => expect(posted()).toHaveLength(1));
  expect(JSON.parse(posted()[0][1].body).shares).toEqual([{ member_id: 11, amount: '50' }, { member_id: 12, amount: '50' }]);
});

it('forfeits a share only after naming whose it is (F4, F16)', async () => {
  request.mockResolvedValue({});
  wrap(<PrizeAwardCard scope={scope} award={award([share(1, 11, 'Asha Rao')])} claims recording={false} currency="inr" onRecord={vi.fn()} />);
  fireEvent.click(screen.getByText('Forfeit an unclaimed prize'));
  fireEvent.change(screen.getByLabelText('What to forfeit'), { target: { value: '1' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'No reply' } });
  fireEvent.click(screen.getByRole('button', { name: 'Forfeit' }));
  const dialog = await screen.findByRole('dialog', { name: 'Forfeit this share?' });
  expect(dialog).toHaveTextContent('Asha Rao'); expect(posted()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole('button', { name: 'Forfeit' }));
  await waitFor(() => expect(posted()).toHaveLength(1));
});

it('names the person and the prize on claims, and moves focus to revealed details (F4)', async () => {
  request.mockImplementation(async (url: string, init?: RequestInit) => init?.method === 'POST'
    ? { share_id: 5, country: 'IN', method: 'upi', details: { upi_id: 'win@bank' }, pan: '' }
    : url.endsWith('prize-claims/') ? page([{ share_id: 5, version: 2, state: 'submitted', country: 'IN', method: 'upi', masked_details: 'UPI', pan_masked: '',
      verified: false, award_id: 9, member_id: 7, member_name: 'Asha Rao', prize_name: 'Best build', amount: '10.00', share_state: 'confirmed' }]) : { currency: 'inr' });
  wrap(<PrizeClaimsPanel scope={scope} />);
  expect(await screen.findByText(/Asha Rao · Best build/)).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Reveal to pay' }));
  const revealed = await screen.findByRole('region', { name: 'Revealed payee details' });
  expect(revealed).toHaveTextContent('Asha Rao'); expect(revealed).toHaveFocus();
});

it('tells staff to ask a winner who was paid before for payee details again, and until when (decision 2354)', async () => {
  const row = { share_id: 5, version: 3, state: 'not_given', country: '', method: '', masked_details: '', pan_masked: '', verified: false,
    award_id: 9, member_id: 7, member_name: 'Asha Rao', prize_name: 'Best build', amount: '10.00', share_state: 'confirmed',
    paid_before: true, claim_deadline: '2026-12-31T12:00:00Z', timezone_name: 'UTC' };
  request.mockImplementation(async (url: string) => url.endsWith('prize-claims/')
    ? page([row, { ...row, share_id: 6, member_name: 'Lin Wu', paid_before: false }]) : { currency: 'inr' });
  wrap(<PrizeClaimsPanel scope={scope} />);
  expect(await screen.findByText(/Paid before; ask the winner for payee details again. They can give them until .*2026/)).toBeVisible();
  expect(screen.getByText('Paid before')).toBeVisible();
  expect(screen.getAllByText('Not given yet')).toHaveLength(1);
});

it('says on the award which paid winner must give payee details again', () => {
  wrap(<PrizeAwardCard scope={scope} award={award([{ ...share(1, 11, 'Asha Rao'), paid_before: true }, share(2, 12, 'Lin Wu')])} claims recording={false} currency="inr" onRecord={vi.fn()} />);
  expect(screen.getAllByText('Paid before; ask the winner for payee details again.')).toHaveLength(1);
});

it('names the winner on a payout and asks before reversing it (F4, F16)', async () => {
  request.mockImplementation(async (url: string) => url.includes('prize-payouts/') ? { ...page([{ id: 4, prize_name: 'Best build', kind: 'payout', amount: '100.00', tds_amount: '0',
    net_amount: '100.00', currency: 'inr', method: 'upi', reference: 'U1', paid_on: '2026-11-01', recipient_id: 11, recipient_name: 'Asha Rao', allowed_actions: ['reverse'] }]), awards: [] } : { currency: 'inr' });
  wrap(<PrizePayoutsPanel scope={scope} />);
  expect(await screen.findByText(/Asha Rao/)).toBeVisible();
  fireEvent.change(screen.getByLabelText('Reason for reversing'), { target: { value: 'Wrong account' } });
  fireEvent.click(screen.getByRole('button', { name: 'Reverse payout' }));
  const dialog = await screen.findByRole('dialog', { name: 'Reverse this payout?' });
  expect(posted()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole('button', { name: 'Reverse payout' }));
  await waitFor(() => expect(posted()).toHaveLength(1));
});

it('names people on deposits and team charges, and never a bare number (F4)', async () => {
  request.mockImplementation(async (url: string) => url.endsWith('deposits/') ? { event_id: 2, amount: '5.00', requires_submission: false, settled_at: null, event_ended: false,
    rows: [{ payment_id: 1, registration_id: 3, member_id: 4, member_name: 'Asha Rao', amount: '5.00', currency: 'inr', payment_status: 'pending', outcome: 'return' }] }
    : url.endsWith('missing/') ? page([{ team_id: 8, team_name: 'Bots', leader_id: 4, leader_name: 'Binu Das', amount: '10.00', currency: 'inr' }]) : { version: 3 });
  wrap(<><DepositsPanel scope={scope} /><TeamChargesPanel scope={scope} /></>);
  expect(await screen.findByText(/Asha Rao/)).toBeVisible();
  expect(await screen.findByText(/Leader: Binu Das/)).toBeVisible();
  expect(document.body).not.toHaveTextContent('#4');
});

it('asks before voiding a ballot and does not call a failed list empty (F16, F27)', async () => {
  request.mockRejectedValueOnce(new Error('Ballots unavailable.'));
  const failed = wrap(<PeoplesChoiceBallots scope={scope} />);
  expect(await screen.findByText(/Ballots unavailable/)).toBeVisible();
  expect(screen.queryByText('No ballots yet')).toBeNull();
  failed.unmount();
  request.mockResolvedValue(page([{ handle: 'h1', version: 1, voter_name: 'Asha Rao', attended: true, changed: false, voided: false, void_reason: '', allowed_actions: ['void'] }]));
  wrap(<PeoplesChoiceBallots scope={scope} />);
  fireEvent.change(await screen.findByLabelText('Reason for voiding'), { target: { value: 'Duplicate' } });
  fireEvent.click(screen.getByRole('button', { name: 'Void ballot' }));
  expect(await screen.findByRole('dialog', { name: 'Void this ballot?' })).toHaveTextContent('Asha Rao');
  expect(posted()).toHaveLength(0);
});

it('asks before the one results email goes to everyone (F16)', async () => {
  request.mockResolvedValue({ version: 3, currency: 'inr', published_result_version: 6, results_email_sent: false, prizes: [] });
  wrap(<ProgrammeOptionsPanel scope={scope} entryFees={false} paidTeams={false} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Send results email now' }));
  const dialog = await screen.findByRole('dialog', { name: 'Send the results email?' });
  expect(posted()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole('button', { name: 'Send the email' }));
  await waitFor(() => expect(posted()).toHaveLength(1));
});
