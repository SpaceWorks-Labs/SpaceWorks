import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import { activatePseudoLocale, pseudo } from '../../../test/pseudoLocale'

const api = vi.hoisted(() => ({ getAccessToken: vi.fn(), refreshAccessToken: vi.fn(), publicV1Request: vi.fn(), memberRequest: vi.fn() }))
vi.mock('../../../lib/api', async original => ({ ...await original<typeof import('../../../lib/api')>(), ...api }))
vi.mock('../../members/MemberAuthPanel', () => ({ MemberAuthPanel: ({ eyebrow, context }: { eyebrow?: string; context?: React.ReactNode }) => <div><p>Programme member sign-in panel</p><p>{eyebrow}</p>{context}</div> }))
vi.mock('../../../components/photo-crop/PhotoPicker', () => ({ PhotoPicker: () => null }))
import { JoinPage } from './JoinPage'
import { StructuredApiError } from '../../../lib/api/errors'

const programme = { name: 'Synthetic programme', organization_name: 'Synthetic organization', description: '',
  photo_mode: 'none', registration_open: true, questions: [], requires_approval: true }
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/o/synthetic/ids/acceptance']}>
    <Routes><Route path="/o/:organizationSlug/ids/:programmeSlug" element={<JoinPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>)
}
beforeEach(() => { vi.clearAllMocks(); api.getAccessToken.mockReturnValue(null) })

it('restores the person cookie before the first personalized programme read on reload', async () => {
  let finish!: (value: boolean) => void
  api.refreshAccessToken.mockReturnValue(new Promise<boolean>(resolve => { finish = resolve }))
  api.publicV1Request.mockResolvedValue({ ...programme, state: 'approved' })
  show()
  expect(api.publicV1Request).not.toHaveBeenCalled()
  expect(screen.queryByText('Programme member sign-in panel')).toBeNull()
  await waitFor(() => expect(api.refreshAccessToken).toHaveBeenCalledWith('person'))
  await act(async () => { finish(true) })
  expect(await screen.findByRole('heading', { name: 'Approved — see your card' })).toBeVisible()
  expect(api.publicV1Request).toHaveBeenCalledWith('/public/organizations/synthetic/id-programmes/acceptance')
})

it('keeps the platform session separate and shows anonymous sign-in after a refused person refresh', async () => {
  api.getAccessToken.mockImplementation(context => context === 'platform' ? 'existing-platform-session' : null)
  api.refreshAccessToken.mockResolvedValue(false)
  api.publicV1Request.mockResolvedValue({ ...programme, state: 'signed_out' })
  show()
  expect(await screen.findByText('Programme member sign-in panel')).toBeVisible()
  expect(api.getAccessToken.mock.calls.every(([context]) => context === 'person')).toBe(true)
  expect(api.refreshAccessToken).toHaveBeenCalledExactlyOnceWith('person')
  expect(api.memberRequest).not.toHaveBeenCalled()
})

it('settles a failed refresh as anonymous instead of trapping the public programme loading', async () => {
  api.refreshAccessToken.mockRejectedValue(new Error('Unavailable refresh'))
  api.publicV1Request.mockResolvedValue({ ...programme, state: 'signed_out' })
  show()
  expect(await screen.findByText('Programme member sign-in panel')).toBeVisible()
})

it('uses an existing person session without refreshing another account context', async () => {
  api.getAccessToken.mockReturnValue('existing-person-session')
  api.publicV1Request.mockResolvedValue({ ...programme, state: 'waiting' })
  show()
  expect(await screen.findByRole('heading', { name: 'Waiting for approval' })).toBeVisible()
  expect(api.refreshAccessToken).not.toHaveBeenCalled()
})

it('translates application state copy after the locale is activated', async () => {
  const restore = activatePseudoLocale(['Waiting for approval']);
  try {
    api.getAccessToken.mockReturnValue('existing-person-session');
    api.publicV1Request.mockResolvedValue({ ...programme, state: 'waiting' });
    show();
    expect(await screen.findByRole('heading', { name: pseudo('Waiting for approval') })).toBeVisible();
  } finally { restore(); }
})

it('joins once when the same form is submitted twice in one render', async () => {
  api.getAccessToken.mockReturnValue('person-session');
  api.publicV1Request.mockResolvedValueOnce({ ...programme, state: 'open' })
    .mockResolvedValue({ ...programme, state: 'waiting' });
  api.memberRequest.mockImplementation(async (path: string) => path === '/auth/me' ? { email: 'asha@example.test' } : { state: 'waiting' });
  show();
  await screen.findByRole('button', { name: 'Ask to join' });
  const form = document.getElementById('programme-join-form')!;
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  expect(await screen.findByRole('heading', { name: 'Waiting for approval' })).toBeVisible();
  expect(api.memberRequest.mock.calls.filter(([path]) => String(path).endsWith('/join'))).toHaveLength(1);
});

it('drops a cached join form when the programme becomes unavailable during submission', async () => {
  const concealed = new StructuredApiError(404, { code: 'not_found' });
  api.getAccessToken.mockReturnValue('person-session');
  api.publicV1Request.mockResolvedValueOnce({ ...programme, state: 'open' }).mockRejectedValue(concealed);
  api.memberRequest.mockRejectedValue(concealed);
  show();
  fireEvent.click(await screen.findByRole('button', { name: 'Ask to join' }));
  expect(await screen.findByRole('heading', { name: "We can't find this programme" })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Ask to join' })).toBeNull();
});

it('tells a signed-out person whose programme it is before they sign in (screens-08 F8)', async () => {
  api.refreshAccessToken.mockResolvedValue(false);
  api.publicV1Request.mockResolvedValue({ ...programme, description: 'Cards for the robotics lab', state: 'signed_out' });
  show();
  expect(await screen.findByText('Synthetic organization')).toBeVisible();
  expect(screen.getByText('Synthetic programme')).toBeVisible();
  expect(screen.getByText('Cards for the robotics lab')).toBeVisible();
});

it('names the account and says why the request cannot be sent yet (screens-08 F8)', async () => {
  api.getAccessToken.mockReturnValue('person-session');
  api.publicV1Request.mockResolvedValue({ ...programme, state: 'open',
    questions: [{ key: 'year', label: 'Year', type: 'text', required: true }] });
  api.memberRequest.mockImplementation(async (path: string) => path === '/auth/me' ? { email: 'asha@example.test' } : { state: 'waiting' });
  show();
  expect(await screen.findByText('Signed in as asha@example.test')).toBeVisible();
  const ask = screen.getByRole('button', { name: 'Ask to join' });
  expect(ask).toHaveAttribute('aria-disabled', 'true');
  expect(ask).toHaveAccessibleDescription("Answer every question that isn't optional.");
  fireEvent.change(screen.getByLabelText('Year'), { target: { value: '2' } });
  fireEvent.click(ask);
  await waitFor(() => expect(api.memberRequest.mock.calls.filter(([path]) => String(path).endsWith('/join'))).toHaveLength(1));
});
