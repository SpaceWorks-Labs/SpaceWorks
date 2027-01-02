// screens-05 F6, F7, F12 and the copy suspicion: who wrote a message, typed text survives, lasting actions ask first.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { TeamPage } from './TeamPage';
import type { ProgrammeContext, Team } from './types';

const { mutate, state, request } = vi.hoisted(() => ({ mutate: vi.fn(), request: vi.fn(), state: { team: null as unknown, error: null as Error | null } }));
vi.mock('./useTeams', () => ({
  useTeams: () => ({ key: [], teams: { isLoading: false, error: state.error, data: { results: [state.team] }, refetch: vi.fn() },
    action: { mutate, isPending: false, error: null } }),
}));
vi.mock('../../../lib/api', async original => ({ ...(await original<typeof import('../../../lib/api')>()), memberRequest: request }));

const team = (over: object = {}) => ({ id: 4, event_id: 2, version: 7, state: 'forming', name: 'Makers', leader_member_id: 10,
  team_mode: 'team_together', seeking_members: true, finder_intro: 'We build boats', skills: [], eligibility_issue: false, roster_hash: '',
  allowed_actions: ['edit', 'leave', 'lock', 'invite'], members: [{ id: 1, member_id: 10, joined_at: '', profile: { display_name: 'Asha' } },
    { id: 2, member_id: 11, joined_at: '', profile: null }], join_requests: [], ...over }) as unknown as Team;
const context = { programme: { team_mode: 'team_together' }, routes: { member_base: '/api/v1/m' }, eligibility: { eligible: true },
  makerspace: { id: 1 }, event: { id: 2, timezone_name: 'Asia/Kolkata' } } as unknown as ProgrammeContext;
const tree = (client: QueryClient) => <QueryClientProvider client={client}><MemoryRouter>
  <TeamPage context={context} accountId={3} inviteUrl={() => 'https://lab.test/invite'} /></MemoryRouter></QueryClientProvider>;
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

beforeEach(() => {
  mutate.mockReset(); state.team = team(); state.error = null;
  request.mockReset(); request.mockResolvedValue({ count: 0, results: [], next: null, previous: null });
});

describe('team page', () => {
  it('names the author of every message, in the event time zone', async () => {
    const row = { body: 'Hi', created_at: '2027-01-18T13:00:00Z' };
    request.mockResolvedValue({ count: 4, next: null, previous: null, results: [
      { ...row, id: 1, member_id: 10, is_mine: false, profile: { display_name: 'Asha' } }, { ...row, id: 2, member_id: 3, is_mine: true, profile: null },
      { ...row, id: 3, member_id: 11, is_mine: false, profile: null }, { ...row, id: 4, member_id: 99, is_mine: false, profile: null }] });
    render(tree(client()));
    const list = within(await within(screen.getByRole('region', { name: 'Team conversation' })).findByRole('list'));
    const rows = await waitFor(() => { const found = list.getAllByRole('listitem'); expect(found).toHaveLength(4); return found; });
    ['Asha', 'You', 'Teammate 2', 'Former teammate'].forEach((name, index) => expect(within(rows[index]).getByText(name)).toBeVisible());
    expect(rows[0]).toHaveTextContent(/6:30/);
  });

  it('keeps the typed introduction when the team changes on the server', async () => {
    const queries = client(), view = render(tree(queries));
    fireEvent.change(screen.getByLabelText('Finder introduction'), { target: { value: 'We build better boats' } });
    state.team = team({ version: 8, seeking_members: false });
    view.rerender(tree(queries));
    expect(screen.getByLabelText('Finder introduction')).toHaveValue('We build better boats');
    expect(screen.getByText('You have unsaved changes.')).toBeVisible();
  });

  it('keeps the page and the typed text when one refresh fails (r2 F5)', () => {
    const queries = client(), view = render(tree(queries));
    fireEvent.change(screen.getByLabelText('Finder introduction'), { target: { value: 'We build better boats' } });
    state.error = new TypeError('Failed to fetch');
    view.rerender(tree(queries));
    expect(screen.getByText("Couldn't refresh.")).toBeVisible();
    expect(screen.getByLabelText('Finder introduction')).toHaveValue('We build better boats');
    state.error = null;
    view.rerender(tree(queries));
    expect(screen.queryByText("Couldn't refresh.")).toBeNull();
    expect(screen.getByLabelText('Finder introduction')).toHaveValue('We build better boats');
  });

  it('keeps what was typed while a save ran, and says it is unsaved (r2 F5)', () => {
    const queries = client(), view = render(tree(queries));
    const intro = () => screen.getByLabelText('Finder introduction');
    fireEvent.change(intro(), { target: { value: 'First' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save team' }));
    fireEvent.change(intro(), { target: { value: 'First and second' } });
    act(() => { mutate.mock.calls[0][1].onSuccess({}); });
    state.team = team({ version: 8, finder_intro: 'First' });
    view.rerender(tree(queries));
    expect(intro()).toHaveValue('First and second');
    expect(screen.getByText('You have unsaved changes.')).toBeVisible();
  });

  it('says before the save that someone else changed the same field (screens-04-r3 F5)', () => {
    const queries = client(), view = render(tree(queries));
    fireEvent.change(screen.getByLabelText('Team name'), { target: { value: 'Builders' } });
    state.team = team({ version: 8, finder_intro: 'New words' });
    view.rerender(tree(queries));
    expect(screen.queryByText(/changed elsewhere/)).toBeNull();
    state.team = team({ version: 9, name: 'Sailors' });
    view.rerender(tree(queries));
    expect(screen.getByText(/changed elsewhere/)).toBeVisible();
    expect(screen.getByLabelText('Team name')).toHaveValue('Builders');
  });

  it('follows the server while nothing is typed', () => {
    const queries = client(), view = render(tree(queries));
    state.team = team({ version: 8, finder_intro: 'New words' });
    view.rerender(tree(queries));
    expect(screen.getByLabelText('Finder introduction')).toHaveValue('New words');
  });

  it('asks before sealing and submitting for the whole team', async () => {
    render(tree(client()));
    fireEvent.click(screen.getByRole('button', { name: 'Seal and submit team application' }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Seal and submit' }));
    expect(mutate).toHaveBeenCalledWith({ suffix: '/teams/4/lock/', body: { expected_version: 7 }, method: 'POST' }, expect.anything());
  });

  it('copies the invitation link', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', Object.assign(Object.create(navigator), { clipboard: { writeText } }));
    mutate.mockImplementation((_input, options) => options.onSuccess({ token: 'abc', team_version: 8 }));
    render(tree(client()));
    fireEvent.click(screen.getByRole('button', { name: 'Create invitation link' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Copy link' }));
    expect(await screen.findByText('Copied.')).toBeVisible();
    expect(writeText).toHaveBeenCalledWith('https://lab.test/invite');
    vi.unstubAllGlobals();
  });
});
