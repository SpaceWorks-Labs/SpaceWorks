import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { typedNumberOrNaN } from "../../lib/typedNumber";
import { useState } from "react";

import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { previewReminder, useReminderSettings, useSaveReminderSettings, type ReminderKind, type ReminderPreview,
  type ReminderSettingsWrite, type ReminderWording } from "./reminderMessagingApi";
import { countSms } from "./smsSegments";
import { useUnsavedWork } from "../../lib/unsavedWork";

const BLANK: ReminderWording = { email_subject: "", email_body: "", short_text: "" };

/** Edits one reminder kind's copy; blank fields fall back to the default shown as the placeholder. */
function WordingEditor({ makerspaceId, kind, placeholders, onSave, saving }: {
  makerspaceId: number; kind: ReminderKind; placeholders: string[]; saving: boolean;
  onSave: (kind: string, value: ReminderWording) => void;
}) {
  const [draft, setDraft] = useState<ReminderWording>(kind.custom ?? BLANK);
  const [preview, setPreview] = useState<ReminderPreview | null>(null);
  const [problem, setProblem] = useState("");
  const [restoring, setRestoring] = useState(false);
  const restoreDefault = () => { setRestoring(false); setDraft(BLANK); setPreview(null); onSave(kind.key, BLANK); };
  // Live count of what members would actually receive: the typed text, or the default when blank.
  const shown = draft.short_text || kind.defaults.short_text;
  const count = countSms(shown);
  const length = Array.from(shown).length;
  const set = (patch: Partial<ReminderWording>) => { setDraft({ ...draft, ...patch }); setPreview(null); };
  const refresh = async () => {
    setProblem("");
    try { setPreview(await previewReminder(makerspaceId, { kind: kind.key, ...draft })); }
    catch (error) { setProblem(error instanceof Error ? error.message : t`Could not preview this wording.`); }
  };
  const id = `reminder-${kind.key}`;
  return <fieldset className="grid min-w-0 gap-3 rounded-lg border border-line p-3">
    <legend className="px-1 text-sm font-semibold text-ink">{kind.label}</legend>
    <label className="grid gap-1 text-sm" htmlFor={`${id}-subject`}>{t`Email subject`}
      <input id={`${id}-subject`} className="desk-input" maxLength={200} value={draft.email_subject}
        placeholder={kind.defaults.email_subject} onChange={event => set({ email_subject: event.target.value })} /></label>
    <label className="grid gap-1 text-sm" htmlFor={`${id}-body`}>{t`Email body`}
      <textarea id={`${id}-body`} className="desk-input" rows={4} maxLength={4000} value={draft.email_body}
        placeholder={kind.defaults.email_body} onChange={event => set({ email_body: event.target.value })} /></label>
    <label className="grid gap-1 text-sm" htmlFor={`${id}-short`}>{t`Short text (SMS, chat and push)`}
      <textarea id={`${id}-short`} className="desk-input" rows={2} maxLength={480} value={draft.short_text}
        placeholder={kind.defaults.short_text} onChange={event => set({ short_text: event.target.value })} /></label>
    <p className="text-sm text-muted" aria-live="polite">
      {/* i18n-ignore: GSM-7 and Unicode are the names of the encodings in every language */}
      {t`${length} characters, ${ph({ segments: count.segments })} SMS segment(s), ${ph({ encoding: count.encoding === "gsm7" ? "GSM-7" : "Unicode" })} encoding`}</p>
    <p className="text-sm text-muted">{t`Placeholders: ${ph({ placeholders: placeholders.map(name => `{${name}}`).join(" ") })}`}</p>
    {problem ? <p role="alert" className="text-sm text-danger">{problem}</p> : null}
    {preview ? <div role="group" className="grid gap-1 rounded-md bg-panel p-2 text-sm" aria-label={t`Preview`}>
      <p><strong>{preview.subject}</strong></p><p className="whitespace-pre-wrap">{preview.body}</p>
      <p className="whitespace-pre-wrap">{preview.short_text}</p>
      <p className="text-muted">{preview.sms.truncated
        ? t`${ph({ segments: preview.sms.segments })} SMS segment(s) (shortened when sent)`
        : t`${ph({ segments: preview.sms.segments })} SMS segment(s)`}</p></div> : null}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" onClick={() => { void refresh(); }}>{t`Preview`}</button>
      <button type="button" className="desk-button" disabled={saving}
        onClick={() => onSave(kind.key, draft)}>{t`Save wording`}</button>
      <button type="button" className="desk-button" disabled={saving}
        onClick={() => { if (draft.email_subject || draft.email_body || draft.short_text) setRestoring(true); else restoreDefault(); }}>{t`Use default wording`}</button>
    </div>
    {restoring ? <ConfirmDialog open tone="danger" title={t`Use the default wording?`} confirmLabel={t`Use default wording`}
      message={t`Your own subject, email and short text for this reminder are deleted. This can't be undone.`}
      onCancel={() => setRestoring(false)} onConfirm={restoreDefault} /> : null}
  </fieldset>;
}

/** Both waits are saved together with a button: leaving a half-typed box never changes, or switches off, a reminder. */
function ReminderTimes({ hours, days, saving, onSave }: { hours: number; days: number; saving: boolean; onSave: (routing: ReminderSettingsWrite["routing"]) => void }) {
  const [draft, setDraft] = useState<{ hours?: string; days?: string }>({});
  // A blank box is "no change": it goes back to the saved number when the person leaves it.
  const restoreBlank = (key: "hours" | "days") => { if (!draft[key]?.trim()) setDraft(current => ({ ...current, [key]: undefined })); };
  const next = { hours: draft.hours?.trim() ? typedNumberOrNaN(draft.hours, 0, "en-US") : hours, days: draft.days?.trim() ? typedNumberOrNaN(draft.days, 0, "en-US") : days };
  const changed = next.hours !== hours || next.days !== days;
  useUnsavedWork(changed);
  return <form className="grid gap-2" onSubmit={event => { event.preventDefault(); if (changed && !saving && !Number.isNaN(next.hours + next.days)) onSave({
    ...(next.hours !== hours ? { payment_pending_after_hours: next.hours } : {}), ...(next.days !== days ? { application_waiting_after_days: next.days } : {}) }); }}>
    <label className="grid gap-1 text-sm">{t`Remind about a pending payment after (hours, 0 = never)`}
      <NumberTextInput className="desk-input" min={0} max={720} value={draft.hours ?? String(hours)}
        onChange={text => setDraft({ ...draft, hours: text })} onBlur={() => restoreBlank("hours")} /></label>
    <label className="grid gap-1 text-sm">{t`Remind applicants their application is waiting after (days, 0 = never)`}
      <NumberTextInput className="desk-input" min={0} max={60} value={draft.days ?? String(days)}
        onChange={text => setDraft({ ...draft, days: text })} onBlur={() => restoreBlank("days")} /></label>
    <div><button type="submit" className="desk-button" disabled={!changed || saving}>{t`Save reminder times`}</button></div>
  </form>;
}

/**
 * Reminder messaging: one message per reminder (member's channel, then this space's fallback order,
 * then email) and the wording each reminder kind uses. Staff with manage-makerspace only.
 */
export function ReminderMessagingPanel({ makerspaceId }: { makerspaceId: number }) {
  const settings = useReminderSettings(makerspaceId);
  const save = useSaveReminderSettings(makerspaceId);
  const [order, setOrder] = useState<string[] | null>(null);
  if (settings.isLoading) return <LogoLoader label={t`Loading reminder settings…`} size={48} className="min-h-16 py-3" />;
  if (settings.error || !settings.data) return <ErrorBlock error={settings.error ?? new Error(t`Could not load reminder settings.`)}
    onRetry={isRetryable(settings.error) ? () => { void settings.refetch(); } : undefined} />;
  const data = settings.data;
  const current = order ?? data.routing.fallback_order;
  const move = (index: number, by: number) => {
    const next = [...current]; const [item] = next.splice(index, 1); next.splice(index + by, 0, item); setOrder(next);
  };
  const submit = (input: ReminderSettingsWrite) => {
    if (save.isPending) return;
    const fallback = input.routing?.fallback_order;
    if (fallback) {
      save.mutate(input, { onSuccess: () => setOrder(draft => draft === fallback ? null : draft) });
    } else {
      save.mutate(input);
    }
  };
  const attempted = save.variables;
  const channelLabels: Record<string, string> = { whatsapp: t`WhatsApp`, sms: t`SMS`, telegram: t`Telegram`,
    slack: t`Slack`, mattermost: t`Mattermost`, discord: t`Discord` };
  const name = (channel: string) => channelLabels[channel] ?? channel;
  const readOnly = data.can_edit === false;
  return <div className="grid min-w-0 gap-4 py-4">
    {readOnly ? <p className="text-sm text-warn-ink">{t`Your access is limited to part of this space, so you can read these settings but not change them.`}</p> : null}
    <p className="text-sm text-muted">{t`Each reminder is sent once per member: on the channel they prefer, then the order below, then email. Quiet hours delay a reminder, never drop it, and a member who replies STOP is skipped on that channel.`}</p>
    <p className="text-sm text-muted">{data.whatsapp_note}</p>
    <fieldset disabled={readOnly} className="contents">
    <fieldset aria-busy={save.isPending || undefined} className="grid gap-2 rounded-lg border border-line p-3">
      <legend className="px-1 text-sm font-semibold text-ink">{t`Fallback order`}</legend>
      <ol className="grid gap-1">{current.map((channel, index) => <li key={channel} className="flex items-center gap-2 text-sm">
        <span className="w-28">{name(channel)}</span>
        <button type="button" className="desk-button" disabled={index === 0} aria-label={t`Move ${ph({ name: name(channel) })} up`} onClick={() => move(index, -1)}>↑</button>
        <button type="button" className="desk-button" disabled={index === current.length - 1} aria-label={t`Move ${ph({ name: name(channel) })} down`} onClick={() => move(index, 1)}>↓</button>
      </li>)}</ol>
      <p className="text-sm text-muted">{t`Email is always tried last.`}</p>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={data.routing.grace_ending_enabled}
        onChange={event => submit({ routing: { grace_ending_enabled: event.target.checked } })} />{t`Remind members the day before their grace period ends`}</label>
      <ReminderTimes hours={data.routing.payment_pending_after_hours} days={data.routing.application_waiting_after_days}
        saving={save.isPending} onSave={routing => submit({ routing })} />
      <div><button type="button" className="desk-button" disabled={order === null || save.isPending}
        onClick={() => submit({ routing: { fallback_order: current } })}>{t`Save fallback order`}</button></div>
    </fieldset>
    <ErrorBlock error={save.error} onRetry={attempted && !save.isPending ? () => submit(attempted) : undefined} />
    {data.kinds.map(kind => <WordingEditor key={kind.key} makerspaceId={makerspaceId} kind={kind}
      placeholders={data.placeholders} saving={save.isPending}
      onSave={(key, value) => submit({ wording: { [key]: value } })} />)}
    </fieldset>
  </div>;
}
