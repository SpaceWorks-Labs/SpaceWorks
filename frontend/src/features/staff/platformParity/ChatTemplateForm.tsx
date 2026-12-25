import { ph, t } from "@lingui/core/macro";
import { useState, type FormEvent } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "../platformSpaces/ActionDialog";
import { categoryLabel } from "../../notifications/channelCatalog";
import { notificationEventLabel } from "../../notifications/notificationEventLabels";
import { useSaveChatTemplate, type ChatTemplate, type ChatTemplateBody, type ChatTemplateChoice, type ChatTemplateSurface } from "./chatTemplatesApi";
import { fieldError } from "./parityRequest";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const EMPTY: ChatTemplateBody = { feature: "", event: "", text_body: "", is_active: true };
const FIELDS = ["feature", "event", "text_body"] as const;

/** Add a template, or change one when `row` is given. The server checks the event and renders the body. */
export function ChatTemplateForm({ spaceId, surface = "platform", row, choices, onDone }: {
  spaceId: number; surface?: ChatTemplateSurface; row?: ChatTemplate; onDone?: () => void;
  /** Every feature and event the server accepts; a mistyped name could never match a message. */
  choices: ChatTemplateChoice[] }) {
  const save = useSaveChatTemplate(spaceId, row?.id ?? null, surface);
  const [form, setForm] = useState<ChatTemplateBody>(row
    ? { feature: row.feature, event: row.event, text_body: row.text_body, is_active: row.is_active } : EMPTY);
  useUnsavedWork(row ? form.feature !== row.feature || form.event !== row.event || form.text_body !== row.text_body || form.is_active !== row.is_active
    : form.text_body !== "" || form.feature !== "");
  const set = <K extends keyof ChatTemplateBody>(key: K, value: ChatTemplateBody[K]) => setForm(current => ({ ...current, [key]: value }));
  // A stored template whose event left the list keeps its own value on offer, so editing its text never changes the event.
  const known = row ? [...choices, { feature: row.feature, event: row.event }] : choices;
  const features = [...new Set(known.map(choice => choice.feature))];
  const events = [...new Set(known.filter(choice => choice.feature === form.feature).map(choice => choice.event))];
  const valid = FIELDS.every(name => form[name].trim());
  const general = save.error && !FIELDS.some(name => fieldError(save.error, name)) ? actionErrorText(save.error) : "";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!valid || save.isPending) return;
    save.mutate({ ...form, feature: form.feature.trim(), event: form.event.trim() }, { onSuccess: () => {
      toast(row ? t`Template saved.` : t`Template added.`);
      if (!row) setForm(EMPTY);
      onDone?.();
    } });
  };
  return <form className="grid gap-4 p-3" aria-label={row ? t`Edit the ${ph({ event: notificationEventLabel(row.event) })} template` : t`New chat template`} onSubmit={submit} noValidate>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Feature`} error={fieldError(save.error, "feature")}>
        <select className="desk-input" value={form.feature} onChange={event => setForm(current => ({ ...current, feature: event.target.value, event: "" }))}>
          <option value="">{t`Choose a feature`}</option>
          {features.map(feature => <option key={feature} value={feature}>{categoryLabel(feature)}</option>)}
        </select>
      </Field>
      <Field label={t`Event`} error={fieldError(save.error, "event")}>
        <select className="desk-input" value={form.event} disabled={!form.feature} onChange={event => set("event", event.target.value)}>
          <option value="">{form.feature ? t`Choose an event` : t`Choose a feature first`}</option>
          {events.map(name => <option key={name} value={name}>{notificationEventLabel(name)}</option>)}
        </select>
      </Field>
    </div>
    <Field label={t`Message`} hint={t`Django template syntax: ${ph({ variableToken: "{{ variable }}" })} and ${ph({ ifToken: "{% if %}" })} tags.`} error={fieldError(save.error, "text_body")}>
      <textarea className="desk-input min-h-32 code-text" value={form.text_body} onChange={event => set("text_body", event.target.value)} />
    </Field>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={form.is_active} onChange={event => set("is_active", event.target.checked)} />{t`In use`}</label>
    {general ? <p role="alert" className="text-sm text-danger">{general}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!valid || save.isPending}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : row ? t`Save template` : t`Add template`}
      </button>
      {row ? <button type="button" className="desk-button w-full sm:w-fit" disabled={save.isPending} onClick={onDone}>{t`Cancel`}</button> : null}
    </div>
  </form>;
}
