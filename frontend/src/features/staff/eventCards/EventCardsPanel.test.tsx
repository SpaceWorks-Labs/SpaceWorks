import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, expect, it, vi } from 'vitest'

const { request, blob } = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }))
vi.mock('../../../lib/api', async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, staffRequestBlob: blob }))
vi.mock('./EventCardApproval', () => ({ EventCardApproval: () => null }))
vi.mock('./EventCardExtras', () => ({ EventCardExtras: () => null }))
vi.mock('../../../components/card-designer/CardDesigner', async () => {
  const { usePublishDesign } = await import('../../../components/card-designer/designerApi')
  return { CardDesigner: ({ designId }: { designId: number }) => {
    const publish = usePublishDesign(designId)
    return <button type="button" onClick={() => publish.mutate({})}>Publish in the designer</button>
  } }
})

import { EventCardsPanel } from './EventCardsPanel'
import { StructuredApiError } from '../../../lib/api/errors'

beforeEach(() => { vi.clearAllMocks() })

it('enables issuance after publishing through the canonical design mutation even when pair data is stale', async () => {
  let published = false
  const draft = { id: 42, published_at: null, can_edit: true }
  request.mockImplementation(async (path: string) => {
    if (path === '/admin/events/7/card-designs') return { event_card: draft }
    if (path === '/admin/card-designs/42/publish') { published = true; return { ...draft, published_at: '2026-11-07T00:00:00Z' } }
    if (path === '/admin/card-designs/42') return { ...draft, published_at: published ? '2026-11-07T00:00:00Z' : null }
    if (path === '/admin/events/7/id-cards' || path === '/admin/events/7/card-jobs') return []
    throw new Error(`Unexpected private card test path: ${path}`)
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><EventCardsPanel eventId={7} eventStatus="published" features={['events.id_cards']} /></QueryClientProvider>)
  const issue = await screen.findByRole('button', { name: 'Issue cards now' })
  expect(issue).toBeDisabled()
  fireEvent.click(screen.getByRole('radio', { name: 'Card design' }))
  fireEvent.click(screen.getByRole('button', { name: 'Publish in the designer' }))
  await waitFor(() => expect(client.getQueryData<{ published_at: string | null }>(['card-design', 42])?.published_at).toBeTruthy())
  expect(client.getQueryData<{ event_card: typeof draft }>(['event-card-designs', 7])?.event_card.published_at).toBeNull()
  fireEvent.click(screen.getByRole('radio', { name: 'ID cards' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Issue cards now' })).toBeEnabled())
  expect(screen.queryByText('Publish the card design to start issuing cards.')).toBeNull()
})

const card = { id: 5, printed_name: 'Asha', role: 'attendee', status: 'active', photo_set: false }
const stubEventApi = () => request.mockImplementation(async (path: string) => {
  if (path === '/admin/events/7/card-designs') return { event_card: { id: 42, published_at: '2026-11-07T00:00:00Z', can_edit: true } }
  if (path === '/admin/card-designs/42') return { id: 42, published_at: '2026-11-07T00:00:00Z', can_edit: true }
  if (path === '/admin/events/7/id-cards') return [card]
  if (path === '/admin/events/7/card-jobs') return []
  throw new Error(`Unexpected private card test path: ${path}`)
})
const showPanel = (props: { makerspaceId?: number; eventStatus?: string }) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventCardsPanel eventId={7} eventStatus="published" features={['events.id_cards']} {...props} /></QueryClientProvider>)

it('reports a failed ID card list and recovers without an empty-state message', async () => {
  const fallback = stubEventApi().getMockImplementation()!
  const outage = new StructuredApiError(503, { detail: 'Card service unavailable', code: 'storage_unavailable' })
  let unavailable = true
  request.mockImplementation(async (path: string) => {
    if (path === '/admin/events/7/id-cards' && unavailable) throw outage
    return fallback(path)
  })
  showPanel({})
  expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't load event cards. Try again.")
  expect(screen.queryByText('No cards yet.')).toBeNull()
  unavailable = false
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('Asha')).toBeVisible()
})

it('offers the bulk photo upload for this event once cards exist and the space is known', async () => {
  stubEventApi()
  showPanel({ makerspaceId: 3 })
  fireEvent.click(await screen.findByRole('button', { name: 'Upload many photos' }))
  expect(await screen.findByRole('checkbox', { name: /agreed to them being stored privately/ })).toBeVisible()
})

it('hides the bulk photo upload without a space id', async () => {
  stubEventApi()
  showPanel({})
  await screen.findByRole('button', { name: 'Issue cards now' })
  expect(screen.queryByRole('button', { name: 'Upload many photos' })).toBeNull()
})

it.each(['draft', 'cancelled'])('prevents issuance and new print jobs for a %s event with a published design', async (eventStatus) => {
  stubEventApi()
  showPanel({ eventStatus })
  expect(await screen.findByText('Asha')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Issue cards now' })).toBeDisabled()
  expect(screen.getByRole('button', { name: /^All cards \(PDF\)/ })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'All cards (ZIP)' })).toBeDisabled()
})

it('gives a revoked card back only through Reissue (decision 2197)', async () => {
  const fallback = stubEventApi().getMockImplementation()!
  request.mockImplementation(async (path: string) => {
    if (path === '/admin/events/7/id-cards') return [{ ...card, status: 'revoked', registration: 9 }]
    if (path === '/admin/event-id-cards/5/reissue') return { ...card, id: 6 }
    return fallback(path)
  })
  showPanel({})
  fireEvent.click(await screen.findByRole('button', { name: 'Reissue card for Asha' }))
  await waitFor(() => expect(request).toHaveBeenCalledWith('/admin/event-id-cards/5/reissue', { method: 'POST' }))
})

it('says when a card download fails, and names every role in words (screens-03 F27, F29)', async () => {
  stubEventApi()
  blob.mockRejectedValue(new Error('The card file is not ready.'))
  showPanel({})
  expect(await screen.findByRole('option', { name: 'Attendees' })).toBeInTheDocument()
  expect(screen.getByRole('option', { name: 'Judges' })).toBeInTheDocument()
  expect(screen.queryByRole('option', { name: 'Crews' })).toBeNull()
  fireEvent.click(await screen.findByRole('button', { name: 'Actions for Asha' }))
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Download PDF' }))
  expect(await screen.findByText('The card file is not ready.')).toBeVisible()
})
