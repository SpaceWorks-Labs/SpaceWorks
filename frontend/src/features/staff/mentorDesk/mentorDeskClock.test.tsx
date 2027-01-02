// The organiser's or mentor's browser is in Berlin, whatever machine runs this.
process.env.TZ = 'Europe/Berlin'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
const { request } = vi.hoisted(() => ({ request: vi.fn() }))
vi.mock('../../../lib/api', async original => ({ ...await original<object>(), staffRequest: request, memberRequest: request }))
import { EventTimeZone } from '../../events/EventTimeInput'
import { ContributorDesk } from '../../events/programme/ContributorDesk'
import { MentorSettingsPanel } from './MentorSettingsPanel'
import { PostingEditor, type PostingConfig } from './PostingEditor'
import { ShiftEditor, type ShiftConfig } from './ShiftEditor'

/** Lead of space-clock-r2 (screens-01a-r3 F2): contributor forms type and show times on the event's clock. */
const scope = { accountId: 17, makerspaceId: 9, eventId: 42 }
const aggregate = { id: 81, event_id: 42, version: 4, allowed_actions: [] }
const requirements = {}
const shift: ShiftConfig = { ...aggregate, state: 'open', posting_id: 12, kind: 'volunteer', starts_at: '2027-01-15T20:30:00Z', ends_at: '2027-01-15T22:30:00Z',
  signup_deadline: '2027-01-14T20:30:00Z', task: 'Door', zone: 'A', capacity: 2, available: 1, signup: null, mentor_assignment_id: null,
  grace_minutes: 15, approval_required: false, waitlist_enabled: false, requirements, permission_preset: [] }
const posting: PostingConfig = { ...aggregate, state: 'open', title: 'Door crew', role: 'volunteer', description: '', briefing: '', skills: [], visibility: 'public',
  approval_required: true, opens_at: '2027-01-15T20:30:00Z', closes_at: '2027-01-15T22:30:00Z', requirements, permission_preset: [], form_schema: {} }
const profile = { ...aggregate, state: 'active', assignment_id: 81, skills: ['pcb'], affiliation: '', max_active_teams: 4,
  availability: [{ starts_at: '2027-01-15T20:30:00Z', ends_at: '2027-01-15T22:30:00Z' }] }
const mount = (node: ReactNode, zone = 'Asia/Kolkata') => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventTimeZone.Provider value={zone}>{node}</EventTimeZone.Provider></QueryClientProvider></MemoryRouter>)
const saved = async () => {
  const calls = () => request.mock.calls.filter(([, init]) => init?.method === 'PATCH')
  await waitFor(() => expect(calls()).toHaveLength(1))
  return JSON.parse(calls()[0][1].body)
}
beforeEach(() => {
  request.mockReset()
  request.mockImplementation(async (path: string) => path.includes('/mentor-profiles/') ? profile
    : path.includes('/role-applications/81/') ? { ...aggregate, role: 'mentor', state: 'approved', entitlement_active: true }
      : { count: 0, next: null, previous: null, results: [] })
})

it('a shift shows the event clock; saving it untouched moves no time, a typed time is the event\'s', async () => {
  const view = mount(<ShiftEditor scope={scope} initial={shift} onSaved={vi.fn()} />)
  expect(screen.getByLabelText('Shift starts')).toHaveValue('2027-01-16T02:00')
  expect(screen.getByLabelText('Signup deadline')).toHaveValue('2027-01-15T02:00')
  fireEvent.click(screen.getByRole('button', { name: 'Save shift' }))
  const untouched = await saved()
  for (const key of ['starts_at', 'ends_at', 'signup_deadline']) expect(untouched).not.toHaveProperty(key)
  view.unmount(); request.mockClear()
  mount(<ShiftEditor scope={scope} initial={shift} onSaved={vi.fn()} />)
  fireEvent.change(screen.getByLabelText('Shift ends'), { target: { value: '2027-01-16T05:00' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save shift' }))
  const typed = await saved()
  expect(typed).toMatchObject({ ends_at: '2027-01-15T23:30:00.000Z' })
  expect(typed).not.toHaveProperty('starts_at')
})

it('a stored second hour of the clock-change night stays the second', async () => {
  mount(<ShiftEditor scope={scope} initial={{ ...shift, starts_at: '2027-10-31T01:30:00Z', ends_at: '2027-10-31T05:00:00Z' }} onSaved={vi.fn()} />, 'Europe/Berlin')
  expect(screen.getByLabelText('Shift starts')).toHaveValue('2027-10-31T02:30')
  fireEvent.click(screen.getByRole('button', { name: 'Save shift' }))
  expect(await saved()).not.toHaveProperty('starts_at')
})

it('a posting shows the event clock and saves untouched times as they were', async () => {
  mount(<PostingEditor scope={scope} initial={posting} renderFormBuilder={() => null} onSaved={vi.fn()} />)
  expect(screen.getByLabelText('Applications open')).toHaveValue('2027-01-16T02:00')
  fireEvent.click(screen.getByRole('button', { name: 'Save posting' }))
  const body = await saved()
  expect(body).not.toHaveProperty('opens_at')
  expect(body).not.toHaveProperty('closes_at')
})

it('mentor availability shows the event clock; one typed window leaves the other end alone', async () => {
  mount(<MentorSettingsPanel scope={scope} assignmentId={81} />)
  expect(await screen.findByLabelText('Window 1 starts')).toHaveValue('2027-01-16T02:00')
  fireEvent.change(screen.getByLabelText('Window 1 ends'), { target: { value: '2027-01-16T05:00' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save mentor settings' }))
  expect((await saved()).availability).toEqual([{ starts_at: '2027-01-15T20:30:00.000Z', ends_at: '2027-01-15T23:30:00.000Z' }])
})

it('a mentor on their own desk types availability on the event clock too', async () => {
  const context = { event: { timezone_name: 'Asia/Kolkata' }, programme: { capabilities: { 'events.mentor_rounds': false } } }
  render(<MemoryRouter initialEntries={['/desk/81']}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <Routes><Route path="/desk/:assignmentId" element={<ContributorDesk scope={scope} context={context as never} kind="mentor" />} /></Routes></QueryClientProvider></MemoryRouter>)
  const tab = await screen.findByText('Settings and conflicts')
  fireEvent.click(tab)
  expect(await screen.findByLabelText('Window 1 starts')).toHaveValue('2027-01-16T02:00')
  expect(screen.getAllByText('Event time (Asia/Kolkata).')).toHaveLength(2)
})
