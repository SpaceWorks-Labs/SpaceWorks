import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import fixtures from '../hackathonGallery/domain-fixtures.test.json'
import { PublicProgrammePage } from './PublicProgrammePage'
import { i18n } from '@lingui/core'
import { generateMessageId } from '@lingui/message-utils/generateMessageId'

const { tenantPublicRequest, tenantPublicRequestBlobWithHeaders } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn(), tenantPublicRequestBlobWithHeaders: vi.fn() }))
vi.mock('../../../lib/api', async () => ({ ...await vi.importActual<typeof import('../../../lib/api')>('../../../lib/api'),
  tenantPublicRequest, tenantPublicRequestBlobWithHeaders,
  bootstrapTenant: async () => ({ makerspace: { id: 1, name: 'Forge Lab' }, branding: {}, theme: {}, modules: ['events'], features: ['events.project_gallery'] }) }))
vi.mock('../../../lib/tenant', () => ({
  useTenant: () => ({ mode: 'central', slug: 'forge' }),
  useOptionalTenant: () => ({ mode: 'central', slug: 'forge' }),
  useTenantPath: (slug: string) => (part = '') => `/m/${slug}${part ? `/${part}` : ''}`,
}))

const entry = fixtures.gallery_entry
function show(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/m/:slug/events/:publicToken/gallery" element={<PublicProgrammePage />} />
    <Route path="/m/:slug/events/:publicToken/gallery/:entryPublicId" element={<PublicProgrammePage />} />
    <Route path="/m/:slug/events/:publicToken/results" element={<PublicProgrammePage results />} />
  </Routes></MemoryRouter></QueryClientProvider>)
}
beforeEach(() => { tenantPublicRequest.mockReset(); tenantPublicRequestBlobWithHeaders.mockReset() })
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('public project gallery (DY-03)', () => {
  it('renders inside the public layout with the tenant header, not the member shell', async () => {
    tenantPublicRequest.mockImplementation(async (_slug: string, path: string) => path.includes('/gallery/')
      ? { count: 1, next: null, previous: null, results: [entry] } : { title: 'Build Weekend' })
    show('/m/forge/events/tok/gallery')
    // screens-05 F8: the page says which event it is, in the heading and in the breadcrumb.
    expect(await screen.findByRole('heading', { level: 1, name: 'Build Weekend projects' })).toBeVisible()
    expect(within(screen.getByRole('navigation', { name: 'Breadcrumb' })).getByRole('link', { name: 'Build Weekend' })).toHaveAttribute('href', '/m/forge/events/tok')
    expect(await screen.findByText(entry.title)).toBeVisible()
    // Public chrome: the makerspace's public navigation, a sign-in link and the public footer.
    expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/m/forge/member')
    expect(screen.getByRole('navigation', { name: 'Footer' })).toBeInTheDocument()
    const crumbs = screen.getByRole('navigation', { name: 'Breadcrumb' })
    expect(within(crumbs).getByRole('link', { name: 'All events' })).toHaveAttribute('href', '/m/forge/events')
    // No member-shell surfaces leak onto a public page.
    expect(screen.queryByRole('button', { name: /Space Works/ })).toBeNull()
    expect(screen.getAllByRole('main')).toHaveLength(1)
    expect(tenantPublicRequest).toHaveBeenCalledWith('forge', '/public/event-programmes/tok/gallery/?page=1', { cache: 'no-store' })
  })

  it('downloads through the live consent route and saves the server filename', async () => {
    tenantPublicRequest.mockResolvedValue(entry)
    tenantPublicRequestBlobWithHeaders.mockResolvedValue({ blob: new Blob(['x']),
      headers: new Headers({ 'Content-Disposition': "attachment; filename=download; filename*=UTF-8''chassis%20v2.stl" }),
    })
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL = () => 'blob:x'
      static revokeObjectURL = vi.fn()
    })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    show(`/m/forge/events/tok/gallery/${entry.public_id}`)
    const download = await screen.findByRole('button', { name: /Download/ })
    fireEvent.click(download)
    await waitFor(() => expect(click.mock.contexts[0]).toHaveProperty('download', 'chassis v2.stl'))
    expect(tenantPublicRequestBlobWithHeaders).toHaveBeenCalledExactlyOnceWith('forge', `/public/event-programmes/tok/gallery/assets/${entry.assets[0].public_id}/`)
    for (const image of document.querySelectorAll('img[src]')) expect(image).toHaveAttribute('referrerpolicy', 'no-referrer')
  })

  it('puts results in the same public layout', async () => {
    tenantPublicRequest.mockResolvedValue({ event_id: 4, version: 1, published_at: '2026-10-01T10:00:00Z', awards: [] })
    show('/m/forge/events/tok/results')
    expect(await screen.findByText('No public awards')).toBeVisible()
    expect(screen.getByRole('link', { name: 'Sign in' })).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Breadcrumb' })).getByText('Results')).toBeInTheDocument()
  })
})

// line-web-02-r4 F1, screens-05 F8: with no event name the heading is a translated "Projects", never "Event projects".
it('translates the heading of a gallery whose event cannot be named', async () => {
  const locale = i18n.locale
  try {
    i18n.loadAndActivate({ locale: 'de', messages: { [generateMessageId('Projects')]: 'Projekte' } })
    tenantPublicRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [entry] })
    show('/m/forge/events/tok/gallery')
    expect(await screen.findByRole('heading', { level: 1, name: 'Projekte' })).toBeVisible()
  } finally { i18n.activate(locale) }
})

it('offers another try when the event name could not be loaded, and still shows the projects', async () => {
  let down = true
  tenantPublicRequest.mockImplementation(async (_slug: string, path: string) => {
    if (path.includes('/gallery/')) return { count: 1, next: null, previous: null, results: [entry] }
    if (down) throw new Error('offline')
    return { title: 'Build Weekend' }
  })
  show('/m/forge/events/tok/gallery')
  expect(await screen.findByText(/Couldn't load the name of this event/)).toBeVisible()
  expect(await screen.findByText(entry.title)).toBeVisible()
  down = false
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Build Weekend projects' })).toBeVisible()
})
