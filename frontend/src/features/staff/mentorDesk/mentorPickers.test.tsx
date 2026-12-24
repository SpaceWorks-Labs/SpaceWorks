import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
const { request } = vi.hoisted(() => ({ request: vi.fn() }))
vi.mock('../../../lib/api', async () => ({ ...await vi.importActual<object>('../../../lib/api'), staffRequest: request, memberRequest: request }))
import { MentorWorkspace } from '../eventProgramme/MentorWorkspace'
import { MentorAssignmentLifecycle } from './MentorAssignmentLifecycle'
import { MentorAttentionPanel } from './MentorAttentionPanel'
import { MentorConflictForm } from './MentorConflictForm'
import { MentorRoundSetup } from './MentorRoundSetup'
import { RoleLifecycleActions } from './RoleLifecycleActions'
import { ShiftEditor } from './ShiftEditor'

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 }
const page = (results: unknown[], next: string | null = null) => ({ count: results.length, next, previous: null, results })
const aggregate = { id: 81, event_id: 42, version: 4, state: 'approved', allowed_actions: [] }
const mount = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>)
const sent = () => request.mock.calls.filter(([, init]) => init?.method).map(([path, init]) => ({ path: String(path), body: JSON.parse(init.body) }))
beforeEach(() => { request.mockReset() })

it('offers a team from the second page in the mentor desk, without a shared pager (screens-03 F25)', async () => {
  request.mockImplementation(async (path: string) => {
    if (path.includes('/teams/?page=1')) return page(Array.from({ length: 24 }, (_, i) => ({ id: i + 1, name: `Team page one ${i + 1}` })), 'next')
    if (path.includes('/teams/?page=2')) return page([{ id: 30, name: 'Thirtieth team' }])
    if (path.includes('/roles/')) return page([{ ...aggregate, role: 'mentor', member_name: 'Asha Rao' }])
    if (path.includes('readiness')) return { version: 3, items: [] }
    return page([])
  })
  mount(<MentorWorkspace scope={scope} manager roundsEnabled={false} />)
  fireEvent.click(await screen.findByRole('tab', { name: 'Assignments' }))
  expect(await screen.findByRole('checkbox', { name: 'Thirtieth team' })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Team page one 1' })).toBeInTheDocument()
})

it('names the mentor and the team of a mapping and asks before ending it (screens-03 F4, F16)', async () => {
  request.mockImplementation(async (path: string) => path.includes('?page=')
    ? page([{ ...aggregate, id: 5, state: 'active', mentor_assignment_id: 81, mentor_name: 'Asha Rao', team_id: 21, team_name: 'Solar Kettle' }]) : aggregate)
  mount(<MentorAssignmentLifecycle scope={scope} />)
  expect(await screen.findByRole('heading', { name: 'Solar Kettle · Asha Rao' })).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'End assignment' }))
  expect(sent()).toHaveLength(0)
  expect(await screen.findByRole('dialog', { name: 'End this assignment?' })).toBeVisible()
})

it('names teams, mentors and rounds in the attention panel (screens-03 F4)', async () => {
  request.mockResolvedValue({ scope: 'event', per_round: [{ round_id: 3, label: 'Progress', completed: 1, remaining: 2 }],
    attention: [{ team_id: 21, team_name: 'Solar Kettle', reason: 'away_twice', count: 2 }],
    nudges: [{ mentor_assignment_id: 81, mentor_name: 'Asha Rao', reason: 'quiet', minutes: 25 }],
    generosity: [{ mentor_assignment_id: 82, mentor_name: 'Binu', n: 1, mean: 4, z_score: null }], attention_preference: { version: 0, muted_until: null } })
  mount(<MentorAttentionPanel scope={scope} />)
  expect(await screen.findByRole('heading', { name: 'Progress' })).toBeVisible()
  expect(screen.getByText('1 visit complete · 2 teams still need a visit')).toBeVisible()
  expect(screen.getByRole('heading', { name: 'Solar Kettle needs a follow-up' })).toBeVisible()
  expect(screen.getByRole('heading', { name: 'Asha Rao' })).toBeVisible()
  expect(screen.getByRole('rowheader', { name: 'Binu' })).toBeInTheDocument()
})

it('declares a conflict with a team found by name (screens-03 F4)', async () => {
  request.mockImplementation(async (path: string) => path.includes('/teams/') ? page([{ id: 21, name: 'Solar Kettle', state: 'locked', member_count: 3 }]) : aggregate)
  mount(<MentorConflictForm scope={scope} assignmentId={81} />)
  fireEvent.focus(screen.getByRole('combobox', { name: 'Conflicting team' }))
  fireEvent.mouseDown(await screen.findByRole('option', { name: /Solar Kettle/ }))
  fireEvent.change(screen.getByLabelText('Private conflict reason'), { target: { value: 'Same company' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save conflict declaration' }))
  await waitFor(() => expect(sent()).toHaveLength(1))
  expect(sent()[0].body).toMatchObject({ mentor_assignment_id: 81, team_id: 21, reason: 'Same company' })
})

it('creates an office-hours shift from a posting and a mentor chosen by name (screens-03 F4)', async () => {
  request.mockImplementation(async (path: string) => path.includes('/volunteer-postings/') ? page([{ ...aggregate, id: 12, title: 'Bench crew' }])
    : path.includes('/roles/') ? page([{ ...aggregate, role: 'mentor', member_name: 'Asha Rao' }]) : aggregate)
  mount(<ShiftEditor scope={scope} onSaved={vi.fn()} />)
  expect(await screen.findByRole('option', { name: 'Bench crew' })).toHaveValue('12')
  fireEvent.change(screen.getByLabelText('Shift kind'), { target: { value: 'office_hours' } })
  expect(await screen.findByRole('option', { name: 'Asha Rao' })).toHaveValue('81')
})

it('admits a contributor with a ticket chosen by name (screens-03 F4)', async () => {
  request.mockImplementation(async (path: string) => path.includes('/ticket-types/')
    ? page([{ id: 3, name: 'Crew pass', purpose: 'contributor' }, { id: 4, name: 'Visitor', purpose: 'participant' }]) : aggregate)
  mount(<RoleLifecycleActions scope={scope} row={{ ...aggregate, role: 'volunteer', posting_id: 12, save_intent: null } as never} />)
  const details = screen.getByText('Admit with a contributor ticket').closest('details')!
  details.open = true
  fireEvent(details, new Event('toggle'))
  expect(await screen.findByRole('option', { name: 'Crew pass' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Visitor' })).toBeNull()
  fireEvent.change(screen.getByLabelText('Contributor ticket for application 81'), { target: { value: '3' } })
  fireEvent.click(screen.getByRole('button', { name: 'Admit contributor' }))
  await waitFor(() => expect(sent()[0]?.body).toMatchObject({ ticket_type_id: 3 }))
})

it('picks a trigger question and category by their wording (screens-03 F4)', () => {
  mount(<MentorRoundSetup scope={scope} categories={[{ key: 'pcb', label: 'PCB help' }]}
    renderFormBuilder={({ onChange }) => <button type="button" onClick={() => onChange({ version: 2, questions: [{ id: 'q_1', label: 'Do you need help?' }] })}>Fill form</button>} />)
  fireEvent.click(screen.getByRole('button', { name: 'Fill form' }))
  fireEvent.click(screen.getByRole('button', { name: 'Add help trigger' }))
  expect(screen.getByRole('option', { name: 'Do you need help?' })).toHaveValue('q_1')
  expect(screen.getByRole('option', { name: 'PCB help' })).toHaveValue('pcb')
})
