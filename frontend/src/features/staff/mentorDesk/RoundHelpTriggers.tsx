import { ph, t } from "@lingui/core/macro";
import { Field } from '../../../components/ui'
import { SetupText } from './setupFields'

export interface HelpTrigger { key: string; question_id: string; op: 'eq' | 'contains'; value: string | boolean; type_key: string }
type Named = { key: string; label: string }

/** Pick by name where the names are known; a stored key that is no longer offered stays visible. */
function NamedKey({ label, value, rows, onChange }: { label: string; value: string; rows: Named[]; onChange: (value: string) => void }) {
  if (!rows.length) return <SetupText label={label} value={value} onChange={onChange} required />
  return <Field label={label}><select className="desk-input min-h-11" required value={value} onChange={event => onChange(event.target.value)}>
    <option value="">{t`Choose one`}</option>
    {value && !rows.some(row => row.key === value) ? <option value={value}>{value}</option> : null}
    {rows.map(row => <option key={row.key} value={row.key}>{row.label}</option>)}</select></Field>
}
export function RoundHelpTriggers({ rules, onChange, questions = [], categories = [] }: {
  rules: HelpTrigger[]; onChange: (rules: HelpTrigger[]) => void; questions?: Named[]; categories?: Named[]
}) {
  const update = (index: number, fields: Partial<HelpTrigger>) => onChange(rules.map((rule, i) => i === index ? { ...rule, ...fields } : rule))
  return <fieldset className="grid gap-4"><legend className="mb-2 font-semibold">{t`Conditional help requests`}</legend>
    <p className="text-sm text-muted">{t`Choose a question of this round's form. A matching answer opens one help request in the chosen category.`}</p>
    {rules.map((rule, index) => <div key={index} className="grid gap-3 rounded-xl border border-line p-4">
      <SetupText label={t`Trigger ${ph({ number: index + 1 })} key`} value={rule.key} onChange={key => update(index, { key })} required />
      <NamedKey label={questions.length ? t`Trigger ${ph({ number: index + 1 })} question` : t`Trigger ${ph({ number: index + 1 })} question ID`} value={rule.question_id} rows={questions} onChange={question_id => update(index, { question_id })} />
      <Field label={t`Trigger ${ph({ number: index + 1 })} match`}><select className="desk-input min-h-11" value={rule.op} onChange={event => update(index, { op: event.target.value as HelpTrigger['op'] })}><option value="eq">{t`Equals`}</option><option value="contains">{t`Selected choices contain`}</option></select></Field>
      <Field label={t`Trigger ${ph({ number: index + 1 })} answer type`}><select className="desk-input min-h-11" value={typeof rule.value} onChange={event => update(index, { value: event.target.value === 'boolean' ? true : '' })}><option value="boolean">{t`Yes/no`}</option><option value="string">{t`Text or choice key`}</option></select></Field>
      {typeof rule.value === 'boolean' ? <Field label={t`Trigger ${ph({ number: index + 1 })} answer`}><select className="desk-input min-h-11" value={String(rule.value)} onChange={event => update(index, { value: event.target.value === 'true' })}><option value="true">{t`Yes`}</option><option value="false">{t`No`}</option></select></Field>
        : <SetupText label={t`Trigger ${ph({ number: index + 1 })} answer`} value={rule.value} onChange={value => update(index, { value })} required />}
      <NamedKey label={categories.length ? t`Trigger ${ph({ number: index + 1 })} help category` : t`Trigger ${ph({ number: index + 1 })} help category key`} value={rule.type_key} rows={categories} onChange={type_key => update(index, { type_key })} />
      <button type="button" className="desk-button min-h-11" onClick={() => onChange(rules.filter((_, i) => i !== index))}>{t`Remove trigger ${ph({ number: index + 1 })}`}</button>
    </div>)}
    <button type="button" className="desk-button min-h-11" disabled={rules.length >= 10} onClick={() => onChange([...rules, { key: '', question_id: '', op: 'eq', value: true, type_key: '' }])}>{t`Add help trigger`}</button>
  </fieldset>
}
