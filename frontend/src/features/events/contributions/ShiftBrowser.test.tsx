import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ShiftBrowser } from './ShiftBrowser';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('../../../lib/api', async original => ({
  ...(await original<typeof import('../../../lib/api')>()), memberRequest: request,
}));

it('labels a waitlisted signup and explains why an unassigned member cannot apply to another shift', async () => {
  const shift = {
    id: 7, posting_id: 4, task: 'Welcome guests', available: 0,
    starts_at: '2026-12-03T09:00:00Z', ends_at: '2026-12-03T10:00:00Z',
    signup: { state: 'waitlisted' },
  };
  request.mockResolvedValue({
    count: 2, next: null, previous: null,
    results: [shift, { ...shift, id: 8, task: 'Prepare materials', signup: null, available: 1 }],
  });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <ShiftBrowser scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} assignments={[]} />
  </QueryClientProvider>);

  expect(await screen.findByText('Your signup: Waitlisted')).toBeVisible();
  expect(request).toHaveBeenCalledWith('/member/makerspaces/9/events/42/shifts/?page=1');
  expect(screen.getByText('1 place available')).toBeVisible();
  const apply = screen.getByRole('button', { name: 'Apply to shift' });
  expect(apply).toHaveAttribute('aria-disabled', 'true');
  expect(apply).toHaveAccessibleDescription('Apply to this volunteer role first.');
});
