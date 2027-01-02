import { t } from "@lingui/core/macro";
import { Field } from "../../../components/ui";
import { useSaveBillingSettings } from "./plansApi";
import { useServerDraft } from "../../../lib/useServerDraft";
import { toast } from "../../../components/ui/toastStore";

type Wording = { subject?: string; body?: string };
export type BillingNoticeTemplates = Partial<Record<"tenant" | "operator", Record<string, Wording>>>;
const audiences = ["tenant", "operator"] as const;
const kinds = ["issued", "paid", "voided", "due_soon", "overdue"] as const;
const labels = () => ({ issued: t`Invoice issued`, paid: t`Payment receipt`, voided: t`Invoice voided`,
  due_soon: t`Due soon`, overdue: t`Overdue` });

const fields = ["subject", "body"] as const;
/** One key per text (`tenant.issued.subject`), so a colleague's change to another text is never put back (screens-02b-r3 F2). */
const texts = (templates: BillingNoticeTemplates): Record<string, string> => Object.fromEntries(audiences.flatMap(audience => kinds.flatMap(kind =>
  fields.map(field => [`${audience}.${kind}.${field}`, templates[audience]?.[kind]?.[field] ?? ""]))));

export function BillingNoticeTemplatesEditor({ templates }: { templates: BillingNoticeTemplates }) {
  const { value: draft, set: setDraft, saved, edited: dirty } = useServerDraft(texts(templates));
  const save = useSaveBillingSettings();
  return <form className="grid gap-3" aria-label={t`Hosting notice wording`} onSubmit={event => {
    event.preventDefault();
    const notice_templates: BillingNoticeTemplates = {};
    for (const audience of audiences) for (const kind of kinds) for (const field of fields) {
      const text = draft[`${audience}.${kind}.${field}`];
      if (text.trim()) ((notice_templates[audience] ??= {})[kind] ??= {})[field] = text;
    }
    save.mutate({ notice_templates }, { onSuccess: () => { saved(draft); toast(t`Hosting notice wording saved.`); } });
  }}>
    <h3 className="title-section">{t`Hosting notice wording`}</h3>
    <p className="text-sm text-muted">{t`Platform wording for space billing contacts and platform operators. Leave a field empty to use the built-in wording.`}</p>
    <p className="text-sm text-muted">{t`Available invoice placeholders:`} <code>{"{number}, {kind}, {amount}, {currency}, {due_on}"}</code></p>
    {audiences.map(audience => <fieldset key={audience} className="grid gap-3 rounded-lg border border-line p-3">
      <legend>{audience === "tenant" ? t`Space billing contacts` : t`Platform operators`}</legend>
      {kinds.map(kind => <details key={kind}>
        <summary className="min-h-11 cursor-pointer py-2">{labels()[kind]}</summary>
        {fields.map(field => {
          const label = field === "subject" ? t`Subject` : t`Message`;
          return <Field key={field} label={`${labels()[kind]}: ${label}`}>
            <textarea className="desk-input" rows={field === "subject" ? 1 : 3}
              maxLength={field === "subject" ? 200 : 10000} value={draft[`${audience}.${kind}.${field}`]}
              onChange={event => { setDraft(current => ({ ...current, [`${audience}.${kind}.${field}`]: event.target.value })); }} />
          </Field>;
        })}
      </details>)}
    </fieldset>)}
    {save.error ? <p role="alert">{save.error.message}</p> : null}
    <button type="submit" className="desk-button w-fit" disabled={!dirty || save.isPending}>{t`Save hosting notice wording`}</button>
  </form>;
}
