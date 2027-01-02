import { formatTime } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { t, ph } from "@lingui/core/macro";
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { DetailLayout } from '../../../components/layouts'
import { ActionControl, Card, Field, StatusPill, Pagination } from '../../../components/ui'
import type { EventScope, HelpComment, HelpRequest, Page } from './types'
import { basePath, errorText, programmeKey, requestFor, useProgrammeCommand, useProgrammeDetail, useVisible, type Surface } from './api'
import { helpActionLabel, helpStateLabel } from "./labels"
import { LogoLoader } from '../../../components/LogoLoader'
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedWork } from '../../../lib/unsavedWork'

export function HelpDetail({ scope, helpId, surface = 'member', onClose }: {
  scope: EventScope; helpId: number; surface?: Surface; onClose: () => void
}) {
  const path = `/help/${helpId}/`
  const query = useProgrammeDetail<HelpRequest>(scope, surface, path, true, true)
  const [page, setPage] = useState(1)
  const visible = useVisible();
  const comments = useQuery({ queryKey: [...programmeKey(scope, surface), path, 'comments', page],
    queryFn: () => requestFor(surface)<Page<HelpComment>>(`${basePath(scope, surface)}${path}comments/?page=${page}`),
    enabled: Boolean(query.data), retry: false, gcTime: 0,
    refetchInterval: current => visible ? Math.min(120_000, 30_000 * 2 ** current.state.fetchFailureCount) : false,
    refetchIntervalInBackground: false })
  useStepBackPage(comments, page, setPage)
  const [body, setBody] = useState('')
  const [notes, setNotes] = useState({ resolve: '', reopen: '' })
  const command = useProgrammeCommand(scope, surface)
  const row = query.data
  // A note counts while its field is on screen: another state of the request takes the field away.
  useUnsavedWork(body !== '' || (['resolve', 'reopen'] as const).some(action => notes[action] !== '' && Boolean(row?.allowed_actions.includes(action))))
  const perform = (action: string) => {
    if (!row) return
    const fields = action === 'resolve' ? { resolution_note: notes.resolve.trim() } : action === 'reopen' ? { reason: notes.reopen.trim() }
      : action === 'renew' ? { claim_uuid: row.claim_uuid, claim_generation: row.claim_generation } : {}
    command.mutate({ path: `${path}${action}/`, version: row.version, fields },
      { onSuccess: () => {
        if (action === 'resolve' || action === 'reopen') setNotes({ resolve: '', reopen: '' })
        if (['release', 'resolve'].includes(action) && surface === 'admin') onClose()
      } })
  }
  return <DetailLayout title={row?.category ?? t`Help request`} back={{ label: t`Back to queue`, onClick: onClose }}
    status={row ? <StatusPill label={helpStateLabel(row.state)} tone={row.state === 'resolved' ? 'success' : 'neutral'} /> : undefined}
    state={query.isPending ? { status: 'loading' } : query.isError ? { status: 'error', error: errorText(query.error), onRetry: isRetryable(query.error) ? () => { void query.refetch() } : undefined } : { status: 'ready' }}
    main={<div className="grid gap-4"><Card><p className="whitespace-pre-wrap break-words">{row?.summary}</p>
      <p className="mt-3 text-sm text-muted">{row?.zone?.table ? t`${ph({ alias: row?.team_alias ?? "" })} · Table ${ph({ table: row.zone.table })}` : row?.team_alias}</p>
      {/* line-web-02-r4 F2/F3: the event's zone, in a status node that exists before its text. */}
      <p role="status" className={row?.claim_expires_at ? "mt-3 text-sm text-muted" : "sr-only"}>{row?.claim_expires_at
        ? t`Claim expires ${ph({ time: formatTime(row.claim_expires_at, { timeStyle: "short", timeZone: row.timezone_name }) })}` : ""}</p>
      {row?.organizer_contact_action ? <p className="mt-3 whitespace-pre-wrap text-sm">{row.organizer_contact_action}</p> : null}</Card>
      {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
      {(['resolve', 'reopen'] as const).filter(action => row?.allowed_actions.includes(action)).map(action =>
        <Field key={action} label={action === 'resolve' ? t`Resolution note` : t`Reason for reopening`}>
          <textarea className="desk-input min-h-24" maxLength={2000} value={notes[action]} disabled={command.isPending}
            onChange={event => setNotes({ ...notes, [action]: event.target.value })} /></Field>)}
      <div className="flex flex-wrap gap-2">{['release', 'resolve', 'reopen', 'cancel', 'renew'].filter(action => row?.allowed_actions.includes(action)).map(action =>
        <ActionControl key={action} action={{ label: helpActionLabel(action),
          pending: command.isPending, disabled: (action === 'resolve' || action === 'reopen') && !notes[action].trim(),
          disabledReason: (action === 'resolve' || action === 'reopen') && !notes[action].trim() ? t`Add a short note first.` : undefined,
          confirm: action === 'cancel' ? { title: t`Cancel this help request?`, message: t`A claimed mentor will be released. Your team stays together.` } : undefined,
          onClick: () => perform(action) }} />)}</div>
      <section aria-label={t`Comments`} className="grid gap-3"><h2 className="title-section">{t`Conversation`}</h2>
        {comments.isPending ? <LogoLoader label={t`Loading comments…`} size={48} className="min-h-16 py-3" /> : null}
        {comments.error ? <p role="alert" className="text-danger">{errorText(comments.error)}</p> : null}
        {comments.isSuccess && !comments.data.results.length ? <p className="text-sm text-muted">{t`No messages yet`}</p> : null}
        {comments.isSuccess && comments.data.results.map(item => <Card key={item.id}><p className="mb-2 text-xs text-muted">{item.origin === 'team' ? t`Team` : t`Mentor`} · {formatEventDateTime(item.created_at, row?.timezone_name)}</p><p className="whitespace-pre-wrap break-words">{item.body}</p></Card>)}
        <Pagination page={page} totalPages={Math.ceil((comments.data?.count ?? 0) / 24)} onChange={setPage} />
        {row?.allowed_actions.includes('comment') ? <form className="grid gap-3" onSubmit={event => {
          event.preventDefault()
          command.mutate({ path: `${path}comments/`, version: row.version, fields: { body } }, { onSuccess: () => setBody('') })
        }}><Field label={t`Add a comment`}><textarea className="desk-input min-h-24" maxLength={2000} required value={body} onChange={event => setBody(event.target.value)} /></Field>
          <button className="desk-button min-h-11 justify-self-start" type="submit" disabled={command.isPending}>{t`Send comment`}</button></form> : null}
      </section></div>} />
}
