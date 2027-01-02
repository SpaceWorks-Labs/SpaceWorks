import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
const { request } = vi.hoisted(() => ({ request: vi.fn() }))
vi.mock('../../../lib/api', async () => ({ ...await vi.importActual<object>('../../../lib/api'), staffRequest: request, memberRequest: request }))
import { StructuredApiError } from '../../../lib/api/errors'
import { MentorWorkspace } from '../eventProgramme/MentorWorkspace'
import { ContributorSetupPanel } from './ContributorSetupPanel'

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 }
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results })
const aggregate = { id: 81, event_id: 42, version: 4, state: 'approved', allowed_actions: [] }
const draft = { ...aggregate, id: 6, version: 3, state: 'draft', index: 1, key: 'progress', label: 'Progress', opens_at: '2026-12-01T09:00:00Z', closes_at: '2026-12-01T10:00:00Z',
  form_schema: {}, note_keys: [], rating_keys: [], allow_fresh_eyes_override: false, allow_conflict_override: false, practice_run_id: null, help_trigger_rules: [] }
let rounds: object[] = []
let teams: () => unknown = () => page([])
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } })
const mount = (node: ReactNode) => render(<QueryClientProvider client={client()}>{node}</QueryClientProvider>)
const sent = () => request.mock.calls.filter(([, init]) => init?.method).map(([path, init]) => ({ path: String(path), method: init.method, body: JSON.parse(init.body) }))
beforeEach(() => {
  rounds = [draft]; teams = () => page([])
  request.mockReset()
  request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method) return { ...draft, version: 4 }
    if (path.includes('/mentor-rounds/?')) return page(rounds)
    if (path.includes('/mentor-rounds/')) return draft
    if (path.includes('/help-teams/')) return teams()
    if (path.includes('/help-types/')) return page([{ ...aggregate, id: 2, key: 'pcb', label: 'PCB help', skill_tags: [], priority: 1, open_limit: 1, claim_minutes: 10, expiry_minutes: 60, organizer_contact_action: '' }])
    if (path.includes('readiness')) return { version: 3, items: [] }
    return page([])
  })
})
const chooseRound = async () => {
  mount(<MentorWorkspace scope={scope} manager roundsEnabled />)
  fireEvent.click(await screen.findByRole('tab', { name: 'Check-in rounds' }))
  await screen.findByRole('option', { name: 'Progress (Draft)' })
  fireEvent.change(screen.getByLabelText('Mentor check-in round'), { target: { value: '6' } })
}

describe('mentor check-in rounds (screens-03-r2 F1)', () => {
  it('opens a draft round after a question, with its version', async () => {
    await chooseRound()
    fireEvent.click(await screen.findByRole('button', { name: 'Open round' }))
    expect(sent()).toHaveLength(0)
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Open Progress?' })).getByRole('button', { name: 'Open round' }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]).toMatchObject({ path: expect.stringMatching(/\/mentor-rounds\/6\/open\/$/), method: 'POST', body: { expected_version: 3 } })
  })
  it('corrects a draft round with the version first shown, and asks to save before opening', async () => {
    await chooseRound()
    fireEvent.change(await screen.findByLabelText('Round label'), { target: { value: 'First check' } })
    expect(screen.getAllByText('Save your changes first.')).toHaveLength(2)
    fireEvent.click(screen.getByRole('button', { name: 'Save round' }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0]).toMatchObject({ path: expect.stringMatching(/\/mentor-rounds\/6\/$/), method: 'PATCH', body: { label: 'First check', expected_version: 3 } })
    expect(sent()[0].body).not.toHaveProperty('opens_at')
  })
  it('gives the round setup and the visits beside it their own keys (screens-01a-r3 L2)', async () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    try {
      await chooseRound()
      expect(await screen.findByLabelText('Round label')).toHaveValue('Progress')
      fireEvent.change(screen.getByLabelText('Mentor check-in round'), { target: { value: '0' } })
      expect(screen.getAllByLabelText('Round label')).toHaveLength(1)
      expect(screen.getByLabelText('Round label')).toHaveValue('')
      expect(errors.mock.calls.filter(call => String(call[0]).includes('same key'))).toEqual([])
    } finally { errors.mockRestore() }
  })
  it('only offers Close for an open round', async () => {
    rounds = [{ ...draft, state: 'live' }]
    mount(<MentorWorkspace scope={scope} manager roundsEnabled />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Check-in rounds' }))
    await screen.findByRole('option', { name: 'Progress (Open)' })
    fireEvent.change(screen.getByLabelText('Mentor check-in round'), { target: { value: '6' } })
    fireEvent.click(await screen.findByRole('button', { name: 'Close round' }))
    expect(screen.queryByLabelText('Round label')).toBeNull()
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Close Progress?' })).getByRole('button', { name: 'Close round' }))
    await waitFor(() => expect(sent()[0]?.path).toMatch(/\/mentor-rounds\/6\/close\/$/))
  })
  it('selects a round it just created and says that it is a draft', async () => {
    rounds = []
    mount(<MentorWorkspace scope={scope} manager roundsEnabled />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Check-in rounds' }))
    fireEvent.change(screen.getByLabelText('Round key'), { target: { value: 'progress' } })
    fireEvent.change(screen.getByLabelText('Round label'), { target: { value: 'Progress' } })
    fireEvent.change(screen.getByLabelText('Round opens'), { target: { value: '2026-12-01T09:00' } })
    fireEvent.change(screen.getByLabelText('Round closes'), { target: { value: '2026-12-01T10:00' } })
    rounds = [draft]
    fireEvent.click(screen.getByRole('button', { name: 'Save round' }))
    expect(await screen.findByText(/Progress is saved as a draft/)).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Open round' })).toBeInTheDocument()
  })
})

describe('help raised by a mentor (screens-03-r2 F2)', () => {
  it('sends the team that was chosen by name', async () => {
    teams = () => page([{ id: 21, name: 'Solar Kettle' }])
    mount(<MentorWorkspace scope={scope} manager roundsEnabled={false} />)
    fireEvent.change(await screen.findByLabelText('What do you need help with?'), { target: { value: 'Smoke' } })
    expect(screen.getByRole('option', { name: 'Solar Kettle' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Help category'), { target: { value: 'pcb' } })
    fireEvent.click(screen.getByRole('button', { name: 'Request help' }))
    await waitFor(() => expect(sent()[0]?.body).toMatchObject({ team_id: 21, type_key: 'pcb' }))
  })
  it('has no form without a team, and says why', async () => {
    mount(<MentorWorkspace scope={scope} manager={false} roundsEnabled={false} />)
    expect(await screen.findByText(/There is no team you can help/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Request help' })).toBeNull()
  })
  it('hides the form from someone who is not a mentor', async () => {
    teams = () => { throw new StructuredApiError(404, { detail: 'Not found.', code: 'not_found' }) }
    mount(<MentorWorkspace scope={scope} manager roundsEnabled={false} />)
    await waitFor(() => expect(request.mock.calls.some(([path]) => String(path).includes('/help-teams/'))).toBe(true))
    await waitFor(() => expect(screen.queryByText('Raise help for a team')).toBeNull())
  })
})

it("keeps a typed shift when a colleague's newer version arrives (screens-03-r2 F7)", async () => {
  let version = 3
  const shift = () => ({ ...aggregate, id: 5, version, state: 'open', posting_id: 12, kind: 'volunteer', task: 'Front desk', zone: '', capacity: 2, starts_at: '2026-12-01T09:00:00Z',
    ends_at: '2026-12-01T10:00:00Z', signup_deadline: '2026-12-01T08:00:00Z', mentor_assignment_id: null, grace_minutes: 15, approval_required: true, waitlist_enabled: true, permission_preset: [], requirements: {} })
  request.mockImplementation(async (path: string, init?: { method?: string }) => init?.method ? shift() : path.includes('/shifts/5/') ? shift()
    : path.includes('/shifts/') ? page([shift()]) : path.includes('/volunteer-postings/') ? page([{ ...aggregate, id: 12, title: 'Bench crew' }]) : page([]))
  const queries = client()
  render(<QueryClientProvider client={queries}><ContributorSetupPanel scope={scope} renderFormBuilder={() => null} /></QueryClientProvider>)
  fireEvent.click(await screen.findByRole('tab', { name: 'Shifts and office hours' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Edit Front desk' }))
  fireEvent.change(await screen.findByLabelText('Task'), { target: { value: 'Welcome table' } })
  version = 4
  await queries.refetchQueries()
  expect(screen.getByLabelText('Task')).toHaveValue('Welcome table')
  fireEvent.click(screen.getByRole('button', { name: 'Save shift' }))
  await waitFor(() => expect(sent()[0]?.body).toMatchObject({ expected_version: 3, task: 'Welcome table' }))
})
