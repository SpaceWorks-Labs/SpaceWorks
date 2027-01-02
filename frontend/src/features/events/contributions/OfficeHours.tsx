import { formatTime } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from 'react'
import { ListLayout } from '../../../components/layouts'
import { ActionControl, Card } from '../../../components/ui'
import type { Booking, EventScope, Shift } from './types'
import { errorText, useProgrammeCommand, useProgrammeList } from './api'
import { officeHoursBookingStateLabel } from "./labels"
import { isRetryable } from "../../../lib/api/errors";

/** Team bookings at a hackathon; without `teamId` a drop-in attendee books for themself (#128 C-36, E2-f). */
export function OfficeHours({ scope, teamId }: { scope: EventScope; teamId?: number }) {
  const who = teamId ? 'team' : 'own'
  const [tab, setTab] = useState('slots')
  const [page, setPage] = useState(1)
  const slots = useProgrammeList<Shift>(scope, 'member', '/office-hours/', page, false, tab === 'slots')
  const bookings = useProgrammeList<Booking>(scope, 'member', '/office-hours/bookings/', page, false, tab === 'bookings')
  const query = tab === 'slots' ? slots : bookings
  const command = useProgrammeCommand(scope, 'member')
  return <ListLayout header={{ title: t`Mentor office hours`, subtitle: who === 'team'
      ? t`Book one place for your whole team. Any current team member can cancel it before the slot starts.`
      : t`Book a place with a mentor for yourself. You can cancel it before the slot starts.` }}
    tabs={[{ key: 'slots', label: t`Available slots` }, { key: 'bookings', label: who === 'team' ? t`Team bookings` : t`My bookings` }]} activeTab={tab}
    onTabChange={key => { setTab(key); setPage(1) }}
    state={query.isPending ? { status: 'loading' } : query.isError ? { status: 'error', error: errorText(query.error), onRetry: isRetryable(query.error) ? () => { void query.refetch() } : undefined } : { status: 'ready' }}
    isEmpty={!query.data?.results.length} empty={{ message: tab === 'slots' ? t`No office hours are open yet.` : who === 'team' ? t`Your team has no bookings.` : t`You have no bookings.` }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: 'rows', rows: <>{command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
      {tab === 'slots' ? slots.data?.results.map(row => <Card key={row.id}><div className="flex flex-wrap justify-between gap-4"><div>
        <h2 className="title-section">{row.task}</h2><p className="text-sm text-muted">{formatEventDateTime(row.starts_at, row.timezone_name)} – {formatTime(row.ends_at, { timeStyle: "short", timeZone: row.timezone_name })}</p>
        <p className="text-sm text-muted">{row.available === null ? t`Places available` : plural(ph({ available: row.available }), { one: '# place available', other: '# places available' })}</p></div>
        <ActionControl action={{ label: who === 'team' ? t`Book for our team` : t`Book a place`, pending: command.isPending, disabled: row.available === 0,
          disabledReason: row.available === 0 ? t`This slot is full.` : undefined,
          onClick: () => command.mutate({ path: `/office-hours/${row.id}/bookings/`, version: row.version, fields: teamId ? { team_id: teamId } : {} }) }} />
      </div></Card>) : bookings.data?.results.map(row => <Card key={row.id}><div className="flex flex-wrap justify-between gap-4"><div>
        <h2 className="title-section">{row.slot_task || t`Office hours`}</h2>
        {row.slot_starts_at && row.slot_ends_at ? <p className="text-sm text-muted">{formatEventDateTime(row.slot_starts_at, row.timezone_name)} – {formatTime(row.slot_ends_at, { timeStyle: "short", timeZone: row.timezone_name })}</p> : null}
        <p className="text-sm text-muted">{officeHoursBookingStateLabel(row.state)}</p></div>
        {row.allowed_actions.includes('cancel') ? <ActionControl action={{ label: who === 'team' ? t`Cancel team booking` : t`Cancel booking`, pending: command.isPending,
          confirm: { title: who === 'team' ? t`Cancel your team’s booking?` : t`Cancel your booking?`, message: t`The place will be available to others.` },
          onClick: () => command.mutate({ path: `/office-hours/bookings/${row.id}/cancel/`, version: row.version }) }} /> : null}
      </div></Card>)}
    </> }} />
}
