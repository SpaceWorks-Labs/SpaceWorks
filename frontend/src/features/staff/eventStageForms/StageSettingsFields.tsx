import { ph, t } from "@lingui/core/macro";
import { Field } from "../../../components/ui/Field";
import { DurationInput } from "../../events/DurationInput";
import { EventTimeInput } from "../../events/EventTimeInput";
import { unreadableDate } from "../../../lib/format";
import { utcInstant } from "../../events/stagedForms/formPayload";
import type { StageSettings } from "./types";
import { CommaListField } from "../../events/stagedForms/CommaListField";
import { stageBlockedActionLabel, stageNameLabel, stageScheduleModeLabel } from "../../events/stagedForms/labels";

export function defaultStageSettings(): StageSettings {
  return { title: "", slug: "", stage: "application", activation_point: "", opening_mode: "trigger", opens_at: null, opening_offset_seconds: null,
    due_mode: "after_trigger", due_at: null, due_after_seconds: 604800, due_event_offset_seconds: null,
    reminder_offsets: [-604800, -86400], required: false, missed_action: "none", blocked_actions: [], lock_on_next_stage: true,
    audience: { roles: [], track_ids: [], travel_requested: null } };
}
export function StageSettingsFields({ value, onChange, canBlock, tracks = [] }: { tracks?: { id: number; name: string }[]; value: StageSettings; onChange: (value: StageSettings) => void; canBlock: boolean }) {
  const change = <K extends keyof StageSettings>(key: K, next: StageSettings[K]) => onChange({ ...value, [key]: next });
  const date = (key: "opens_at" | "due_at", label: string) => <EventTimeInput label={label} required value={value[key]} onChange={next => change(key, next && !unreadableDate(next) ? utcInstant(next) : next)} />;
  const trackIds = [...new Set([...tracks.map(track => track.id), ...value.audience.track_ids])];
  return <section className="grid gap-5" aria-label={t`Stage settings`}>
    <div className="grid gap-4 md:grid-cols-2"><Field label={t`Title`}><input className="desk-input" required maxLength={200} value={value.title} onChange={event => change("title", event.target.value)} /></Field>
      <Field label={t`Slug`}><input className="desk-input" required maxLength={64} pattern="[a-zA-Z0-9_-]+" value={value.slug} onChange={event => change("slug", event.target.value)} /></Field></div>
    <Field label={t`Stage`}><select className="desk-input" value={value.stage} onChange={event => onChange({ ...value, stage: event.target.value as StageSettings["stage"], activation_point: event.target.value === "accepted_rsvp" ? "accepted" : "" })}>
      {["application", "shortlisted", "accepted_rsvp", "pre_event", "post_event"].map(stage => <option key={stage} value={stage}>{stageNameLabel(stage)}</option>)}</select></Field>
    {value.stage === "accepted_rsvp" ? <Field label={t`Activation point`}><select className="desk-input" value={value.activation_point} onChange={event => change("activation_point", event.target.value as StageSettings["activation_point"])}><option value="accepted">{t`Accepted`}</option><option value="rsvp">{t`RSVP confirmed`}</option></select></Field> : null}
    <p className="text-sm text-muted">{t`Forms open only after their trigger and audience match. A checklist milestone does not change admission or registration.`}</p>
    <Field label={t`Opening schedule`}><select className="desk-input" value={value.opening_mode} onChange={event => onChange({ ...value, opening_mode: event.target.value as StageSettings["opening_mode"], opens_at: null, opening_offset_seconds: ["event_start", "event_end"].includes(event.target.value) ? 0 : null })}>
      {["trigger", "absolute", "event_start", "event_end"].map(mode => <option key={mode} value={mode}>{stageScheduleModeLabel(mode)}</option>)}</select></Field>
    {value.opening_mode === "absolute" ? date("opens_at", t`Opens at`) : value.opening_mode !== "trigger" ? <DurationInput label={t`Opens`} direction seconds={value.opening_offset_seconds} onChange={seconds => change("opening_offset_seconds", seconds)} /> : null}
    <Field label={t`Deadline schedule`}><select className="desk-input" value={value.due_mode} onChange={event => onChange({ ...value, due_mode: event.target.value as StageSettings["due_mode"], due_at: null, due_after_seconds: event.target.value === "after_trigger" ? 604800 : null, due_event_offset_seconds: ["event_start", "event_end"].includes(event.target.value) ? 0 : null })}>
      {["absolute", "after_trigger", "event_start", "event_end"].map(mode => <option key={mode} value={mode}>{stageScheduleModeLabel(mode)}</option>)}</select></Field>
    {value.due_mode === "absolute" ? date("due_at", t`Due at`) : value.due_mode === "after_trigger"
      ? <DurationInput label={t`Time to answer after the form opens`} min={1} seconds={value.due_after_seconds} onChange={seconds => change("due_after_seconds", seconds)} />
      : <DurationInput label={t`Deadline`} direction seconds={value.due_event_offset_seconds} onChange={seconds => change("due_event_offset_seconds", seconds)} />}
    <fieldset className="grid gap-3"><legend className="mb-1 text-sm font-semibold text-ink">{t`Reminders`}</legend>
      <p className="text-sm text-muted">{t`Up to 10 reminders, each before or after the deadline.`}</p>
      {value.reminder_offsets.map((seconds, index) => <div key={index} className="flex flex-wrap items-end gap-2">
        <DurationInput label={t`Reminder ${ph({ number: index + 1 })}`} direction seconds={seconds} onChange={next => change("reminder_offsets", value.reminder_offsets.map((old, at) => at === index ? next : old))} />
        <button type="button" className="desk-button min-h-11" aria-label={t`Remove reminder ${ph({ number: index + 1 })}`} onClick={() => change("reminder_offsets", value.reminder_offsets.filter((_, at) => at !== index))}>{t`Remove`}</button></div>)}
      <button type="button" className="desk-button min-h-11 justify-self-start" disabled={value.reminder_offsets.length >= 10} onClick={() => change("reminder_offsets", [...value.reminder_offsets, -86400])}>{t`Add reminder`}</button></fieldset>
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.required} onChange={event => change("required", event.target.checked)} />{t`Required form`}</label>
    <Field label={t`Missed deadline action`}><select className="desk-input" value={value.missed_action} onChange={event => onChange({ ...value, missed_action: event.target.value as StageSettings["missed_action"], blocked_actions: event.target.value === "block" ? value.blocked_actions : [] })}>
      <option value="none">{t`No later action restriction`}</option><option value="warn">{t`Warn participant`}</option><option value="block" disabled={!canBlock}>{t`Block configured later actions`}</option></select></Field>
    {value.missed_action === "block" ? <fieldset disabled={!canBlock}><legend>{t`Require completion before`}</legend>{["rsvp", "check_in", "claim_submit"].map(action => <label key={action} className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.blocked_actions.includes(action)} onChange={event => change("blocked_actions", event.target.checked ? [...value.blocked_actions, action] : value.blocked_actions.filter(item => item !== action))} />{stageBlockedActionLabel(action)}</label>)}</fieldset> : null}
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.lock_on_next_stage} onChange={event => change("lock_on_next_stage", event.target.checked)} />{t`Lock answers when the next stage opens`}</label>
    <CommaListField label={t`Audience roles`} hint={t`Comma separated role keys; empty means no role filter.`} values={value.audience.roles} onChange={parts => change("audience", { ...value.audience, roles: parts })} />
    {trackIds.length ? <fieldset className="grid gap-1"><legend className="text-sm font-semibold text-ink">{t`Only for people in these tracks`}</legend>
      <p className="text-sm text-muted">{t`Choose none to include every track.`}</p>
      {trackIds.map(id => <label key={id} className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={value.audience.track_ids.includes(id)}
        onChange={event => change("audience", { ...value.audience, track_ids: event.target.checked ? [...value.audience.track_ids, id] : value.audience.track_ids.filter(old => old !== id) })} />
        {tracks.find(track => track.id === id)?.name ?? t`A track that is no longer listed`}</label>)}</fieldset> : null}
    <Field label={t`Travel request audience`}><select className="desk-input" value={value.audience.travel_requested === null ? "all" : String(value.audience.travel_requested)} onChange={event => change("audience", { ...value.audience, travel_requested: event.target.value === "all" ? null : event.target.value === "true" })}><option value="all">{t`Everyone matching other filters`}</option><option value="true">{t`Travel support requested`}</option><option value="false">{t`No travel support requested`}</option></select></Field>
  </section>;
}
