import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Card, ConfirmDialog, ErrorText, StatusBadge } from '../../../components/ui'
import { commandErrorText } from '../../events/programmeCommandErrors'
import { CommandSession, readStaff } from '../../events/hackathonAdmission/transport'
import { DecisionSummary, type NamedDecision } from './decisionSummary'
import type { DecisionBatch, DecisionSelection } from './types'
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** The aliases a staged decision reaches; an older server without them still tells the rows apart. */
const staged = (batch: DecisionBatch | null): NamedDecision[] => (batch?.decisions ?? []).map(row => ({ key: String(row.id), outcome: row.outcome,
  name: row.aliases?.length ? row.aliases.join(', ') : row.cohort_id ? t`Team application ${ph({ cohortId: row.cohort_id })}` : t`Application ${ph({ applicationId: row.application_id ?? 0 })}` }))

export function DecisionBatchPanel({ eventId, selections, names = [], onReleased, resumeBatchId }: {
  eventId: number; selections: DecisionSelection[]; /** The ticked people with the decision each one gets. */ names?: NamedDecision[]; onReleased: () => void; resumeBatchId?: number | null
}) {
  const base = '/api/v1/admin/events/' + eventId, commands = useRef(new CommandSession()), client = useQueryClient()
  const [batch, setBatch] = useState<DecisionBatch | null>(null), [preview, setPreview] = useState<Record<string, unknown> | null>(null)
  const [confirm, setConfirm] = useState<"release" | "cancel" | null>(null);
  // A preview answers for one exact selection; any change to it makes the numbers wrong.
  const selectionKey = JSON.stringify(selections)
  useEffect(() => setPreview(null), [selectionKey])
  const action = useMutation({ mutationFn: async (kind: 'preview' | 'stage' | 'release' | 'cancel' | 'refresh' | 'resume') => {
    if (kind === 'refresh' || kind === 'resume') return readStaff<DecisionBatch>(base + '/application-decisions/' + (kind === 'resume' ? resumeBatchId : batch!.id) + '/')
    const body = kind === 'preview' || kind === 'stage' ? { expected_version: 0, decisions: selections }
      : { expected_version: batch!.version, batch_id: batch!.id }
    return commands.current.send<Record<string, unknown>>(base + '/application-decisions/' + kind + '/', 'POST', body, true)
  }, onSuccess: (value, kind) => {
    if (kind === 'preview') { setPreview(value as unknown as Record<string, unknown>); return }
    setBatch(value as unknown as DecisionBatch)
    if (kind === 'release' || kind === 'cancel') { setConfirm(null); void client.invalidateQueries({ queryKey: ['staff-event-admission', eventId] }); onReleased() }
  } })
  return <Card><section className="grid gap-3" aria-label={t`Decision batch`}>
    <h2 className="title-section">{t`Review and release decisions`}</h2>
    <p className="text-sm text-muted">{t`Staging is private. Participants see a decision only after you release the batch. Offers reserve people, including every member of a sealed team.`}</p>
    <p className="text-sm text-ink">{plural(ph({ selectionsCount: selections.length }), { one: '# application selected.', other: '# applications selected.' })}</p>
    {!batch || batch.state !== 'draft' ? <DecisionSummary rows={names} /> : null}
    {action.error && !confirm ? <ErrorText message={commandErrorText(action.error)} /> : null}
    {preview ? <LiveStatus className="break-words text-sm text-muted">{t`The current capacity preview is ready. ${(ph({ skippedCount: (preview.selection as { skipped?: unknown[] } | undefined)?.skipped?.length ?? 0 }))} selected groups do not fit the available offer places.`}</LiveStatus> : null}
    {resumeBatchId && (!batch || batch.id !== resumeBatchId) ? <button className="desk-button" type="button" disabled={action.isPending} onClick={() => action.mutate('resume')}>{t`Resume private batch #${resumeBatchId}`}</button> : null}
    {!batch || batch.state !== 'draft' ? <div className="flex flex-wrap gap-2">
      <button className="desk-button" type="button" disabled={action.isPending || !selections.length} onClick={() => action.mutate('preview')}>{t`Preview capacity`}</button>
      <button className="desk-button-primary" type="button" disabled={action.isPending || !selections.length} onClick={() => action.mutate('stage')}>{t`Stage private decisions`}</button>
    </div> : <><StatusBadge status={batch.state} label={t`Private draft`} /><p className="text-sm text-ink">{t`Batch #${ph({ batchId: batch.id })} is private until you release it. Releasing sends the owner notices and starts the RSVP deadline.`}</p>
      <DecisionSummary rows={staged(batch)} />
      <div className="flex flex-wrap gap-2"><button className="desk-button-primary" type="button" disabled={action.isPending} onClick={() => { action.reset(); setConfirm('release'); }}>{t`Release this batch`}</button>
        <button className="desk-button" type="button" disabled={action.isPending} onClick={() => action.mutate('refresh')}>{t`Refresh batch`}</button>
        <button className="desk-button-danger-outline" type="button" disabled={action.isPending} onClick={() => { action.reset(); setConfirm('cancel'); }}>{t`Cancel private draft`}</button></div></>}
    <ConfirmDialog open={confirm !== null && batch?.state === "draft"} pending={action.isPending}
      title={confirm === "release" ? plural(ph({ decisionsCount: batch?.decisions.length ?? 0 }),
        { one: "Release # decision?", other: "Release # decisions?" }) : t`Cancel private draft?`}
      message={confirm === "release"
        ? t`Participants are notified immediately, offers reserve seats, and RSVP deadlines begin. The decisions cannot be recalled.`
        : t`This discards the private decisions. Participants will not be notified.`}
      confirmLabel={confirm === "release" ? t`Release decisions` : t`Discard draft`}
      tone={confirm === "cancel" ? "danger" : "default"}
      error={action.error ? new Error(commandErrorText(action.error)) : undefined}
      onCancel={() => { setConfirm(null); action.reset(); }} onConfirm={() => { if (confirm) action.mutate(confirm); }}>
      {confirm === "release" ? <div className="mt-3"><DecisionSummary rows={staged(batch)} /></div> : null}
    </ConfirmDialog>
  </section></Card>
}
