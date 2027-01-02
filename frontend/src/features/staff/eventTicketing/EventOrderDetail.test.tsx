import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, expect, it, vi } from 'vitest'

const { request } = vi.hoisted(() => ({ request: vi.fn() }))
vi.mock('../../../lib/api', async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }))

import { EventOrderDetail } from './EventOrderDetail'
import { EventOrdersList } from './EventOrdersList'

const order = {
  id: 31, kind: 'tickets', status: 'paid', event: 7, series: null, event_title: 'Robot night', currency: 'usd',
  subtotal: '20.00', discount_total: '0', fee_total: '1.50', total: '21.50', created_at: '2026-11-01T10:00:00Z',
  paid_at: '2026-11-01T10:05:00Z', checkout_url: '', payment_status: 'succeeded', payment_disputed: false, hold_expires_at: null,
  buyer: 5, buyer_name: 'Ada Buyer',
  lines: [{ id: 1, kind: 'ticket', label: 'General', quantity: 2, unit_amount: '10.00', line_total: '20.00' }],
  seats: [{ id: 9, event_id: 7, ticket_type_id: 1, status: 'unclaimed', attendee_email: 'guest@example.com', registration_id: null, invited_at: null, claimed_at: null }],
}

beforeEach(() => {
  request.mockReset()
  request.mockImplementation(async (path: string) => {
    if (path === '/admin/events/7/orders/?page=1') return { count: 1, next: null, previous: null, results: [order] }
    if (path === '/admin/event-orders/31/') return order
    throw new Error(`Unexpected path ${path}`)
  })
})

it('opens one order with its lines, fees and places from the order detail endpoint', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><EventOrdersList eventId={7} /></QueryClientProvider>)
  fireEvent.click(await screen.findByRole('button', { name: 'View order #31' }))
  expect(await screen.findByRole('dialog', { name: 'Order #31' })).toBeInTheDocument()
  expect(request).toHaveBeenCalledWith('/admin/event-orders/31/')
  expect(await screen.findByText('2 × General')).toBeInTheDocument()
  expect(screen.getByText('Fees')).toBeInTheDocument()
  expect(screen.getByText('Not claimed yet')).toBeInTheDocument()
  expect(screen.getAllByText('guest@example.com').length).toBeGreaterThan(0)
})

const twoPlaces = { ...order, seats: [{ ...order.seats[0], seating_problem: 'contact_taken' },
  { ...order.seats[0], id: 10, status: 'claimed', attendee_email: 'here@example.com' }] }
const showDetail = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventOrderDetail orderId={31} onClose={() => {}} /></QueryClientProvider>)

// Decision 2265, round 2: the desk could only refund the whole order or cancel every ticket of it.
it('gives back only the empty place, after a confirmation', async () => {
  request.mockImplementation(async (path: string) => path.endsWith('/give-back/')
    ? { ...twoPlaces, seats: [{ ...twoPlaces.seats[0], status: 'void', seating_problem: '' }, twoPlaces.seats[1]] } : twoPlaces)
  showDetail()
  const buttons = await screen.findAllByRole('button', { name: /^Give this place back/ })
  expect(buttons).toHaveLength(1)
  fireEvent.click(buttons[0])
  const dialog = await screen.findByRole('dialog', { name: 'Give this place back?' })
  expect(within(dialog).getByText('guest@example.com')).toBeInTheDocument()
  expect(request).toHaveBeenCalledTimes(1)
  fireEvent.click(within(dialog).getByRole('button', { name: 'Give the place back' }))
  expect(await screen.findByText('Void')).toBeInTheDocument()
  expect(request).toHaveBeenCalledWith('/admin/event-orders/31/seats/9/give-back/', expect.objectContaining({ method: 'POST' }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Give this place back?' })).toBeNull())
  expect(screen.queryByRole('button', { name: /^Give this place back/ })).toBeNull()
})

it('says why a place could not be given back and offers nothing on an unpaid order', async () => {
  request.mockImplementation(async (path: string) => {
    if (path.endsWith('/give-back/')) throw new Error('Only a paid place that nobody has taken can be given back.')
    return twoPlaces
  })
  const { unmount } = showDetail()
  fireEvent.click(await screen.findByRole('button', { name: /^Give this place back/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Give the place back' }))
  expect(await within(await screen.findByRole('dialog', { name: 'Give this place back?' })).findByRole('alert')).toBeInTheDocument()
  unmount()
  request.mockImplementation(async () => ({ ...twoPlaces, status: 'pending' }))
  showDetail()
  expect(await screen.findByText('guest@example.com')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Give this place back/ })).toBeNull()
})

it('says why a taken place is still not confirmed', async () => {
  request.mockImplementation(async () => ({ ...twoPlaces, seats: [{ ...twoPlaces.seats[1], seating_problem: 'not_allowed' }] }))
  showDetail()
  expect(await screen.findByText(/The event does not admit this account/)).toBeInTheDocument()
})

// Round 3 F1: money returned for another place must not vanish silently from this one.
it.each([
  [{ owed: '10.00', returned: '0', unknown: '0' }, /A refund of \$10\.00 for this place goes to the refunds to decide/],
  [{ owed: '0', returned: '0', unknown: '10.00' }, /already returned without saying for which place.*refund the rest from the payment/],
  [{ owed: '6.00', returned: '4.00', unknown: '0' }, /The other \$6\.00 goes to the refunds/],
  [{ owed: '0', returned: '10.00', unknown: '0' }, /Nothing more is owed for it/],
])('says before the click what is still owed for the place (%o)', async (money, sentence) => {
  request.mockImplementation(async () => ({ ...twoPlaces, place_money: [{ seat_id: 9, price: '10.00', ...money }] }))
  showDetail()
  fireEvent.click(await screen.findByRole('button', { name: /^Give this place back/ }))
  expect(within(await screen.findByRole('dialog', { name: 'Give this place back?' })).getByText(sentence)).toBeInTheDocument()
})

it('tells the desk to decline a waiting registration whose money went back', async () => {
  request.mockImplementation(async () => ({ ...twoPlaces, seats: [{ ...order.seats[0], status: 'claimed', seating_problem: 'refunded' }] }))
  showDetail()
  expect(await screen.findByText(/decline the registration/)).toBeInTheDocument()
})
