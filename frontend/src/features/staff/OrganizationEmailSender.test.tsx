import { StructuredApiError } from '../../lib/api/errors';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { OrganizationEmailSender } from './OrganizationEmailSender';
import { staffRequest } from '../../lib/api';

vi.mock('../../lib/api', async original => ({ ...await original<typeof import('../../lib/api')>(), staffRequest: vi.fn() }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const mount = (qc = client()) => render(<QueryClientProvider client={qc}><OrganizationEmailSender organizationId={12} /></QueryClientProvider>);
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

describe('OrganizationEmailSender (OR-11)', () => {
  it('renders nothing until the sender loads, and nothing when the load fails', async () => {
    vi.mocked(staffRequest).mockImplementation(async () => { throw new StructuredApiError(403, { detail: 'forbidden' }); });
    const qc = client();
    const { container } = mount(qc);
    await waitFor(() => expect(qc.getQueryState(['organization-email-sender', 12])?.status).toBe('error'));
    expect(staffRequest).toHaveBeenCalledWith('/admin/organizations/12/email-sender/');
    expect(container.textContent).toBe('');
  });

  it('prefills the saved sender and PUTs only the edited name', async () => {
    vi.mocked(staffRequest).mockImplementation(async (_p: string, o?: RequestInit) =>
      (o?.method === 'PUT' ? { sender_name: 'Robotics Club', reply_to: 'club@example.org', ...JSON.parse(String(o.body)), updated_at: 'now' } : { sender_name: 'Robotics Club', reply_to: 'club@example.org', updated_at: null }) as never);
    mount();
    const name = await screen.findByLabelText('Sender name') as HTMLInputElement;
    expect(name.value).toBe('Robotics Club');
    expect((screen.getByLabelText('Reply-to email') as HTMLInputElement).value).toBe('club@example.org');
    fireEvent.change(name, { target: { value: 'Robo Team' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save sender' }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith('/admin/organizations/12/email-sender/',
      { method: 'PUT', body: JSON.stringify({ sender_name: 'Robo Team' }) }));
    expect(await screen.findByText('Sender saved.')).toBeTruthy();
  });

  it('shows the server error and no success note when the save is refused', async () => {
    vi.mocked(staffRequest).mockImplementation(async (_p: string, o?: RequestInit) => {
      if (o?.method === 'PUT') throw new Error('Co-host senders are off for this space.');
      return { sender_name: '', reply_to: '', updated_at: null } as never;
    });
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Save sender' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Co-host senders are off');
    expect(screen.queryByText('Sender saved.')).toBeNull();
  });
});

it('offers Retry on an outage, and drops the saved note on the next edit (screens-01b F22 F24)', async () => {
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(500, { detail: 'down' }));
  mount();
  const retry = await screen.findByRole('button', { name: /Retry|Try again/ });
  vi.mocked(staffRequest).mockImplementation(async (_p: string, o?: RequestInit) =>
    (o?.method === 'PUT' ? { ...JSON.parse(String(o.body)), updated_at: 'now' } : { sender_name: 'Club', reply_to: '', updated_at: null }) as never);
  fireEvent.click(retry);
  fireEvent.click(await screen.findByRole('button', { name: 'Save sender' }));
  expect(await screen.findByText('Sender saved.')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Sender name'), { target: { value: 'New' } });
  expect(screen.queryByText('Sender saved.')).toBeNull();
});
