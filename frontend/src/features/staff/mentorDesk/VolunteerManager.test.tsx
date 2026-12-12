import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const request = vi.hoisted(() => vi.fn())
vi.mock('../../../lib/api', async () => ({ ...await vi.importActual<typeof import('../../../lib/api')>('../../../lib/api'), staffRequest: request }))
import { VolunteerManager } from './VolunteerManager'

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 }
const envelope = { event_id: 42, state: 'open', version: 1, allowed_actions: [], created_at: '2026-11-01T10:00:00Z', updated_at: '2026-11-01T10:00:00Z' }
const shift = { ...envelope, id: 5, posting_id: 1, kind: 'volunteer_shift', starts_at: '2026-11-20T10:00:00Z', ends_at: '2026-11-20T12:00:00Z',
  task: 'Front desk', zone: '', capacity: 4, available: 2, signup: null, mentor_card: null }
const signup = (over: object) => ({ ...envelope, state: 'approved', shift_id: 5, attendance: null, verified_minutes: null, member_id: 31, assignment_id: 8, ...over })

function show(signups: object[]) {
  request.mockImplementation(async (path: string) => path.includes('/shifts/5/') ? { ...shift, signups }
    : { count: 1, next: null, previous: null, results: [shift] })
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><VolunteerManager scope={scope} /></QueryClientProvider></MemoryRouter>)
  fireEvent.click(screen.getByRole('tab', { name: 'Shifts and hours' }))
}

beforeEach(() => { request.mockReset() })

describe('VolunteerManager shift signups (EV-30)', () => {
  it('names the volunteer instead of showing only ids', async () => {
    show([signup({ id: 3, member_name: 'Asha Rao' })])
    fireEvent.click(await screen.findByRole('button', { name: 'View signups and hours' }))
    expect(await screen.findByRole('heading', { name: 'Asha Rao · Application 8' })).toBeTruthy()
  })

  it('falls back to the member id when the server sends no name', async () => {
    show([signup({ id: 4 })])
    fireEvent.click(await screen.findByRole('button', { name: 'View signups and hours' }))
    expect(await screen.findByRole('heading', { name: 'Member 31 · Application 8' })).toBeTruthy()
  })
})

describe('VolunteerManager application queues (DEEP-UX-2)', () => {
  const role = (over: object) => ({ ...envelope, role: 'volunteer', posting_id: 1, state: 'applied', submitted_at: null, decision: null,
    grant: null, save_intent: null, ...over })
  it('opens on the To approve queue, counts each queue and names the applicant', async () => {
    request.mockResolvedValue({ count: 1, next: null, previous: null, results: [role({ id: 7, member_name: 'Asha Rao' })],
      state_counts: { draft: 3, proposed: 1, applied: 1, approved: 4, declined: 0, withdrawn: 0, revoked: 1, completed: 0 } })
    render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><VolunteerManager scope={scope} /></QueryClientProvider></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Asha Rao · Volunteer' })).toBeTruthy()
    expect(request.mock.calls[0][0]).toContain('/roles/?page=1&state=applied%2Cproposed')
    expect(screen.getByRole('radio', { name: 'To approve (2)' })).toBeTruthy()
    expect(screen.getByRole('radio', { name: 'Declined or ended (1)' })).toBeTruthy()
    expect(screen.getByRole('radio', { name: 'All (7)' })).toBeTruthy()
    fireEvent.click(screen.getByRole('radio', { name: 'Approved (4)' }))
    await vi.waitFor(() => expect(request.mock.calls.at(-1)?.[0]).toContain('state=approved'))
  })
})
