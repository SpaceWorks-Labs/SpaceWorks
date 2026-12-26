import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SignatoriesPanel } from './SignatoriesPanel';
import { staffRequest } from '../../../lib/api';
import type { SignatoryState } from './signatoryApi';
import { useUnitLimited } from '../units/unitLimit';

vi.mock('../units/unitLimit', async original => ({ ...await original<typeof import('../units/unitLimit')>(), useUnitLimited: vi.fn(() => false) }));

vi.mock('../../../lib/api', async original => ({ ...await original<typeof import('../../../lib/api')>(), staffRequest: vi.fn() }));

const state = (over: Partial<SignatoryState> = {}): SignatoryState => ({
  approval_required: false,
  signatories: [{ id: 1, slot: 1, name: 'Dr Rao', title: 'Director', member_id: 5, member_name: 'Rao Account', signature_artwork_id: null, version: 1, can_change: true }],
  designs: [], ...over });

function mount(initial: SignatoryState | Error) {
  vi.mocked(staffRequest).mockReset().mockImplementation(async (_path: string, options?: RequestInit) => {
    if (!options?.method || options.method === 'GET') {
      if (initial instanceof Error) throw initial;
      return initial as never;
    }
    return { ...state({ approval_required: true }) } as never;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SignatoriesPanel makerspaceId={3} eventId={42} /></QueryClientProvider>);
}
const open = () => { const d = document.querySelector('details')!; d.open = true; };

beforeEach(() => vi.clearAllMocks());

describe('SignatoriesPanel (EP-46)', () => {
  it('lists three slots, prefilling the saved signatory and its approving account', async () => {
    mount(state());
    open();
    expect(await screen.findByDisplayValue('Dr Rao')).toBeTruthy();
    expect(screen.getByText('Rao Account')).toBeTruthy();
    expect(document.querySelectorAll('fieldset')).toHaveLength(3);
    expect(vi.mocked(staffRequest)).toHaveBeenCalledWith('/admin/events/42/certificates/signatories/');
  });

  it('disables Save until a printed name is entered, then posts the slot payload', async () => {
    mount(state({ signatories: [] }));
    open();
    const save = await screen.findByRole('button', { name: 'Save signatory 2' });
    expect(save).toBeDisabled();
    const fieldset = save.closest('fieldset')!;
    const inputs = fieldset.querySelectorAll('input.desk-input[maxlength]');
    fireEvent.change(inputs[0], { target: { value: 'Ms Iyer' } });
    fireEvent.change(inputs[1], { target: { value: 'Chair' } });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith('/admin/events/42/certificates/signatories/', expect.objectContaining({ method: 'POST' })));
    const call = vi.mocked(staffRequest).mock.calls.find(([, o]) => o?.method === 'POST')!;
    expect(JSON.parse(String(call[1]?.body))).toEqual({ slot: 2, name: 'Ms Iyer', title: 'Chair', member_id: null, signature_artwork_id: null });
  });

  it('removes a saved signatory by slot with DELETE', async () => {
    mount(state());
    open();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }));
    expect(await screen.findByRole('dialog', { name: 'Remove this signatory?' })).toHaveTextContent('Dr Rao');
    expect(vi.mocked(staffRequest).mock.calls.some(([, options]) => options?.method === 'DELETE')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Remove signatory' }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith('/admin/events/42/certificates/signatories/1/', { method: 'DELETE' }));
  });

  it('turns the approval policy on through its own endpoint and then shows per-design approval status', async () => {
    mount(state({ designs: [{ template_revision_id: 8, certificate_kind: '', released: false, slots: [{ slot: 1, signatory_id: 1, approved: true }, { slot: 2, signatory_id: 2, approved: false }] }] }));
    open();
    const toggle = await screen.findByRole('checkbox');
    expect(screen.queryByText('Approvals')).toBeNull();
    fireEvent.click(toggle);
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith('/admin/events/42/certificates/signatories/approval-policy/', { method: 'POST', body: JSON.stringify({ required: true }) }));
  });

  it('shows approved vs waiting slots when approval is required', async () => {
    mount(state({ approval_required: true, designs: [{ template_revision_id: 8, certificate_kind: '', released: false,
      slots: [{ slot: 1, signatory_id: 1, approved: true }, { slot: 2, signatory_id: 2, approved: false }] }] }));
    open();
    expect(await screen.findByText('Signatory 1: approved')).toBeTruthy();
    expect(screen.getByText('Signatory 2: waiting')).toBeTruthy();
    expect(screen.getByText(/revision 8/)).toBeTruthy();
    expect(screen.getByText(/Default design/)).toBeTruthy();
  });

  it('shows an alert when the signatory list fails to load', async () => {
    mount(new Error('Signatories are unavailable.'));
    open();
    expect((await screen.findByRole('alert')).textContent).toContain('Signatories are unavailable.');
    // Decision 2194: blank forms would save over people who are there but did not load.
    expect(screen.queryByRole('button', { name: /^Save signatory/ })).toBeNull();
  });
});

describe('SignatoriesPanel for staff limited to one unit (decision 2237)', () => {
  it('keeps the event-wide approval switch off limits and says why', async () => {
    vi.mocked(useUnitLimited).mockReturnValue(true);
    mount(state());
    open();
    const box = await screen.findByRole('checkbox', { name: /Signatories must approve/ });
    expect(box).toBeDisabled();
    expect(screen.getByRole('note').textContent).toContain('limited to one unit');
  });

  it("offers nothing on another unit's slot, and needs an account on an empty one (decision 2388)", async () => {
    vi.mocked(useUnitLimited).mockReturnValue(true);
    mount(state({ signatories: [{ ...state().signatories[0], can_change: false }] }));
    open();
    expect(await screen.findByRole('button', { name: 'Save signatory 1' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Remove' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Change account' })).toBeDisabled();
    expect(screen.getByText(/outside your unit/)).toBeTruthy();
    const empty = screen.getByRole('button', { name: 'Save signatory 2' });
    fireEvent.change(empty.closest('fieldset')!.querySelector('input.desk-input[maxlength]')!, { target: { value: 'Ms Iyer' } });
    expect(empty).toBeDisabled();
  });
});
