import { t } from "@lingui/core/macro";
import { BrandLoader } from '../../../components/delight'
import { ProgrammeMakerToggle } from './ProgrammeDelight'
import { useEffect, useState, type ReactNode } from 'react'
import { MutationCache, QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { reloadOnVersionConflict } from '../../../lib/queryClient'
import { AppShell } from '../../../components/shell'
import { CenteredCardLayout } from '../../../components/layouts'
import { CalendarDays, UserRound } from 'lucide-react'
import { getAccessToken, memberRequest, StructuredApiError } from '../../../lib/api'
import { signOut } from '../../auth/signOut'
import { onSessionCleared } from '../../../lib/api/sessionContext'
import { browserSessionIdentity } from '../../../lib/api/reauthentication'
import type { AuthUserPayload as User } from '../../../generated/api'
import { MemberAuthPanel } from '../../members/MemberAuthPanel'
import { clearUploadSessions } from '../hackathonSubmissions/upload'
import { isRetryable } from "../../../lib/api/errors";

/** Personal programme pages never depend on a membership list. */
export function ProgrammeAccess({ slug = '', children }: { slug?: string; children: (user: User) => ReactNode }) {
  const [generation, setGeneration] = useState(0)
  useEffect(() => onSessionCleared(context => {
    if (context === 'person') { clearUploadSessions(); setGeneration(value => value + 1) }
  }), [])
  const identity = `${generation}:${browserSessionIdentity(getAccessToken('person'))}`
  return <PrivateSession key={`${slug}:${identity}`} slug={slug} onAuthenticated={() => setGeneration(value => value + 1)}>{children}</PrivateSession>
}
function PrivateSession({ slug, children, onAuthenticated }: { slug: string; children: (user: User) => ReactNode; onAuthenticated: () => void }) {
  // Decision 1121: a version conflict reloads this private session's queries too (lib/queryClient.ts).
  const [client] = useState(() => { const next: QueryClient = new QueryClient({ mutationCache: new MutationCache({ onError: error => reloadOnVersionConflict(next)(error) }),
    defaultOptions: { queries: { retry: false, gcTime: 0, staleTime: 0 } } }); return next })
  useEffect(() => () => { void client.cancelQueries(); client.clear(); clearUploadSessions() }, [client])
  return <QueryClientProvider client={client}><AccountScreen slug={slug} onAuthenticated={onAuthenticated}>{children}</AccountScreen></QueryClientProvider>
}
function AccountScreen({ slug, children, onAuthenticated }: { slug: string; children: (user: User) => ReactNode; onAuthenticated: () => void }) {
  const account = useQuery({ queryKey: ['programme-account', window.location.host], queryFn: () => memberRequest<User>('/auth/me') })
  const denied = (account.error instanceof StructuredApiError && account.error.status === 401) || Boolean(account.data && account.data.kind !== 'person')
  const home = slug ? `/m/${encodeURIComponent(slug)}` : ''
  return <AppShell variant="member" compactNav="drawer" activeKey="programme" nav={[{ key: 'events', items: [
    { key: 'programme', label: t`Events`, href: `${home}/events`, icon: CalendarDays },
    { key: 'saved-details', label: t`Saved details`, href: `${home}/member/account/saved-details`, icon: UserRound },
  ] }]} user={{ menu: [{ label: t`Account`, href: `${home}/member/account` }], name: account.data?.display_name || account.data?.username || t`Your account`,
    onSignOut: () => { void signOut('person', { done: onAuthenticated }) } }}>
    <div className="mb-4 flex justify-end"><ProgrammeMakerToggle /></div>
    {denied ? <MemberAuthPanel makerspaceSlug={slug} onAuthenticated={onAuthenticated} /> : account.isPending
      ? <BrandLoader label={t`Opening your event programme`} />
      : account.error || !account.data ? <CenteredCardLayout standalone={false} title={t`Account unavailable`} body={account.error?.message || t`Sign in to continue.`}
        state={{ status: 'ready' }} primary={isRetryable(account.error) ? { label: t`Try again`, onClick: () => void account.refetch() } : { label: t`Back to events`, href: `${home}/events` }} />
        : children(account.data)}
  </AppShell>
}
