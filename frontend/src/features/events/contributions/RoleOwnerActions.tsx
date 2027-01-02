import { t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation } from '@tanstack/react-query'
import { ActionControl, Field, Modal } from '../../../components/ui'
import { basePath, errorText, requestFor, useProgrammeCommand } from './api'
import type { EventScope, RoleApplication } from './types'
import { useUnsavedWork } from '../../../lib/unsavedWork'

export function RoleOwnerActions({ scope, row, completionReady, onSaved }: { scope: EventScope; row: RoleApplication; completionReady: boolean; onSaved: (id: number) => void }) {
  const command = useProgrammeCommand(scope, 'member')
  const [action, setAction] = useState<'withdraw' | 'decline' | null>(null)
  const [reason, setReason] = useState('')
  useUnsavedWork(Boolean(action) && reason !== '')
  const consequence = useId()
  const start = (next: 'withdraw' | 'decline') => { command.reset(); setReason(''); setAction(next) }
  const close = () => { if (!command.isPending) setAction(null) }
  const submit = () => {
    if (!action || !reason.trim() || command.isPending) return
    const fields = action === 'withdraw' ? { reason_code: reason } : { reason: reason.trim() }
    command.mutate({ path: `/role-applications/${row.id}/${action}/`, version: row.version, fields },
      { onSuccess: value => { setAction(null); setReason(''); onSaved(value.id) } })
  }
  const archive = useMutation({ retry: false, mutationFn: async () => {
    const data = await requestFor('member')<unknown>(`${basePath(scope, 'member')}/role-applications/${row.id}/export/`)
    const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: 'application/json' }))
    try {
      const link = document.createElement('a'); link.href = url; link.download = `my-role-${row.id}.json`
      document.body.appendChild(link); link.click(); link.remove()
    } finally { window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
  } })
  return <div className="mt-4 grid gap-3"><div className="flex flex-wrap gap-2">
    {row.allowed_actions.includes('withdraw') ? <ActionControl action={{ label: t`Withdraw my application`, pending: command.isPending,
      onClick: () => start('withdraw') }} /> : null}
    {completionReady && row.allowed_actions.includes('decline') ? <ActionControl action={{ label: t`Decline role invitation`, pending: command.isPending,
      onClick: () => start('decline') }} /> : null}
    {completionReady ? <ActionControl action={{ label: t`Export my application and date sources`, pending: archive.isPending, onClick: () => archive.mutate() }} /> : null}
  </div>
    <Modal open={Boolean(action)} busy={command.isPending} onClose={close} describedBy={consequence}
      title={action === 'withdraw' ? t`Withdraw this application?` : t`Decline this role?`}
      footer={<div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" disabled={command.isPending} onClick={close}>{t`Cancel`}</button>
        <button type="button" className="desk-button-primary" disabled={!reason.trim() || command.isPending}
          onClick={submit}>{action === 'withdraw' ? t`Withdraw my application` : t`Decline role invitation`}</button>
      </div>}>
      <p id={consequence} className="mb-3 text-sm text-muted">{action === 'withdraw'
        ? t`Future duty permissions and bookings will end. Work history stays on record.`
        : t`The organisers will receive your reason. Ask them for a new invitation if you change your mind.`}</p>
      <Field label={t`Reason`}>{action === 'withdraw'
        ? <select className="desk-input" value={reason} required disabled={command.isPending}
            onChange={event => setReason(event.target.value)}>
          <option value="">{t`Choose your reason`}</option><option value="availability_changed">{t`My availability changed`}</option>
          <option value="plans_changed">{t`My plans changed`}</option>
        </select>
        : <textarea className="desk-input" value={reason} required maxLength={2000} disabled={command.isPending}
            onChange={event => setReason(event.target.value)} />}</Field>
      {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
    </Modal>
    {archive.error ? <p role="alert" className="text-danger">{errorText(archive.error)}</p> : null}
  </div>
}
