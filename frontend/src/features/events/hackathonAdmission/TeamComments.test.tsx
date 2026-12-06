import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { TeamComments } from './TeamComments';
import type { Page, Team } from './types';

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('../../../lib/api', async original => ({
  ...(await original<typeof import('../../../lib/api')>()), memberRequest: request,
}));

it('shows a loader until the team conversation resolves to an empty page', async () => {
  let resolveComments!: (page: Page<never>) => void;
  request.mockReturnValue(new Promise<Page<never>>(resolve => { resolveComments = resolve; }));
  const client = new QueryClient();
  const team = { id: 4, version: 7 } as Team;
  render(<QueryClientProvider client={client}>
    <TeamComments base="/api/v1/member/makerspaces/9/events/42" team={team} pending={false} onSend={vi.fn()} />
  </QueryClientProvider>);

  expect(screen.getByRole('status', { name: 'Loading comments…' })).toBeInTheDocument();
  expect(screen.queryByText('No messages yet')).not.toBeInTheDocument();
  resolveComments({ count: 0, results: [], next: null, previous: null });
  expect(await screen.findByText('No messages yet')).toBeVisible();
  expect(screen.queryByRole('status', { name: 'Loading comments…' })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledWith('/member/makerspaces/9/events/42/teams/4/comments/?page=1');
});
