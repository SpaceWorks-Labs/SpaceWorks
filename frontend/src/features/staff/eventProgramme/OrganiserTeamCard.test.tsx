import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StructuredApiError, staffRequest } from '../../../lib/api';
import { ToastHost } from '../../../components/ui';
import { clearToasts } from '../../../components/ui/toastStore';
import { OrganiserTeamCard } from './OrganiserTeamCard';

vi.mock('../../../lib/api', async original => ({ ...(await original<typeof import('../../../lib/api')>()), staffRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock('./sessionScope', () => ({ sessionScope: () => ['actor-17'] }));
afterEach(() => { vi.clearAllMocks(); clearToasts(); });

const team = { id: 7, event_id: 42, name: 'Copper', state: 'forming', version: 4, member_count: 3, eligibility_issue: false };
function renderCard(moderation = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><OrganiserTeamCard eventId={42} team={team} moderation={moderation} /><ToastHost /></QueryClientProvider>);
  return client;
}
const body = (suffix: string) => JSON.parse(String(vi.mocked(staffRequest).mock.calls.find(([path]) => String(path).endsWith(suffix))?.[1]?.body));
async function deleteTeam() {
  fireEvent.click(screen.getByRole('button', { name: 'Delete team' }));
  fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete team' }));
  return screen.findByText('Copper deleted. You can undo this for five minutes.');
}

describe('organiser team delete with undo (C6)', () => {
  it('deletes with the team version and restores from the toast with the deleted version', async () => {
    vi.mocked(staffRequest).mockImplementation(async (path) => (String(path).endsWith('/delete/')
      ? { ...team, state: 'disbanded', version: 5 } : { ...team, version: 6 }) as never);
    renderCard();
    await deleteTeam();
    expect(body('/teams/7/delete/')).toMatchObject({ expected_version: 4 });
    expect(body('/teams/7/delete/').operation_id).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(await screen.findByText('Action undone.')).toBeTruthy();
    expect(body('/teams/7/restore/')).toMatchObject({ expected_version: 5 });
  });

  it('says plainly when the five-minute window has passed', async () => {
    vi.mocked(staffRequest).mockImplementation(async (path) => {
      if (String(path).endsWith('/restore/')) throw new StructuredApiError(409, { code: 'undo_expired', detail: 'The undo window has passed.' });
      return { ...team, state: 'disbanded', version: 5 } as never;
    });
    renderCard();
    await deleteTeam();
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    await waitFor(() => expect(screen.getByText('Could not undo: The five-minute undo window has passed.')).toBeTruthy());
  });

  it('shows no moderation actions while events.team_moderation is off', () => {
    renderCard(false);
    expect(screen.queryByRole('button', { name: 'Delete team' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Rename' })).toBeNull();
  });
});

it('moves a member to a team that is on another page of the list (screens-03 F25)', async () => {
  vi.mocked(staffRequest).mockImplementation(async (path) => {
    if (String(path).includes('/teams/?')) return { results: [{ id: 61, name: 'Zinc', state: 'forming', member_count: 2 }, team] } as never;
    if (String(path).includes('/move-member/')) return { ...team, version: 5 } as never;
    return { members: [{ member_id: 31, display_name: 'Asha Rao', is_leader: true }] } as never;
  });
  renderCard();
  fireEvent.click(screen.getByRole('button', { name: 'Move a member' }));
  fireEvent.change(await screen.findByLabelText('Member'), { target: { value: (await screen.findByRole('option', { name: 'Asha Rao (leader)' }) as HTMLOptionElement).value } });
  fireEvent.change(screen.getByLabelText('Move to'), { target: { value: 'Zinc' } });
  await waitFor(() => expect(vi.mocked(staffRequest).mock.calls.some(([path]) => String(path).includes('q=Zinc') && String(path).includes('state=forming'))).toBe(true));
  fireEvent.mouseDown(await screen.findByRole('option', { name: /Zinc/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Move member' }));
  await waitFor(() => expect(body('/move-member/')).toMatchObject({ member_id: 31, to_team_id: 61 }));
});
