import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
const { request, drafts } = vi.hoisted(() => ({ request: vi.fn(), drafts: new Map<string, Record<string, unknown>>() }))
vi.mock('../../../lib/api', async original => ({ ...await original<object>(), staffRequest: request }))
vi.mock('./roundDrafts', () => ({
  saveRoundDraft: vi.fn(async (scope: string, team: number, _closes: string, answers: Record<string, unknown>) => { drafts.set(`${scope}:${team}`, answers) }),
  readRoundDraft: vi.fn(async (scope: string, team: number) => drafts.get(`${scope}:${team}`) ?? null),
  clearTeamDraft: vi.fn(async (scope: string, team: number) => { drafts.delete(`${scope}:${team}`) }),
  clearRoundDrafts: vi.fn(async (scope: string) => { for (const key of drafts.keys()) if (key.startsWith(scope)) drafts.delete(key) }),
}))
import { MentorRoundsPanel } from './MentorRoundsPanel'

const lease = (version = 1) => ({ id: 3, event_id: 42, version, state: 'active', allowed_actions: [], lease_uuid: 'u1', generation: 1, expires_at: '2099-01-01T00:00:00Z', team_id: 21 })
const team = (team_id: number, team_alias: string, extra = {}) => ({ team_id, team_alias, visit_state: 'open', lease: null, prior_notes: [], ...extra })
const round = (teams: unknown[]) => ({ id: 5, event_id: 42, version: 3, state: 'live', allowed_actions: [], label: 'Round one', closes_at: '2099-01-01T00:00:00Z',
  form_schema: { questions: [{ id: 'blockers', label: 'What is blocking them?' }] }, teams })
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MentorRoundsPanel scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} roundId={5} sessionId="s"
    renderForm={({ answers, onChange, disabled }) => <fieldset disabled={disabled}><input aria-label="Notes" value={String(answers.notes ?? '')} onChange={event => onChange({ notes: event.target.value })} /></fieldset>} />
</QueryClientProvider>)
const openVisit = (at: number) => fireEvent.click(screen.getAllByRole('button', { name: 'Open visit' })[at])
beforeEach(() => { request.mockReset(); drafts.clear() })

it('keeps the visit form open while the lease is renewed (F8)', async () => {
  const beats: string[] = []
  request.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === 'POST') { beats.push(path); return new Promise(() => {}) }
    return Promise.resolve(round([team(21, 'Bench A', { visit_state: 'busy', lease: lease() })]))
  })
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    mount(); await screen.findByText('Round one'); openVisit(0)
    const notes = await screen.findByLabelText('Notes')
    await act(() => vi.advanceTimersByTimeAsync(30_100))
    expect(beats.some(path => path.endsWith('/heartbeat/'))).toBe(true)
    expect(notes).toBeEnabled()
  } finally { vi.useRealTimers() }
})

it('keeps a draft when the mentor leaves the tab or opens another team (F9)', async () => {
  request.mockResolvedValue(round([team(21, 'Bench A', { prior_notes: [{ round_id: 4, notes: { blockers: 'Motor' }, away: false }] }), team(22, 'Bench B')]))
  const first = mount(); await screen.findByText('Round one'); openVisit(0)
  expect(await screen.findByText('What is blocking them?: Motor')).toBeVisible()
  await waitFor(() => expect(screen.getAllByRole('heading', { name: 'Bench A' })[0]).toHaveFocus())
  fireEvent.change(screen.getByLabelText('Notes'), { target: { value: 'Half typed' } })
  openVisit(1)
  await waitFor(() => expect(screen.getByLabelText('Notes')).toHaveValue(''))
  first.unmount()
  mount(); await screen.findByText('Round one'); openVisit(0)
  await waitFor(() => expect(screen.getByLabelText('Notes')).toHaveValue('Half typed'))
})
