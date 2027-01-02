import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { staffRequest, StructuredApiError } from '../../../lib/api';
import { notifySessionCleared } from '../../../lib/api/sessionContext';
import fixtures from '../../events/hackathonGallery/domain-fixtures.test.json';
import { JudgeConsole } from './JudgeConsole';

vi.mock('../../../lib/api', async original => ({ ...(await original<typeof import('../../../lib/api')>()), staffRequest: vi.fn() }));
const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' };
const card = (id: number, title: string, over = {}) => ({ ...fixtures.assignment, id, title, round_id: 5, round_key: 'Heats', closes_at: '2999-01-01T00:00:00Z', ...over });
const page = (results: unknown[], over = {}) => ({ count: results.length, next: null, previous: null, results, ...over });
type Answer = (path: string, writing: boolean) => unknown;
const answer = (handler: Answer) => vi.mocked(staffRequest).mockImplementation(async (path, init) => handler(String(path), Boolean(init?.body)) as never);
let client: QueryClient;
const mount = (over = {}) => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><JudgeConsole scope={{ ...scope, ...over }} renderAssets={() => null} /></QueryClientProvider>);
};
const project = (title: string) => screen.findByRole('article', { name: `Judge ${title}` });
const notes = (article: HTMLElement) => within(article).getByRole('textbox', { name: 'Private notes' });
const type = (article: HTMLElement, value: string) => fireEvent.change(notes(article), { target: { value } });
const reload = () => act(async () => { await client.invalidateQueries(); });

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });
afterEach(() => { act(() => notifySessionCleared('person')); });

describe("a judge's typed scores (screens-03-r3 F1)", () => {
  it('stay on screen when a later reload of the list fails', async () => {
    let broken = false;
    answer(() => { if (broken) throw new StructuredApiError(503, { detail: 'Busy.' }); return page([card(1, 'Kettle')]); });
    mount();
    type(await project('Kettle'), 'Neat wiring');
    broken = true; await reload();
    expect(await screen.findByText('Your projects could not be reloaded. What you typed is still here.')).toBeInTheDocument();
    expect(notes(await project('Kettle'))).toHaveValue('Neat wiring');
  });

  it('stay on the other cards when one project is no longer theirs', async () => {
    answer((_path, writing) => { if (writing) throw new StructuredApiError(404, { code: 'not_found', detail: 'Not found.' });
      return page([card(1, 'Kettle'), card(2, 'Rover')]); });
    mount();
    const first = await project('Kettle');
    type(first, 'For the kettle'); type(await project('Rover'), 'For the rover');
    fireEvent.click(within(first).getByRole('button', { name: 'Save private draft' }));
    expect(await within(first).findByText('This project is no longer yours to judge. What you typed was not sent.')).toBeInTheDocument();
    expect(notes(await project('Rover'))).toHaveValue('For the rover');
  });

  it('close the whole desk when judging itself is taken away', async () => {
    let denied = false;
    answer(() => { if (denied) throw new StructuredApiError(403, { detail: 'No access.' }); return page([card(1, 'Kettle')]); });
    mount();
    type(await project('Kettle'), 'Neat wiring');
    denied = true; await reload();
    await waitFor(() => expect(screen.queryByRole('article')).toBeNull());
  });

  it('come back with a card that left the page and returned', async () => {
    let rows = [card(1, 'Kettle'), card(2, 'Rover')];
    answer(() => page(rows));
    mount();
    type(await project('Rover'), 'Fast');
    rows = [card(1, 'Kettle')]; await reload();
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Judge Rover' })).toBeNull());
    rows = [card(1, 'Kettle'), card(2, 'Rover')]; await reload();
    expect(notes(await project('Rover'))).toHaveValue('Fast');
    expect(screen.getByText('What you typed here before was kept on this device. It is not sent yet.')).toBeInTheDocument();
  });

  it('are never offered to another person, and are gone after a sign-out', async () => {
    answer(() => page([card(1, 'Kettle')]));
    const first = mount();
    type(await project('Kettle'), 'Neat wiring');
    first.unmount();
    const other = mount({ actorId: 4 });
    expect(notes(await project('Kettle'))).toHaveValue('');
    other.unmount();
    const again = mount();
    expect(notes(await project('Kettle'))).toHaveValue('Neat wiring');
    again.unmount();
    act(() => notifySessionCleared('person'));
    mount();
    expect(notes(await project('Kettle'))).toHaveValue('');
  });

  it('are forgotten once they are submitted, also when the reload after it fails', async () => {
    let sent = false;
    answer((_path, writing) => { if (writing) { sent = true; return { id: 1, version: 5 }; }
      if (sent) throw new StructuredApiError(503, { detail: 'Busy.' }); return page([card(1, 'Kettle')]); });
    const first = mount();
    const kettle = await project('Kettle');
    fireEvent.change(within(kettle).getByRole('combobox', { name: /Build quality/ }), { target: { value: '4' } });
    fireEvent.click(within(kettle).getByRole('button', { name: 'Submit judgment' }));
    await screen.findByText('Your projects could not be reloaded. What you typed is still here.');
    await waitFor(() => expect(within(kettle).getByRole('button', { name: 'Submit judgment' })).toBeDisabled());
    first.unmount(); sent = false;
    mount();
    expect(within(await project('Kettle')).getByRole('combobox', { name: /Build quality/ })).toHaveValue('');
  });
});

describe('a card sends the version it was typed on (screens-03-r3 F2)', () => {
  const NEWER = 'A newer version of this project was saved since you started typing. Your text is still here, but it cannot be sent over the newer version.';
  const sentBodies = () => vi.mocked(staffRequest).mock.calls.filter(([, init]) => init?.body).map(([, init]) => JSON.parse(String(init!.body)));

  it('names the first version when a newer one arrives, says so, and can let the draft go', async () => {
    let version = 4; let kept = 'First notes';
    answer((_path, writing) => { if (writing) throw new StructuredApiError(409, { code: 'stale_version', detail: 'This item changed.' });
      return page([card(1, 'Kettle', { version, notes: kept })]); });
    mount();
    type(await project('Kettle'), 'Typed here');
    version = 6; kept = 'Typed on another phone'; await reload();
    const kettle = await project('Kettle');
    expect(await within(kettle).findByText(NEWER)).toBeInTheDocument();
    expect(notes(kettle)).toHaveValue('Typed here');
    fireEvent.click(within(kettle).getByRole('button', { name: 'Save private draft' }));
    await waitFor(() => expect(sentBodies()).toHaveLength(1));
    expect(sentBodies()[0]).toMatchObject({ expected_version: 4, notes: 'Typed here' });
    expect(await within(kettle).findByText('Your draft is still here. Reload the assignment to review a changed version before trying again.')).toBeInTheDocument();
    fireEvent.click(within(kettle).getByRole('button', { name: 'Discard this draft and reload the assignment' }));
    await waitFor(async () => expect(notes(await project('Kettle'))).toHaveValue('Typed on another phone'));
    expect(screen.queryByText(NEWER)).toBeNull();
  });

  it('shows the new scores at once on a card nobody typed in', async () => {
    let row = card(1, 'Kettle', { version: 4, notes: '' });
    answer(() => page([row]));
    mount(); await project('Kettle');
    row = card(1, 'Kettle', { version: 5, notes: 'Saved elsewhere' }); await reload();
    await waitFor(async () => expect(notes(await project('Kettle'))).toHaveValue('Saved elsewhere'));
    expect(screen.queryByText(NEWER)).toBeNull();
  });

  it('goes on typing after a private draft whose reload failed, with the version that was saved', async () => {
    let saves = 0;
    answer((_path, writing) => { if (writing) { saves += 1; return { id: 1, version: 4 + saves }; }
      if (saves) throw new StructuredApiError(503, { detail: 'Busy.' }); return page([card(1, 'Kettle', { version: 4 })]); });
    mount();
    const kettle = await project('Kettle');
    type(kettle, 'One'); fireEvent.click(within(kettle).getByRole('button', { name: 'Save private draft' }));
    await screen.findByText('Your projects could not be reloaded. What you typed is still here.');
    await waitFor(() => expect(notes(kettle)).toBeEnabled());
    type(kettle, 'Two'); fireEvent.click(within(kettle).getByRole('button', { name: 'Save private draft' }));
    await waitFor(() => expect(sentBodies()).toHaveLength(2));
    expect(sentBodies().map(body => body.expected_version)).toEqual([4, 5]);
  });
});
