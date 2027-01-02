import { ph, t } from "@lingui/core/macro";
import { memberFormInput } from '../../forms/conditions'
import { formSchema } from '../programme/formBridge'
import { useEffect, useState, type ReactNode } from 'react'
import { DetailLayout } from '../../../components/layouts'
import { ActionControl, Card } from '../../../components/ui'
import { StructuredApiError } from '../../../lib/api'
import { errorText, useProgrammeCommand } from './api'
import type { EventScope, Posting, RoleApplication, RoleFormValue } from './types'
import { RoleOwnerActions } from './RoleOwnerActions'
import { useUnsavedDraft } from '../../../lib/unsavedWork'

/** F renders/validates form v2; P owns prefill, derivation and save-choice defaults. */
export interface RoleFormBridge {
  prefill(input: { scope: EventScope; posting: Posting; application: RoleApplication | null }): Promise<RoleFormValue>
  render(input: { value: RoleFormValue; onChange: (value: RoleFormValue) => void; disabled: boolean; errors: unknown }): ReactNode
  savedDetailsStatus(intent: NonNullable<RoleApplication['save_intent']>): ReactNode
}

type Props = {
  scope: EventScope; posting: Posting; application: RoleApplication | null; bridge: RoleFormBridge
  onSaved: (id: number) => void; sponsorConsent?: ReactNode; completionReady?: boolean
}

export function RoleApplicationForm(props: Props) {
  const { scope, posting, application } = props
  return <FormContent key={`${scope.accountId}:${scope.makerspaceId}:${scope.eventId}:${posting.id}:${application?.id ?? 'new'}`} {...props} />
}

function FormContent({ scope, posting, application, bridge, onSaved, sponsorConsent, completionReady = false }: Props) {
  const [value, setValue] = useState<RoleFormValue | null>(null)
  const [prefillError, setPrefillError] = useState<unknown>(null)
  const [dirty, setDirty] = useState(false)
  useUnsavedDraft(dirty, value)
  const [baseVersion, setBaseVersion] = useState(application?.version ?? 0)
  const conflict = dirty && (application?.version ?? 0) !== baseVersion
  const command = useProgrammeCommand(scope, 'member')
  useEffect(() => {
    let active = true
    setValue(null); setPrefillError(null)
    void bridge.prefill({ scope, posting, application }).then(result => { if (active) setValue(result) })
      .catch(error => { if (active) setPrefillError(error) })
    return () => { active = false }
    // A successful revision refresh must not replace unsaved text. Remount this
    // form on a subject/account switch; an explicit reload accepts a new revision.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `scope`, `posting`, `application` and `bridge` are read as mount-time values; only the listed identity fields restart the prefill
  }, [scope.accountId, scope.eventId, scope.makerspaceId, posting.id, application?.id])
  const locked = Boolean(application && !application.allowed_actions.includes('edit'))
  const submit = (intent: 'draft' | 'submit') => {
    if (!value || conflict) return
    if (intent === 'submit' && posting.host_waiver?.acceptance_required && (!value.host_waiver_accepted || value.host_waiver_id !== posting.host_waiver.id || value.host_waiver_version !== posting.host_waiver.version)) return
    const path = application ? `/role-applications/${application.id}/${intent === 'submit' ? 'submit/' : ''}`
      : `/role-postings/${posting.id}/application/`
    command.mutate({ path, version: baseVersion,
      method: application && intent === 'draft' ? 'PATCH' : 'POST', fields: { ...value, ...(posting.form ? memberFormInput(formSchema(posting.form), value) : {}) } },
    { onSuccess: row => { setBaseVersion(row.version); setDirty(false); onSaved(row.id) } })
  }
  return <DetailLayout title={posting.title} state={prefillError ? { status: 'error', error: errorText(prefillError) }
    : value ? { status: 'ready' } : { status: 'loading' }}
    main={<div className="grid gap-6"><Card>
      <p className="mb-4 text-muted">{posting.description}</p>
      <p className="mb-4 text-sm text-muted">{t`Only the answers you submit go to this event. Choose which details to save for your next registration.`}</p>
      {conflict ? <div role="alert" className="mb-4 grid gap-3"><p>{t`Your application changed. Your draft is preserved. Review the current form before reapplying it.`}</p><button className="desk-button" onClick={() => { setBaseVersion(application?.version ?? 0); setValue(previous => previous ? { ...previous, coc: previous.coc ? { ...previous.coc, accepted: false } : undefined } : previous) }}>{t`Review and keep my draft`}</button></div> : null}
      {command.error ? <p role="alert" className="mb-4 text-danger">{errorText(command.error)}</p> : null}
      {application?.answer_review?.date_review_required && posting.form?.event_context ? <div className="mb-4">
        <p className="mb-2 text-sm">{t`The event start date changed to ${ph({ asOfDate: posting.form.event_context.as_of_date })}. Review this date before submitting.`}</p>
        <ActionControl action={{ label: t`Confirm updated event date`, pending: command.isPending,
          onClick: () => {
            const context = posting.form?.event_context
            if (!context) return
            command.mutate({ path: `/role-applications/${application.id}/date-review/`, version: application.version,
              fields: { event_date_revision: context.event_date_revision, reviewed_as_of_date: context.as_of_date } },
            { onSuccess: () => {
              setValue(previous => previous ? { ...previous, event_date_revision: context.event_date_revision,
                derivations: Object.fromEntries(Object.entries(previous.derivations).map(([key, item]) => [key,
                  { ...item, reviewed_event_date_revision: context.event_date_revision, reviewed_as_of_date: context.as_of_date }])) } : null)
              onSaved(application.id)
            } })
          } }} />
      </div> : null}
      {value ? <form onSubmit={event => { event.preventDefault(); submit(application ? 'submit' : 'draft') }}>
        {bridge.render({ value, onChange: next => { setValue(next); setDirty(true) }, disabled: locked || command.isPending,
          errors: command.error instanceof StructuredApiError ? command.error.body.fields : undefined })}
        {!locked ? <div className="mt-6 flex flex-wrap gap-3">
          <ActionControl primary action={{ label: application ? t`Submit application` : t`Save draft`, pending: command.isPending, disabled: conflict || Boolean(application && posting.host_waiver?.acceptance_required && (!value?.host_waiver_accepted || value.host_waiver_version !== posting.host_waiver.version)),
            disabledReason: conflict ? t`Review the changed application first.` : t`Accept the waiver first.`,
            onClick: () => submit(application ? 'submit' : 'draft') }} />
          {application ? <ActionControl action={{ label: application.state === 'applied' ? t`Save changes` : t`Save draft`, pending: command.isPending, disabled: conflict, disabledReason: t`Review the changed application first.`, onClick: () => submit('draft') }} /> : null}
        </div> : <p className="mt-4 text-sm text-muted">{t`Your submitted answers are locked.`}</p>}
      </form> : null}
      <div className={application?.save_intent ? "mt-4" : "sr-only"} role="status">{application?.save_intent ? bridge.savedDetailsStatus(application.save_intent) : null}</div>
      {application ? <RoleOwnerActions scope={scope} row={application} completionReady={completionReady} onSaved={onSaved} /> : null}
    </Card>{sponsorConsent}</div>} />
}
