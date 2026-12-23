import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Field } from "../../../components/ui";
import { useSaveBillingSettings } from "./plansApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type Wording = { subject?: string; body?: string };
export type BillingNoticeTemplates = Partial<Record<"tenant" | "operator", Record<string, Wording>>>;
const kinds = ["issued", "paid", "voided", "due_soon", "overdue"] as const;
const labels = () => ({ issued: t`Invoice issued`, paid: t`Payment receipt`, voided: t`Invoice voided`,
  due_soon: t`Due soon`, overdue: t`Overdue` });

export function BillingNoticeTemplatesEditor({ templates }: { templates: BillingNoticeTemplates }) {
  const [draft, setDraft] = useState(templates);
  const save = useSaveBillingSettings();
  const [dirty, setDirty] = useState(false);
  return <form className="grid gap-3" aria-label={t`Hosting notice wording`} onSubmit={event => {
    event.preventDefault();
    const notice_templates = Object.fromEntries(Object.entries(draft).map(([audience, entries]) => [audience,
      Object.fromEntries(Object.entries(entries).map(([kind, fields]) => [kind,
        Object.fromEntries(Object.entries(fields).filter(([, value]) => value?.trim()))]))]));
    save.mutate({ notice_templates }, { onSuccess: () => setDirty(false) });
  }}>
    <h3 className="title-section">{t`Hosting notice wording`}</h3>
    <p className="text-sm text-muted">{t`Platform wording for space billing contacts and platform operators. Leave a field empty to use the built-in wording.`}</p>
    <p className="text-sm text-muted">{t`Available invoice placeholders:`} <code>{"{number}, {kind}, {amount}, {currency}, {due_on}"}</code></p>
    {(["tenant", "operator"] as const).map(audience => <fieldset key={audience} className="grid gap-3 rounded-lg border border-line p-3">
      <legend>{audience === "tenant" ? t`Space billing contacts` : t`Platform operators`}</legend>
      {kinds.map(kind => <details key={kind}>
        <summary className="min-h-11 cursor-pointer py-2">{labels()[kind]}</summary>
        {(["subject", "body"] as const).map(field => {
          const label = field === "subject" ? t`Subject` : t`Message`;
          return <Field key={field} label={`${labels()[kind]}: ${label}`}>
            <textarea className="desk-input" rows={field === "subject" ? 1 : 3}
              maxLength={field === "subject" ? 200 : 10000} value={draft[audience]?.[kind]?.[field] ?? ""}
              onChange={event => { setDirty(true); setDraft(current => ({ ...current, [audience]: { ...current[audience],
                [kind]: { ...current[audience]?.[kind], [field]: event.target.value } } })); }} />
          </Field>;
        })}
      </details>)}
    </fieldset>)}
    {save.error ? <p role="alert">{save.error.message}</p> : null}
    {save.isSuccess && !dirty ? <LiveStatus>{t`Saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button w-fit" disabled={!dirty || save.isPending}>{t`Save hosting notice wording`}</button>
  </form>;
}
