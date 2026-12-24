import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { StructuredApiError } from '../../../lib/api/errors';
import { SponsorConsole } from './SponsorConsole';

const request = vi.fn();
vi.mock('../../../lib/api', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../lib/api')>()),
  staffRequest: (...args: unknown[]) => request(...args),
}));

const scope = { makerspaceId: 1, eventId: 2, actorId: 3, context: 'person' };
const project = {
  snapshot_id: 77, title: 'Solar kettle', description: 'Boils water with sun.', track_ids: [5], asset_ids: [11],
  resumes: [{ asset_id: 41, download_url: '/x' }], links: [{ kind: 'demo', url: 'https://demo.example' }],
};
const data = (extra = {}) => ({ count: 1, next: null, previous: null, results: [project],
  prizes: [{ id: 9, version: 4, name: 'Sponsor prize' }], ...extra });

function mount(props: Partial<Parameters<typeof SponsorConsole>[0]> = {}) {
  const download = vi.fn().mockResolvedValue(undefined);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <SponsorConsole scope={scope} sponsorId={6} sponsorName="Acme" renderProjectFiles={(id, ids) => <span>files {id}:{ids.join(',')}</span>}
      downloadResume={download} {...props} /></QueryClientProvider>);
  return { download };
}

beforeEach(() => { request.mockReset(); });

describe('SponsorConsole (EP-25)', () => {
  it('shows a loading state, then only the sponsor-scoped projects with consented résumés', async () => {
    const sponsorPath = '/admin/events/2/sponsors/6/submissions/?page=1';
    const noConsent = { ...project, snapshot_id: 78, title: 'Soil monitor', resumes: [], links: [] };
    const otherTrack = { ...project, snapshot_id: 79, title: 'Other track project', track_ids: [8] };
    request.mockImplementation(async (path: string) => path === sponsorPath
      ? data({ count: 2, results: [project, noConsent] })
      : data({ results: [otherTrack] }));
    const { download } = mount();
    expect(screen.getByRole('status', { name: 'Loading content' })).toBeVisible();
    const consented = (await screen.findByRole('heading', { name: 'Solar kettle' })).closest('article')!;
    const privateResume = screen.getByRole('heading', { name: 'Soil monitor' }).closest('article')!;
    expect(request.mock.calls).toEqual([[sponsorPath]]);
    expect(screen.queryByRole('heading', { name: 'Other track project' })).not.toBeInTheDocument();
    expect(within(consented).getByText('files 77:11')).toBeVisible();
    expect(within(privateResume).queryByRole('button', { name: /Download.*résumé/ })).not.toBeInTheDocument();
    fireEvent.click(within(consented).getByRole('button', { name: 'Download recruiting résumé' }));
    expect(download).toHaveBeenCalledExactlyOnceWith(41);
    expect(within(consented).getByRole('link', { name: /Demo/ })).toHaveAttribute('rel', 'noopener noreferrer');
    await waitFor(() => expect(within(consented).getByRole('button', { name: 'Download recruiting résumé' })).toBeEnabled());
  });

  it('shows an error with retry when the sponsor list cannot load', async () => {
    request.mockRejectedValueOnce(new Error('Sponsor tracks unavailable.')).mockResolvedValueOnce(data());
    mount();
    expect(await screen.findByText(/Sponsor tracks unavailable/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /retry|try again/i }));
    expect(await screen.findByText('Solar kettle')).toBeTruthy();
  });

  it('hides sponsor data when track access is refused', async () => {
    const error = new StructuredApiError(404, { code: 'not_found', detail: 'Not found.' });
    request.mockRejectedValue(error);
    const { download } = mount({ sponsorId: 7 });
    expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
    expect(request).toHaveBeenCalledExactlyOnceWith('/admin/events/2/sponsors/7/submissions/?page=1');
    await expect(request.mock.results[0].value).rejects.toMatchObject({ status: 404, code: 'not_found' });
    expect(screen.queryByRole('article')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Download|Retry/ })).not.toBeInTheDocument();
    expect(download).not.toHaveBeenCalled();
  });

  it('keeps Propose disabled until a prize is chosen, then proposes with that prize version and snapshot', async () => {
    request.mockResolvedValue(data());
    mount();
    const propose = await screen.findByRole('button', { name: 'Propose this project for your prize' });
    expect(propose).toBeDisabled();
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '9' } });
    expect(propose).toBeEnabled();
    fireEvent.click(propose);
    expect(request.mock.calls.some(c => String(c[0]).endsWith('/propose/'))).toBe(false);
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Propose winner' }));
    await waitFor(() => expect(request.mock.calls.some(c => String(c[0]).endsWith('/sponsors/6/prizes/9/propose/'))).toBe(true));
    const call = request.mock.calls.find(c => String(c[0]).endsWith('/propose/'))!;
    expect(call[1].method).toBe('POST');
    const body = JSON.parse(call[1].body);
    expect(body).toMatchObject({ snapshot_id: 77, expected_version: 4 });
    expect(call[1].headers['Idempotency-Key']).toBe(body.operation_id);
  });

  it('surfaces a failed résumé download without crashing the list', async () => {
    request.mockResolvedValue(data());
    const download = vi.fn().mockRejectedValue(new Error('Consent withdrawn.'));
    mount({ downloadResume: download });
    fireEvent.click(await screen.findByRole('button', { name: /Download recruiting résumé/ }));
    await waitFor(() => expect(download).toHaveBeenCalledWith(41));
    expect(await screen.findByText(/Consent withdrawn/)).toBeTruthy();
    expect(screen.getByText('Solar kettle')).toBeTruthy();
  });
});
