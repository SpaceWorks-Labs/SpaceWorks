import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";

import { Field } from "../../components/ui";
import { DateBox } from "../../components/ui/DateBox";
import { instantOrText } from "../../lib/format";
import { readTypedNumber } from "../../lib/typedNumber";
import { KIND_LABELS, options, SEVERITY_LABELS, type IncidentKind, type IncidentReport, type IncidentSeverity } from "./api";

/** persona-fx-machines F13: a staff form picks a machine or room by name from its scoped list. */
export type LinkPicker = { id: number; label: string };

export const LINK_KEYS = ["machine_id", "room_id", "event_id", "loan_id", "booking_id"] as const;
type LinkKey = (typeof LINK_KEYS)[number];
const LINK_LABELS: Record<LinkKey, string> = {
  machine_id: t`Machine number`, room_id: t`Room number`, event_id: t`Event number`, loan_id: t`Loan number`, booking_id: t`Booking number`,
};

const PICKER_LABELS: Partial<Record<LinkKey, string>> = {
  get machine_id() { return t({ id: "incidents.fields.machine", message: "Machine" }); },
  get room_id() { return t({ id: "incidents.fields.room", message: "Room" }); },
};

export type IncidentDraft = {
  // F13: no preset severity; the reporter must choose one ("" blocks the submit).
  kind: IncidentKind; severity: IncidentSeverity | ""; title: string; description: string; location: string; occurredAt: string;
  links: Record<LinkKey, string>;
};
export const emptyDraft = (): IncidentDraft => ({ kind: "incident", severity: "", title: "", description: "", location: "",
  occurredAt: "", links: { machine_id: "", room_id: "", event_id: "", loan_id: "", booking_id: "" } });

/** The draft as the API reads it: blanks dropped, the local time as an instant, link numbers as ids. */
export function draftBody(draft: IncidentDraft): IncidentReport {
  const body: IncidentReport = { kind: draft.kind, severity: draft.severity as IncidentSeverity, title: draft.title.trim() };
  if (draft.description.trim()) body.description = draft.description.trim();
  if (draft.location.trim()) body.location = draft.location.trim();
  if (draft.occurredAt) body.occurred_at = instantOrText(draft.occurredAt);
  for (const key of LINK_KEYS) {
    const id = readTypedNumber(draft.links[key]);
    if (id.state === "number") body[key] = id.value;
  }
  return body;
}

/** line-web-04b-r5: a link number that is not a whole number ("1.5", "12a") stops the report; it is never cut to digits. */
export const unreadableLink = (draft: IncidentDraft, key: LinkKey) => readTypedNumber(draft.links[key]).state === "unreadable";
export const linksReadable = (draft: IncidentDraft) => LINK_KEYS.every(key => !unreadableLink(draft, key));

/** The fields a member report and a staff record share; `extra` adds the staff-only ones. `errorOn` (UX-B) is a
 *  placed 400's message for an API field name, shown on that field. */
export function IncidentFields({ draft, onChange, extra, linkHint, errorOn = () => undefined, pickers = {} }: {
  draft: IncidentDraft; onChange: (patch: Partial<IncidentDraft>) => void; extra?: ReactNode; linkHint: string;
  errorOn?: (name: string) => string | undefined; pickers?: Partial<Record<LinkKey, LinkPicker[]>>;
}) {
  const link = (key: LinkKey, value: string) => onChange({ links: { ...draft.links, [key]: value } });
  return <div className="grid gap-4">
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t({ id: "incidents.fields.type", message: "Type" })} error={errorOn("kind")}>
        <select className="desk-input" value={draft.kind} onChange={event => onChange({ kind: event.target.value as IncidentKind })}>
          {options(KIND_LABELS).map(row => <option key={row.value} value={row.value}>{row.label}</option>)}
        </select>
      </Field>
      <Field label={t`How serious`} error={errorOn("severity")}>
        <select className="desk-input" required value={draft.severity} onChange={event => onChange({ severity: event.target.value as IncidentSeverity })}>
          <option value="" disabled>{t({ id: "incidents.fields.severityChoose", message: "Choose how serious" })}</option>
          {options(SEVERITY_LABELS).map(row => <option key={row.value} value={row.value}>{row.label}</option>)}
        </select>
      </Field>
    </div>
    <Field label={t`Short summary`} error={errorOn("title")} hint={draft.kind === "near_miss" ? t`For example: "Guard left open on the bandsaw".` : undefined}>
      <input className="desk-input" required maxLength={200} value={draft.title} onChange={event => onChange({ title: event.target.value })} />
    </Field>
    <Field label={t`Details (optional)`} error={errorOn("description")}>
      <textarea className="desk-input min-h-24" maxLength={5000} value={draft.description}
        onChange={event => onChange({ description: event.target.value })} />
    </Field>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Where (optional)`} error={errorOn("location")}>
        <input className="desk-input" maxLength={200} value={draft.location} onChange={event => onChange({ location: event.target.value })} />
      </Field>
      <Field label={t`When (optional)`} error={errorOn("occurred_at")} hint={t`Leave blank for now.`}>
        <DateBox className="desk-input" type="datetime-local" value={draft.occurredAt} onChange={event => onChange({ occurredAt: event.target.value })} />
      </Field>
    </div>
    {extra}
    {/* A refused or unreadable link number opens the section so its message is seen. */}
    <details className="rounded-xl border border-line bg-panel p-3" open={LINK_KEYS.some(key => errorOn(key) || unreadableLink(draft, key)) || undefined}>
      <summary className="cursor-pointer text-sm font-semibold">{t`Link it to a record (optional)`}</summary>
      <p className="mt-2 text-xs text-muted">{linkHint}</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {LINK_KEYS.map(key => { const choices = pickers[key]; return choices ? <Field key={key} label={PICKER_LABELS[key] ?? LINK_LABELS[key]} error={errorOn(key)}>
          <select className="desk-input" value={draft.links[key]} onChange={event => link(key, event.target.value)}>
            <option value="">{t({ id: "incidents.fields.linkNone", message: "None" })}</option>
            {choices.map(row => <option key={row.id} value={String(row.id)}>{row.label}</option>)}
          </select></Field>
          : <Field key={key} label={LINK_LABELS[key]} error={unreadableLink(draft, key) ? t`Enter a whole number.` : errorOn(key)}>
          <input className="desk-input" inputMode="numeric" pattern="[0-9]*" value={draft.links[key]}
            onChange={event => link(key, event.target.value)} />
        </Field>; })}
      </div>
    </details>
  </div>;
}
