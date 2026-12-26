import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { expectNoA11yViolations } from '../../../test/axe';
import type { PublicPrizeRead } from '../../../generated/api';
import type { MyPrize } from './api';
import { MyPrizes } from './MyPrizes';
import { PublicPrizes } from './PublicPrizes';

const { mutate, prizes } = vi.hoisted(() => ({ mutate: vi.fn(), prizes: { rows: [] as unknown[] } }));
vi.mock('./api', async original => ({
  ...(await original<typeof import('./api')>()),
  useMyPrizes: () => ({ list: { data: { count: prizes.rows.length, next: null, previous: null, results: prizes.rows }, isLoading: false },
    send: { mutate, isPending: false, error: null } }),
  useLeaderTeam: () => ({ isLoading: false, error: null, data: { members: [
    { id: 1, member_id: 17, joined_at: '', profile: { display_name: 'Ada' } },
    { id: 2, member_id: 18, joined_at: '', profile: { display_name: 'Lin' } }] } }),
}));

const template = { country: 'IN', method: 'upi', template_key: 'in_upi', template_version: 1, routing_document_required: false,
  fields: [{ key: 'holder_name', required: true, label: 'Account holder name', help: '' }, { key: 'upi_id', required: true, label: 'UPI ID', help: '' }] };
const prize = (patch: Partial<MyPrize> = {}): MyPrize => ({
  award_id: 5, event_id: 42, event_title: 'Build Weekend', timezone_name: 'Asia/Kolkata', prize_name: 'Best build', rank: 1, kind: 'cash', value_text: '', currency: 'INR',
  status: 'owed', my_share: null, my_payout: null, claim: null, claim_deadline: null, paid_before: false, kept_payee: null, is_leader: true,
  allowed_actions: ['propose_split', 'claim'], tax_id_requested: false, payee_templates: [template], ...patch,
});
const scope = { makerspaceId: 9, actorId: 17 };
beforeEach(() => mutate.mockClear());

describe('My prizes', () => {
  it('lets the leader claim with the space template and never asks for a PAN when tax is off', async () => {
    prizes.rows = [prize()];
    const { container } = render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Claim this prize' }));
    expect(screen.queryByLabelText(/PAN/)).toBeNull();
    fireEvent.change(screen.getByLabelText('Account holder name'), { target: { value: 'Ada Lovelace' } });
    fireEvent.change(screen.getByLabelText('UPI ID'), { target: { value: 'ada@upi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save payee details' }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ eventId: 42, suffix: 'prize-awards/5/claim/', version: 0,
      fields: { country: 'IN', method: 'upi', details: { holder_name: 'Ada Lovelace', upi_id: 'ada@upi' } } }), expect.anything());
    expect(screen.getByLabelText('UPI ID')).toHaveValue('ada@upi');
    await expectNoA11yViolations(container);
  });

  it('asks for an optional PAN only when the space records prize tax, and rejects a malformed one', () => {
    prizes.rows = [prize({ tax_id_requested: true })];
    render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Claim this prize' }));
    fireEvent.change(screen.getByLabelText('Account holder name'), { target: { value: 'Ada' } });
    fireEvent.change(screen.getByLabelText('UPI ID'), { target: { value: 'ada@upi' } });
    fireEvent.change(screen.getByLabelText(/PAN/), { target: { value: 'abc' } });
    expect(screen.getByRole('button', { name: 'Save payee details' })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/PAN/), { target: { value: 'abcde1234f' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save payee details' }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ fields: expect.objectContaining({ pan: 'ABCDE1234F' }) }), expect.anything());
  });

  it('proposes a split between named team members', () => {
    prizes.rows = [prize()];
    render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Split with my team' }));
    fireEvent.change(screen.getByLabelText('Ada'), { target: { value: '100' } });
    fireEvent.change(screen.getByLabelText('Lin'), { target: { value: '150.50' } });
    fireEvent.click(screen.getByRole('button', { name: 'Propose split' }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ suffix: 'prize-awards/5/split/', version: 0,
      fields: { shares: [{ member_id: 17, amount: '100' }, { member_id: 18, amount: '150.50' }] } }), expect.anything());
  });

  it('shows and confirms the unallocated amount on an under-split', () => {
    prizes.rows = [prize({ total: '100.00' })];
    render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Split with my team' }));
    fireEvent.change(screen.getByLabelText('Ada'), { target: { value: '60' } });
    expect(screen.getByText('Total ₹60.00 of ₹100.00')).toBeVisible();
    expect(screen.getByText(/₹40.00 unallocated/)).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Propose split' }));
    expect(mutate).not.toHaveBeenCalled();
    const dialog = screen.getByRole('dialog', { name: 'Leave part of the prize unallocated?' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Propose split' }));
    expect(mutate).toHaveBeenCalledOnce();
  });

  it('confirms a proposed share with its version and shows a paid payout as gross, tax and net', () => {
    prizes.rows = [prize({ is_leader: false, allowed_actions: ['confirm_share', 'decline_share'],
      my_share: { id: 8, award_id: 5, member_id: 17, amount: '100.00', state: 'proposed', version: 3, confirmed_at: null } }),
      prize({ award_id: 6, status: 'paid', allowed_actions: [],
        my_payout: { gross: '15000.00', tds: '4500.00', net: '10500.00', currency: 'inr', paid_on: '2026-11-05' } })];
    render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Confirm my share' }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ suffix: 'prize-shares/8/confirm/', version: 3 }), expect.anything());
    expect(screen.getByText('₹4,500.00')).toBeInTheDocument();
    expect(screen.getByText('₹10,500.00')).toBeInTheDocument();
    mutate.mockClear();
    fireEvent.click(screen.getByRole('button', { name: 'Decline my share' }));
    expect(screen.getByText('Your share goes back to the team leader to split again.')).toBeVisible();
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Decline your prize share?' })).getByRole('button', { name: 'Decline my share' }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ suffix: 'prize-shares/8/decline/' }), expect.anything());
  });

  it('shows only masked claim details', () => {
    prizes.rows = [prize({ allowed_actions: ['claim', 'remove_claim'], claim: { share_id: 8, version: 2, state: 'submitted', country: 'IN',
      method: 'upi', masked_details: 'ada••••', pan_masked: '••••••234F', verified: false } })];
    render(<MyPrizes scope={scope} />);
    expect(screen.getByText(/PAN ••••••234F/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Remove my payee details' }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Remove your payee details?' })).getByRole('button', { name: 'Remove my payee details' }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ suffix: 'prize-awards/5/claim/remove/' }), expect.anything());
  });
});

describe('My prizes after the claim window', () => {
  it('offers no claim or split once the deadline has passed, even if the server still lists them', () => {
    prizes.rows = [prize({ claim_deadline: '2020-01-01T00:00:00Z' })];
    render(<MyPrizes scope={scope} />);
    expect(screen.queryByRole('button', { name: 'Claim this prize' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Split with my team' })).toBeNull();
    expect(screen.getByText(/The claim window closed on/)).toBeInTheDocument();
  });
  it('asks a winner whose earlier payment did not stand for details again, with what is still on file chosen (decision 2354)', async () => {
    const bank = { ...template, method: 'bank_transfer', template_key: 'in_bank_transfer' };
    prizes.rows = [prize({ claim_deadline: '2999-01-01T00:00:00Z', allowed_actions: ['claim'], payee_templates: [bank, template], tax_id_requested: true,
      paid_before: true, kept_payee: { country: 'IN', method: 'upi', tax_id_on_file: true },
      claim: { share_id: 8, version: 4, state: 'not_given', country: '', method: '', masked_details: '', pan_masked: '', verified: false } })];
    const { container } = render(<MyPrizes scope={scope} />);
    expect(screen.getByText('Your earlier payment did not stand. Give your payee details again.')).toBeVisible();
    expect(screen.getByText(/^Claim by/)).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Claim this prize' }));
    expect(screen.getByLabelText('Country and method')).toHaveValue('1');
    expect(screen.getByText('We still have the PAN you gave before. Leave this empty to keep it.')).toBeVisible();
    await expectNoA11yViolations(container);
  });
  it('says nothing of an earlier payment to a winner who was never paid', () => {
    prizes.rows = [prize({ paid_before: false })];
    render(<MyPrizes scope={scope} />);
    expect(screen.queryByText(/did not stand/)).toBeNull();
  });
  it('shows a share with its currency and its state in words', () => {
    prizes.rows = [{ ...prize({ allowed_actions: [], my_share: { id: 1, award_id: 5, member_id: 17, amount: '4500.00', state: 'confirmed', version: 1, confirmed_at: null } }), currency: 'inr' }];
    render(<MyPrizes scope={scope} />);
    expect(screen.getByText('₹4,500.00')).toBeInTheDocument();
    expect(screen.getByText(/confirmed/)).toBeInTheDocument();
  });
  it('accepts a share below 0.01 for a three-decimal currency and totals it exactly', () => {
    prizes.rows = [{ ...prize(), currency: 'kwd' }];
    render(<MyPrizes scope={scope} />);
    fireEvent.click(screen.getByRole('button', { name: 'Split with my team' }));
    fireEvent.change(screen.getByLabelText('Ada'), { target: { value: '0.005' } });
    fireEvent.change(screen.getByLabelText('Lin'), { target: { value: '0.005' } });
    expect(screen.getByText(/0\.010/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Propose split' })).toBeEnabled();
  });
});

describe('public prizes', () => {
  it('renders nothing when the organiser keeps prizes private', () => {
    const { container } = render(<PublicPrizes rows={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
  it('lists cash amounts per winner and non-cash values', () => {
    const rows: PublicPrizeRead[] = [
      { name: 'Grand prize', track: '', sponsor: 'Acme', kind: 'cash', value_text: '', amount_per_winner: '50000.00', award_count: 1, currency: 'inr' },
      { name: 'Hardware', track: 'IoT', sponsor: '', kind: 'item', value_text: 'Pi 5 kit', amount_per_winner: null, award_count: 3, currency: 'inr' }];
    render(<PublicPrizes rows={rows} />);
    expect(screen.getByText(/₹50,000.00 per winner/)).toBeInTheDocument();
    expect(screen.getByText(/Item: Pi 5 kit · 3 winners/)).toBeInTheDocument();
  });
});
