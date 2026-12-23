// The Fields panel: every merge field a card can print, grouped, each chip showing the value for the person being previewed.
// Click a chip to add a data-field layer on the side you are editing; with one plain text layer selected a second button
// inserts the field into that text. Opt-in fields (blood group, emergency contact) say they print only for holders who agreed.
import { ph, t } from "@lingui/core/macro";
import { Lock } from "lucide-react";

import { fieldsFor } from "./dataFields";
import { newLayer } from "./designDocument";
import { selectedLayers } from "./selection";
import type { PanelProps } from "./studioRegistry/types";

const GROUPS: { id: string; title: () => string; keys: string[] }[] = [
  { id: "identity", title: () => t`Identity`, keys: ["name", "first_name", "last_name", "role", "title", "team", "email"] },
  { id: "membership", title: () => t`Membership`, keys: ["number", "plan", "unit", "unit_code", "units", "level1", "level2", "level3", "level4",
    "roles", "machine_scope", "valid_until", "member_since", "issued_on", "certifications"] },
  { id: "event", title: () => t`Event and ticket`, keys: ["event", "track", "crew_kind", "programme", "date", "time", "venue", "price", "order", "ticket_type", "seat", "zone"] },
  { id: "space", title: () => t`Space`, keys: ["space", "organisation", "verify_url"] },
  { id: "optin", title: () => t`Opt-in (holder consent)`, keys: ["blood_group", "emergency_contact"] },
];
const OPT_IN = new Set(["blood_group", "emergency_contact"]);
/** Certificate mode (decision 998): the same panel, grouped for what a certificate prints. */
const CERTIFICATE_GROUPS: typeof GROUPS = [
  { id: "recipient", title: () => t`Recipient`, keys: ["recipient", "first_name", "last_name"] },
  { id: "certificate-event", title: () => t`Event and award`, keys: ["event", "event_date", "issue_date", "organisation", "role", "kind", "award",
    "place", "hours", "achievement"] },
  { id: "certificate-number", title: () => t`Number and verification`, keys: ["serial", "serial_short", "verify_url"] },
];

export function FieldsPanel({ design, document, sideName, selection, editing, values, readOnly }: PanelProps) {
  const side = document[sideName];
  const certificate = design.domain === "certificate" && Boolean(design.fields);
  const available = design.fields ?? fieldsFor(design.answer_fields, design.domain === "certificate" ? undefined : design.domain);
  const byKey = new Map(available.map((field) => [field.key, field]));
  const groupList = certificate ? CERTIFICATE_GROUPS : GROUPS;
  const answerKeys = new Set(design.answer_fields?.map((field) => field.key));
  const answers = certificate ? [] : available.filter((field) => answerKeys.has(field.key));
  const target = selection.length === 1 ? selectedLayers(side, selection)[0] : undefined;
  const insertable = target && target.kind === "text" && !target.spans?.length && !target.locked ? target : undefined;
  const add = (key: string) => editing.add(newLayer("data_field", side, document.stock, { field: key, text: `{{${key}}}` }));
  const insert = (key: string) => insertable && editing.patchOne(insertable.id, { text: `${insertable.text ?? ""}{{${key}}}` });
  const groups = [...groupList.map((group) => ({ ...group, fields: group.keys.flatMap((key) => (byKey.has(key) ? [byKey.get(key)!] : [])) })),
    { id: "answers", title: () => t`Programme answers`, keys: [], fields: answers }].filter((group) => group.fields.length);
  return <section className="grid gap-4" aria-label={t`Fields`}>
    <p className="text-xs text-muted">{certificate ? t`Click a field to add it to the certificate. Each shows the value for the recipient you are previewing.`
      : sideName === "front" ? t`Click a field to add it to the front. Each shows the value for the person you are previewing.`
        : t`Click a field to add it to the back. Each shows the value for the person you are previewing.`}</p>
    {groups.map((group) => <section key={group.id} className="grid gap-1" aria-labelledby={`card-fields-${group.id}`}>
      <h3 id={`card-fields-${group.id}`} className="text-xs font-semibold text-muted">{group.title()}</h3>
      {group.id === "optin" ? <p className="flex items-start gap-1 text-xs text-muted"><Lock size={12} aria-hidden="true" className="mt-0.5 shrink-0" />
        {t`These print only for holders who agreed to share them. The preview never shows a real person's.`}</p> : null}
      <ul className="grid gap-1">
        {group.fields.map((field) => <li key={field.key} className="flex items-stretch gap-1">
          <button type="button" disabled={readOnly} onClick={() => add(field.key)}
            className="desk-button-ghost min-h-11 min-w-0 flex-1 justify-between gap-2 text-left">
            <span className="min-w-0 truncate text-sm text-ink">{field.label}</span>
            <span className="min-w-0 max-w-[45%] truncate text-xs text-muted">{OPT_IN.has(field.key) ? t`Sample` : values[field.key] || t`(empty)`}</span>
          </button>
          {insertable ? <button type="button" disabled={readOnly} className="desk-button-ghost min-h-11 px-2 text-xs"
            aria-label={t`Insert ${ph({ fieldLabel: field.label })} into the selected text`} onClick={() => insert(field.key)}>{t`Insert`}</button> : null}
        </li>)}
      </ul>
    </section>)}
  </section>;
}
