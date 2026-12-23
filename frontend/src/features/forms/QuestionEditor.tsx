import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
import { ConditionEditor } from "./ConditionEditor";
import { filePurposeLabel, questionBoundLabel } from "./questionLabels";
import { EXTRA_TYPES, PROFILE_KEYS, TRAVEL_MODES, type FormContext, type Question } from "./types";
import { ExtraQuestionEditor } from "./ExtraQuestionEditor";
import { QuizQuestionEditor } from "./QuizQuestionEditor";
import { PrintableToggle } from "./PrintableToggle";

function CurrencyCodes({ values, onChange }: { values: string[]; onChange: (values: string[]) => void }) {
  const [draft, setDraft] = useState("");
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const needsCode = values.length === 0;
  useEffect(() => {
    input.current?.setCustomValidity(needsCode ? t`Add at least one currency code.` : "");
  }, [needsCode]);
  const code = draft.trim().toUpperCase();
  const canAdd = /^[A-Z]{3}$/.test(code) && !values.includes(code);
  const add = () => { if (canAdd) { onChange([...values, code]); setDraft(""); } };
  return <div className="grid gap-2">
    <label htmlFor={id} className="text-sm">{t`Currency code`}</label>
    <div className="flex gap-2">
      <input id={id} ref={input} className="desk-input min-w-0 w-full" value={draft} maxLength={3} required={!values.length}
        onChange={event => setDraft(event.target.value)} onKeyDown={event => {
          if (event.key === "Enter" && draft) { event.preventDefault(); add(); }
        }} />
      <button className="desk-button" type="button" disabled={!canAdd} onClick={add}>{t`Add currency`}</button>
    </div>
    <ul className="flex flex-wrap gap-2">{values.map(value => <li key={value}>
      <button className="desk-button" type="button" aria-label={t`Remove currency ${value}`}
        onClick={() => { document.getElementById(id)?.focus(); onChange(values.filter(item => item !== value)); }}>{value} ×</button>
    </li>)}</ul>
  </div>;
}

export function QuestionEditor({ question: q, earlier, onChange, context, memberCard = false, quiz = false }: { question: Question; earlier: Question[]; onChange: (q: Question) => void; context?: FormContext; memberCard?: boolean; quiz?: boolean }) {
  const update = (patch: Partial<Question>) => onChange({ ...q, ...patch });
  const filePurpose = q.file ? filePurposeLabel(q.file.purpose) : "";
  const extra = (EXTRA_TYPES as readonly string[]).includes(q.type) && q.type !== "dropdown";
  const compound = ["money", "file", "itinerary"].includes(q.type) || extra;
  const financeFile = q.type === "file" && q.file?.purpose !== "stage_form_file";
  return <div className="grid gap-3">
    <label className="grid gap-1 text-sm">{t`Question label`}<input className="desk-input" required maxLength={200} value={q.label} onChange={e => update({ label: e.target.value })} /></label>
    <div className="grid gap-3 sm:grid-cols-2">{(["help", "placeholder"] as const).map(key => <label key={key} className="grid gap-1 text-sm">{key === "help" ? t`Help text` : t`Placeholder`}<input className="desk-input" maxLength={500} value={q[key] ?? ""} onChange={e => update({ [key]: e.target.value })} /></label>)}</div>
    <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={q.required ?? false} onChange={e => update({ required: e.target.checked })} />{t`Required`}</label>
    {quiz ? null : <label className="grid gap-1 text-sm">{t`Visibility`}<select className="desk-input" value={q.visibility ?? "member"} onChange={e => update({ visibility: e.target.value as "member" | "server" })}><option value="member">{t`Member answers`}</option><option value="server">{t`Server-generated metadata`}</option></select></label>}
    {quiz ? null : !compound ? <label className="grid gap-1 text-sm">{t`Saved details mapping`}<select className="desk-input" value={q.profile_field_key ?? ""} onChange={e => update({ profile_field_key: e.target.value || undefined })}><option value="">{t`Do not map`}</option>{PROFILE_KEYS.filter(key => context !== "stage" || !["date_of_birth", "age_at_event"].includes(key)).map(key => <option key={key}>{key}</option>)}</select></label> : <p className="text-sm text-muted">{t`These event-specific details cannot be saved to a member’s account.`}</p>}
    {quiz ? null : <p className="text-xs text-muted">{t`The server checks compatible question types. Mapping never shares a member's other saved details.`}</p>}
    {quiz ? null : <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" disabled={financeFile} checked={q.sensitive ?? false} onChange={e => update({ sensitive: e.target.checked, ...(e.target.checked ? { disclosure: { organizer: false, reviewer: false, judge: false }, printable: undefined } : {}) })} />{t`Sensitive answer`}</label>}
    {q.sensitive && !quiz ? <p className="text-sm text-muted">{t`Only you and finance can see this answer.`}</p> : null}
    {memberCard ? <PrintableToggle question={q} onChange={printable => update({ printable: printable || undefined })} /> : null}
    <ExtraQuestionEditor question={q} onChange={onChange} />
    {q.type === "money" ? <fieldset className="grid gap-3 sm:grid-cols-2"><legend className="text-sm font-semibold">{t`Money`}</legend>
      <CurrencyCodes values={q.money?.currencies ?? []} onChange={currencies => update({ money: { ...q.money, currencies } })} />
      {(["min_minor", "max_minor"] as const).map(key => <label key={key} className="grid gap-1 text-sm">{key === "min_minor" ? t`Minimum in minor units` : t`Maximum in minor units`}<input className="desk-input" type="number" min={0} max={Number.MAX_SAFE_INTEGER} step={1} value={q.money?.[key] ?? ""} onChange={e => update({ money: { currencies: [], ...q.money, [key]: e.target.value === "" ? undefined : Number(e.target.value) } })} /></label>)}
    </fieldset> : null}
    {q.type === "file" ? <fieldset className="grid gap-3 sm:grid-cols-2"><legend className="text-sm font-semibold">{t`Files`}</legend><p className="text-sm text-muted sm:col-span-2">{t`File purpose: ${filePurpose}. The current form determines the upload policy.`}</p>
      {(["max_files", "max_bytes_each"] as const).map(key => <label key={key} className="grid gap-1 text-sm">{key === "max_files" ? t`Maximum files` : t`Maximum bytes per file`}<input className="desk-input" type="number" min={1} max={key === "max_files" ? 5 : 10485760} step={1} value={q.file?.[key] ?? ""} onChange={e => { if (q.file) update({ file: { ...q.file, [key]: Number(e.target.value) } }); }} /></label>)}
    </fieldset> : null}
    {q.type === "itinerary" ? <fieldset className="flex flex-wrap gap-3"><legend className="text-sm font-semibold">{t`Travel modes`}</legend>{TRAVEL_MODES.map(mode => <label key={mode} className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={q.itinerary?.modes.includes(mode) ?? false} onChange={e => update({ itinerary: { modes: e.target.checked ? [...q.itinerary?.modes ?? [], mode] : q.itinerary?.modes.filter(item => item !== mode) ?? [] } })} />{mode}</label>)}</fieldset> : null}
    {!compound && !["age_at_event", "date_of_birth", "dropdown", "time"].includes(q.type) ? <div className="grid gap-3 sm:grid-cols-2">{(["max_length", "min_length", "min", "max", "min_selections", "max_selections", "other_max_length"] as const).filter(key => q.type === "number" ? ["min", "max"].includes(key) : ["single_choice", "multi_choice"].includes(q.type) ? key.includes("selections") || key === "other_max_length" : key.includes("length")).map(key => <label key={key} className="grid gap-1 text-sm">{questionBoundLabel(key)}<input className="desk-input" type="number" value={q.bounds?.[key] ?? ""} onChange={e => update({ bounds: { ...q.bounds, [key]: e.target.value === "" ? undefined : Number(e.target.value) } })} /></label>)}</div> : null}
    {["single_choice", "multi_choice", "dropdown"].includes(q.type) ? <fieldset className="grid gap-2"><legend className="text-sm font-semibold">{t`Stable options`}</legend>{q.options?.map((option, index) => <div key={option.id} className="flex flex-wrap items-center gap-2"><label className="grid flex-1 gap-1 text-sm">{t`Option ${ph({ number: index + 1 })}`}<input className="desk-input" value={option.label} onChange={e => update({ options: q.options?.map((item, i) => i === index ? { ...item, label: e.target.value } : item) })} /></label><label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" aria-label={t`Other text for option ${ph({ number: index + 1 })}`} checked={option.other ?? false} onChange={e => update({ options: q.options?.map((item, i) => i === index ? { ...item, other: e.target.checked } : { ...item, other: false }) })} />{t`Other text`}</label><button type="button" className="desk-button" aria-label={t`Remove option ${ph({ number: index + 1 })}`} onClick={event => {
      const fieldset = event.currentTarget.closest("fieldset");
      fieldset?.querySelector<HTMLButtonElement>("[data-add-option]")?.focus();
      update({ options: q.options?.filter((_, i) => i !== index) });
    }}>{t`Remove option`}</button></div>)}<button className="desk-button" type="button" data-add-option onClick={() => update({ options: [...q.options ?? [], { id: `option-${crypto.randomUUID()}`, label: t`New option` }] })}>{t`Add option`}</button></fieldset> : null}
    {quiz ? <QuizQuestionEditor question={q} onChange={onChange} /> : null}
    {quiz ? null : <fieldset disabled={q.sensitive} className="flex flex-wrap gap-4"><legend className="mb-1 text-sm font-semibold">{t`Answer disclosure`}</legend>{(["organizer", "reviewer", "judge"] as const).map(key => <label key={key} className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={q.disclosure?.[key] ?? key === "organizer"} onChange={e => update({ disclosure: { organizer: true, reviewer: false, judge: false, ...q.disclosure, [key]: e.target.checked } })} />{key}</label>)}</fieldset>}
    {!["age_at_event", "date_of_birth"].includes(q.type) ? <ConditionEditor value={q.show_if} earlier={earlier} onChange={show_if => update({ show_if })} /> : <p className="text-sm text-muted">{t`Age and date of birth cannot control admission or other questions.`}</p>}
  </div>;
}
