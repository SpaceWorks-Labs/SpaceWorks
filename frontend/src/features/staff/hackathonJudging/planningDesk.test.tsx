import type { ReactElement } from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { staffRequest, StructuredApiError } from '../../../lib/api';
import fixtures from '../../events/hackathonGallery/domain-fixtures.test.json';
import { FinalistsPanel } from './FinalistsPanel';
import { GalleryPublishPanel } from './GalleryPublishPanel';
import { JudgeConsole } from './JudgeConsole';
import { RoundProgressPanel } from './RoundProgressPanel';
import type { Round } from './types';

vi.mock('../../../lib/api', async original => ({ ...(await original<typeof import('../../../lib/api')>()), staffRequest: vi.fn() }));
const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' };
const page = (results: unknown[], extra = {}) => ({ count: results.length, next: null, previous: null, results, ...extra });
const kettle = { snapshot_id: 101, title: 'Solar Kettle', n: 3, rank: 1, score: '4.2', coverage_complete: true, warnings: [] };
const rover = { ...kettle, snapshot_id: 102, title: 'Rover', rank: 2 };
const round = (over: Record<string, unknown>) => ({ id: 1, key: 'heats', state: 'finalized', version: 4, mode: 'weighted_1_5', rows: [kettle, rover], ...over }) as unknown as Round;
type Call = { path: string; body: Record<string, unknown> | null };
const calls = (): Call[] => vi.mocked(staffRequest).mock.calls.map(([path, init]) => ({ path: String(path), body: init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : null }));
const writes = () => calls().filter(call => call.body);
const answer = (handler: (path: string, writing: boolean) => unknown) =>
  vi.mocked(staffRequest).mockImplementation(async (path, init) => handler(String(path), Boolean(init?.body)) as never);
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const wrap = (node: ReactElement, queries = client()) => <QueryClientProvider client={queries}>{node}</QueryClientProvider>;

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

describe('judging progress (F4, F5, F29)', () => {
  it('reads the only round once the rounds arrive, and names projects and judges', async () => {
    answer(() => ({ round_id: 1, state: 'open', mode: 'weighted_1_5', target: 3, below_target: [],
      judges: [{ judge_role_assignment_id: 7, name: 'Asha Rao', assigned: 2, submitted: 1, withdrawn: 0, completion: 50 }],
      outliers: [{ snapshot_id: 101, judge_role_assignment_id: 7, score: '1.0', project_mean: '4.0', rule: 'spread_25' }],
      stale_drafts: [{ assignment_id: 5, judge_role_assignment_id: 7, snapshot_id: 102, saved_at: '2026-12-01T09:00:00Z' }] }));
    const queries = client();
    const { rerender } = render(wrap(<RoundProgressPanel scope={scope} rounds={[]} />, queries));
    expect(staffRequest).not.toHaveBeenCalled();
    rerender(wrap(<RoundProgressPanel scope={scope} rounds={[round({ state: 'open' })]} />, queries));
    expect(await screen.findByText('Solar Kettle: Asha Rao scored 1.0 (mean 4.0), more than 25 points from another judge')).toBeInTheDocument();
    expect(screen.getByText(/^Asha Rao: Rover, saved/)).toBeInTheDocument();
    expect(calls()[0].path).toContain('/judging-rounds/1/progress/');
  });
});

describe('finalists (F4, F16, F30)', () => {
  it('picks projects by name and asks before advancing them', async () => {
    answer((path, writing) => path.includes('/preview/') ? { finalists: [{ snapshot_id: 102, title: 'Rover', source_rank: 2 }], fingerprint: 'fp', tied_at_cutoff: false }
      : writing ? { id: 9 } : page([]));
    render(wrap(<FinalistsPanel scope={scope} rounds={[round({}), round({ id: 2, key: 'final', state: 'draft', version: 1, rows: [] })]} />));
    fireEvent.change(screen.getByLabelText('From finalized round'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Into draft round'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('How to choose'), { target: { value: 'manual' } });
    fireEvent.click(screen.getByLabelText(/Rover/));
    fireEvent.click(screen.getByRole('button', { name: 'Preview finalists' }));
    expect(await screen.findByText('1 project advances.')).toBeInTheDocument();
    expect(calls().some(call => call.path.includes('snapshot_ids=102'))).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Advance these finalists' }));
    expect(writes()).toHaveLength(0);
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('Rover')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Advance these finalists' }));
    await waitFor(() => expect(writes()[0]?.body).toMatchObject({ snapshot_ids: [102], fingerprint: 'fp' }));
  });
  it('r4 F6: an emptied count names only the box, not its hint', () => {
    answer(() => page([]));
    render(wrap(<FinalistsPanel scope={scope} rounds={[round({}), round({ id: 2, key: 'final', state: 'draft', version: 1, rows: [] })]} />));
    fireEvent.change(screen.getByLabelText('From finalized round'), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText('Into draft round'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('How many advance'), { target: { value: '' } });
    const preview = screen.getByRole('button', { name: 'Preview finalists' });
    fireEvent.click(preview);
    expect(preview).toHaveAccessibleDescription('Fill in "How many advance" before saving.');
    expect(screen.getByRole('alert')).toHaveTextContent(/^Fill in "How many advance" before saving\.$/);
  });
  it('asks before the finalists become public', async () => {
    answer((_path, writing) => writing ? { id: 9 } : page([{ id: 9, target_round_id: 2, current: true, published_at: null, allowed_actions: ['publish'],
      finalists: [{ snapshot_id: 101, title: 'Solar Kettle', source_rank: 1 }] }]));
    render(wrap(<FinalistsPanel scope={scope} rounds={[round({ id: 2, version: 6 })]} />));
    fireEvent.click(await screen.findByRole('button', { name: 'Publish finalists' }));
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Publish finalists' }));
    await waitFor(() => expect(writes()[0]?.body).toMatchObject({ advance_id: 9, expected_version: 6 }));
  });
});

describe('gallery publication (F4, F14, F27)', () => {
  const names = new Map([[101, 'Solar Kettle'], [102, 'Rover']]);
  it('waits for the saved publication, names the projects and shows a refusal in the dialog', async () => {
    let release: (value: unknown) => void = () => undefined;
    vi.mocked(staffRequest).mockImplementation((_path, init) => init?.body
      ? Promise.reject(new StructuredApiError(409, { detail: 'Consent was withdrawn', code: 'consent_missing' })) : new Promise(resolve => { release = resolve as typeof release; }) as never);
    render(wrap(<GalleryPublishPanel scope={scope} snapshots={[101, 102]} names={names} resultRevisionId={3} />));
    expect(screen.queryByText('Frozen projects to publish')).toBeNull();
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    release({ id: null, version: 0, result_revision_id: null, entries: [] });
    fireEvent.click(await screen.findByLabelText('Solar Kettle'));
    fireEvent.click(screen.getByRole('button', { name: 'Publish gallery selection' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm' }));
    expect(await within(dialog).findByText(/Consent was withdrawn/)).toBeInTheDocument();
  });
  it('amends with a project chosen by name', async () => {
    answer((_path, writing) => writing ? { id: 4 } : { id: 4, version: 2, result_revision_id: 3, entries: [{ id: 1, version: 1, snapshot_id: 101, title: 'Solar Kettle', hidden: false }] });
    render(wrap(<GalleryPublishPanel scope={scope} snapshots={[101, 102]} names={names} resultRevisionId={3} />));
    const choice = await screen.findByLabelText('Project to add or renew');
    expect(within(choice).getByRole('option', { name: 'Solar Kettle (already shown)' })).toBeInTheDocument();
    fireEvent.change(choice, { target: { value: '102' } });
    fireEvent.change(screen.getByLabelText('Publication change reason'), { target: { value: 'New video' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publish renewed selection as an amendment' }));
    await waitFor(() => expect(writes()[0]?.body).toMatchObject({ snapshot_id: 102, reason: 'New video' }));
  });
});

describe('the judging desk with many projects (F15)', () => {
  const card = (id: number, title: string) => ({ ...fixtures.assignment, id, title, round_id: id, round_key: `Room ${id}` });
  const mount = () => render(wrap(<JudgeConsole scope={scope} renderAssets={() => null} />));
  it('shows a refusal only on the project it was for', async () => {
    answer((path, writing) => { if (writing) throw new StructuredApiError(409, { detail: 'Round closed', code: 'round_closed' });
      return path.includes('judge-assignments/?') ? page([card(1, 'Kettle'), card(2, 'Rover')]) : {}; });
    mount();
    const first = await screen.findByRole('article', { name: 'Judge Kettle' });
    fireEvent.click(within(first).getByRole('button', { name: 'Save private draft' }));
    expect(await within(first).findByText(/Round closed/)).toBeInTheDocument();
    expect(within(screen.getByRole('article', { name: 'Judge Rover' })).queryByText(/Round closed/)).toBeNull();
  });
  it('asks before another filter takes unsent scores away, and names the rounds', async () => {
    answer(path => path.includes('judge-assignments/?') ? page([card(1, 'Kettle'), card(2, 'Rover')], { state_counts: { assigned: 2 } }) : {});
    mount();
    const first = await screen.findByRole('article', { name: 'Judge Kettle' });
    expect(screen.getByRole('button', { name: 'Score next in Room 1' })).toBeInTheDocument();
    fireEvent.change(within(first).getByRole('textbox', { name: 'Private notes' }), { target: { value: 'Neat wiring' } });
    const before = calls().length;
    fireEvent.click(screen.getByRole('radio', { name: /^Scored/ }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Keep scoring' }));
    expect(calls()).toHaveLength(before);
    expect(within(first).getByRole('textbox', { name: 'Private notes' })).toHaveValue('Neat wiring');
    fireEvent.click(screen.getByRole('radio', { name: /^Scored/ }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Leave without saving' }));
    await waitFor(() => expect(calls().some(call => call.path.includes('state=scored'))).toBe(true));
  });
  it('asks before Stop scoring drops unsent scores, and moves on without a question after a submit (screens-03-r2 F4)', async () => {
    const queue = [1, 2];
    answer((path, writing) => {
      if (path.includes('/next-project/')) return { assignment_id: queue.shift() ?? null, snapshot_id: null, reason: 'fewest_reviews' };
      if (writing) return { ...card(1, 'Kettle'), state: 'scored' };
      if (path.endsWith('/judge-assignments/1/')) return card(1, 'Kettle');
      if (path.endsWith('/judge-assignments/2/')) return card(2, 'Rover');
      return path.includes('judge-assignments/?') ? page([card(1, 'Kettle')]) : {};
    });
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Score next project' }));
    await screen.findByRole('heading', { name: 'Now scoring: Kettle' });
    const bar = within(screen.getByRole('region', { name: 'Score next project' }));
    fireEvent.change(bar.getByRole('textbox', { name: 'Private notes' }), { target: { value: 'Neat wiring' } });
    fireEvent.click(bar.getByRole('button', { name: 'Stop scoring' }));
    const question = within(await screen.findByRole('dialog'));
    expect(question.getByText(/^1 project on this page has scores/)).toBeInTheDocument();
    fireEvent.click(question.getByRole('button', { name: 'Keep scoring' }));
    expect(bar.getByRole('textbox', { name: 'Private notes' })).toHaveValue('Neat wiring');
    for (const select of bar.getAllByRole('combobox')) fireEvent.change(select, { target: { value: '4' } });
    fireEvent.click(bar.getByRole('button', { name: 'Submit judgment' }));
    expect(await screen.findByRole('heading', { name: 'Now scoring: Rover' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
