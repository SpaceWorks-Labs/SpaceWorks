import { ph, t } from "@lingui/core/macro";
import { useState } from 'react'
import { ActionControl, Card, Field, StatusPill } from '../../../components/ui'
import { LiveStatus } from '../../../components/ui/LiveStatus'
import { useEventWindow } from '../../events/EventTimeInput'
import { errorText, useProgrammeCommand } from '../../events/contributions/api'
import type { Aggregate, EventScope } from '../../events/contributions/types'
import { SetupText, Toggle, iso, localDate, tags, edited, useStartingRow } from './setupFields'
import { useUnsavedWork } from '../../../lib/unsavedWork'
import type { RoleFormBuilder } from './PostingEditor'
import { RoundHelpTriggers, type HelpTrigger } from './RoundHelpTriggers'

export interface RoundConfig extends Aggregate {
  index: number; key: string; label: string; opens_at: string; closes_at: string
  form_schema: Record<string, unknown>; note_keys: string[]; rating_keys: string[]
  allow_fresh_eyes_override: boolean; allow_conflict_override: boolean; practice_run_id: string | null
  help_trigger_rules: HelpTrigger[]
}
/** The questions of a form v2 schema, by the wording people see. */
function questionsIn(schema: Record<string, unknown>) {
  const questions = Array.isArray(schema.questions) ? schema.questions as Array<{ id?: unknown; label?: unknown }> : []
  return questions.flatMap(row => typeof row.id === 'string' ? [{ key: row.id, label: typeof row.label === 'string' && row.label ? row.label : row.id }] : [])
}
const noQuestions = (schema: Record<string, unknown>) => !(Array.isArray(schema.questions) && schema.questions.length)
export function roundStateLabel(state: string) {
  return state === 'draft' ? t`Draft` : state === 'live' ? t`Open` : state === 'closed' ? t`Closed` : state === 'skipped' ? t`Skipped` : state
}
const newRound = { version: 0 } as RoundConfig
type SetupProps = { scope: EventScope; initial?: RoundConfig; renderFormBuilder: RoleFormBuilder
  /** The event's help categories, so a trigger picks one by name. */
  categories?: Array<{ key: string; label: string }>
  onCreated?: (round: { id: number; label: string }) => void
}
/** One round where it is created, corrected, opened and closed. A started round only shows its state and Close. */
export function MentorRoundSetup(props: SetupProps) {
  const [opened, setOpened] = useState(0)
  const { initial } = props
  return !initial || initial.state === 'draft' ? <RoundForm key={opened} {...props} onReload={() => setOpened(opened + 1)} />
    : <Card><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="title-section">{initial.label}</h2>
      <StatusPill label={roundStateLabel(initial.state)} tone={initial.state === 'live' ? 'success' : 'neutral'} /></div>
      <p className="mt-2 text-sm text-muted">{initial.state === 'live' ? t`Mentors can visit teams now. An open round keeps its questions, times and rules.`
        : initial.state === 'closed' ? t`This round has ended. Its visits stay on record.` : t`This round was skipped. No visits can be recorded in it.`}</p>
      {initial.state === 'live' ? <RoundActions scope={props.scope} round={initial} /> : null}</Card>
}
function RoundActions({ scope, round, dirty = false }: { scope: EventScope; round: RoundConfig; dirty?: boolean }) {
  const command = useProgrammeCommand(scope, 'admin')
  const send = (action: string) => command.mutate({ path: `/mentor-rounds/${round.id}/${action}/`, version: round.version })
  const wait = { pending: command.isPending, disabled: dirty || command.isPending, disabledReason: dirty ? t`Save your changes first.` : undefined }
  return <div className="mt-4 grid gap-2"><div className="flex flex-wrap gap-2">{round.state === 'draft' ? <>
    <ActionControl action={{ ...wait, label: t`Open round`, onClick: () => send('open'),
      confirm: { title: t`Open ${ph({ roundName: round.label })}?`, message: t`Mentors can start visiting teams. After this the round's questions, times and rules can no longer change.` } }} />
    <ActionControl action={{ ...wait, label: t`Skip round`, tone: 'danger', onClick: () => send('skip'),
      confirm: { title: t`Skip ${ph({ roundName: round.label })}?`, message: t`This round can never be opened after this.` } }} /></>
    : <ActionControl action={{ ...wait, label: t`Close round`, tone: 'danger', onClick: () => send('close'),
      confirm: { title: t`Close ${ph({ roundName: round.label })}?`, message: t`Visits that are still open end now and cannot be sent any more. A closed round cannot be opened again.` } }} />}</div>
    {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}</div>
}
function RoundForm({ scope, initial: latest, renderFormBuilder, categories = [], onCreated, onReload }: SetupProps & { onReload: () => void }) {
  const [start, savedHere] = useStartingRow(latest ?? newRound)
  const initial = latest ? start : undefined
  const eventWindow = useEventWindow()
  const command = useProgrammeCommand(scope, 'admin')
  const [index, setIndex] = useState(String(initial?.index ?? 1))
  const [key, setKey] = useState(initial?.key ?? '')
  const [label, setLabel] = useState(initial?.label ?? '')
  const [opens, setOpens] = useState(localDate(initial?.opens_at))
  const [closes, setCloses] = useState(localDate(initial?.closes_at))
  const [schema, setSchema] = useState(initial?.form_schema ?? {})
  const [notes, setNotes] = useState(initial?.note_keys.join(', ') ?? '')
  const [ratings, setRatings] = useState(initial?.rating_keys.join(', ') ?? '')
  const [fresh, setFresh] = useState(initial?.allow_fresh_eyes_override ?? false)
  const [conflict, setConflict] = useState(initial?.allow_conflict_override ?? false)
  const [practice, setPractice] = useState(initial?.practice_run_id ?? '')
  const [triggers, setTriggers] = useState(initial?.help_trigger_rules ?? [])
  const [error, setError] = useState<unknown>(null)
  // The builder turns an empty form into a blank one when it opens; that is not a change of the round.
  const form = initial && noQuestions(schema) && noQuestions(initial.form_schema) ? initial.form_schema : schema
  const values = { index: Number(index), key, label, opens_at: opens, closes_at: closes, form_schema: form, note_keys: tags(notes), rating_keys: tags(ratings),
    allow_fresh_eyes_override: fresh, allow_conflict_override: conflict, practice_run_id: practice || null, help_trigger_rules: triggers }
  const dirty = initial ? Object.keys(edited(initial, values)).length > 0 : Boolean(key || label || opens || closes)
  useUnsavedWork(dirty && (Boolean(initial) || !command.isSuccess))
  return <Card><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="title-section">{initial ? t`Mentor round setup` : t`New mentor round`}</h2>
    {initial ? <StatusPill label={roundStateLabel(initial.state)} /> : null}</div>
    <p className="mt-2 text-sm text-muted">{t`Rounds run one at a time, inside the event's own dates. Mentors can only visit after you open the round.`}</p>
    {initial ? <p className="mt-2 text-sm text-ink">{t`You can open it during ${ph({ window: eventWindow({ starts_at: initial.opens_at, ends_at: initial.closes_at }) })}.`}</p> : null}
    {latest && latest.version > start.version ? <div className="mt-3 flex flex-wrap items-center gap-3"><p className="text-sm text-warn-ink">{t`Somebody else changed this round. Your text is still here, but it cannot be saved over theirs.`}</p>
      <button type="button" className="desk-button" onClick={onReload}>{t`Show the latest version`}</button></div> : null}
    <form className="mt-4 grid gap-4" onSubmit={event => {
    event.preventDefault(); setError(null)
    try { command.mutate({ path: initial ? `/mentor-rounds/${initial.id}/` : '/mentor-rounds/', method: initial ? 'PATCH' : 'POST', version: initial?.version ?? 0,
      fields: edited(initial, { ...values, opens_at: iso(opens), closes_at: iso(closes) }) },
      { onSuccess: row => { if (initial) savedHere(); else onCreated?.({ id: row.id, label }) } }) }
    catch (cause) { setError(cause) }
  }}>
    <SetupText label={t`Round index`} type="number" value={index} onChange={setIndex} required /><SetupText label={t`Round key`} value={key} onChange={setKey} required />
    <SetupText label={t`Round label`} value={label} onChange={setLabel} required />
    <SetupText label={t`Round opens`} type="datetime-local" value={opens} onChange={setOpens} required /><SetupText label={t`Round closes`} type="datetime-local" value={closes} onChange={setCloses} required />
    {renderFormBuilder({ schema, onChange: setSchema, disabled: command.isPending })}
    <SetupText label={t`Factual note keys`} value={notes} onChange={setNotes} /><SetupText label={t`Private rating keys`} value={ratings} onChange={setRatings} />
    <RoundHelpTriggers rules={triggers} onChange={setTriggers} questions={questionsIn(schema)} categories={categories} />
    <Toggle checked={fresh} onChange={setFresh}>{t`Permit fresh-eyes exceptions with a reason`}</Toggle><Toggle checked={conflict} onChange={setConflict}>{t`Permit round visit conflict exceptions with a reason`}</Toggle>
    <p className="text-sm text-muted">{t`Judging conflicts remain mandatory regardless of a round visit exception.`}</p>
    <Field label={t`Practice run UUID (blank for production)`}><input className="desk-input" value={practice} onChange={event => setPractice(event.target.value)} /></Field>
    {error || command.error ? <p role="alert" className="text-danger">{errorText(error ?? command.error)}</p> : null}
    {command.isSuccess && !dirty ? <LiveStatus className="text-sm text-success-ink">{t`Round saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button-primary min-h-11" disabled={command.isPending}>{t`Save round`}</button>
  </form>{latest ? <RoundActions scope={scope} round={latest} dirty={dirty} /> : null}</Card>
}
