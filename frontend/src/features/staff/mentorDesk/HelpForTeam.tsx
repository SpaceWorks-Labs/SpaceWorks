import { t } from "@lingui/core/macro";
import { Card, ErrorBlock } from '../../../components/ui'
import { LogoLoader } from '../../../components/LogoLoader'
import { isRetryable, StructuredApiError } from '../../../lib/api/errors'
import { HelpComposer } from '../../events/contributions/HelpComposer'
import type { Aggregate, EventScope } from '../../events/contributions/types'
import { useWholeList } from './useWholeList'

/** A mentor asks for help on behalf of a team. The server lists the teams this mentor may help; nobody else sees the form. */
export function HelpForTeam({ scope, categories }: { scope: EventScope; categories: Array<{ key: string; label: string }> }) {
  const teams = useWholeList<Aggregate & { name: string }>(scope, '/help-teams/')
  const { error } = teams
  if (error instanceof StructuredApiError && error.status === 404) return null
  const offShift = error instanceof StructuredApiError && error.code === 'mentor_off_shift'
  if (teams.data?.length) return <HelpComposer scope={scope} surface="admin" teams={teams.data.map(row => ({ id: row.id, label: row.name }))} categories={categories} />
  return <Card><h2 className="title-section">{t`Raise help for a team`}</h2>
    {teams.isLoading ? <LogoLoader label={t`Loading teams…`} size={48} className="min-h-16 py-3" />
      : offShift ? <p className="mt-2 text-sm text-muted">{t`You can raise help for a team during your own mentoring hours.`}</p>
        : error ? <ErrorBlock error={error} onRetry={isRetryable(error) ? () => void teams.refetch() : undefined} />
          : <p className="mt-2 text-sm text-muted">{t`There is no team you can help. Your own team and teams you have a conflict with are left out.`}</p>}</Card>
}
