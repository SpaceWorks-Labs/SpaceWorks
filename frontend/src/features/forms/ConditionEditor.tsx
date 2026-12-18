import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Field } from "../../components/ui";
import { conditionOpLabel } from "./questionLabels";
import type { Condition, Question } from "./types";

const NUMERIC = ["number", "linear_scale", "rating"];
/** Comparisons that order values: numbers, scales, and dates/times (ISO text sorts correctly). */
const ORDERED = [...NUMERIC, "date", "time"];

export function ConditionEditor({ value, earlier, onChange }: { value?: Condition; earlier: Question[]; onChange: (value?: Condition) => void }) {
  const eligible = earlier.filter(q => !q.sensitive && !["age_at_event", "date_of_birth", "grid_single", "grid_multi", "signature"].includes(q.type));
  return <fieldset className="grid gap-2 rounded-xl border border-line p-3"><legend className="text-sm font-semibold">{t`Show this question when`}</legend>
    {value ? <ConditionNode value={value} earlier={eligible} depth={1} total={countClauses(value)} onChange={onChange} /> : <button className="desk-button justify-self-start" type="button" disabled={!eligible.length} onClick={() => onChange({ all: [{ field_id: eligible[0].id, op: "is_set" }] })}>{t`Add condition`}</button>}
    {value ? <button className="desk-button justify-self-start" type="button" onClick={() => onChange(undefined)}>{t`Always show`}</button> : null}
  </fieldset>;
}
function conditionNumbers(raw: string, multiple: boolean) {
  const parts = (multiple ? raw.split(",") : [raw]).map(part => part.trim());
  return parts.every(part => /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/.test(part) && Number.isFinite(Number(part))) ? parts.map(Number) : null;
}

function NumericValue({ value, multiple, onChange }: { value: unknown; multiple: boolean; onChange: (value: number | number[]) => void }) {
  const formatted = Array.isArray(value) ? value.join(",") : String(value ?? "");
  const [draft, setDraft] = useState<string>();
  const raw = draft ?? formatted;
  const parseable = conditionNumbers(raw, multiple) !== null;
  const error = raw && !parseable ? t`Enter a valid number for each value.` : undefined;
  return <Field label={multiple ? t`Values (comma separated)` : t`Value`} error={error}>
    <input className="desk-input" inputMode={multiple ? "text" : "decimal"} value={raw} onChange={event => {
      const next = event.target.value;
      setDraft(next);
      const values = conditionNumbers(next, multiple);
      if (values) onChange(multiple ? values : values[0]);
    }} onBlur={() => { if (parseable) setDraft(undefined); }} />
  </Field>;
}

function countClauses(value: Condition): number { return "field_id" in value ? 1 : ("all" in value ? value.all : value.any).reduce((sum, child) => sum + countClauses(child), 0); }
function ConditionNode({ value, earlier, depth, total, onChange }: { value: Condition; earlier: Question[]; depth: number; total: number; onChange: (value?: Condition) => void }) {
  if ("field_id" in value) {
    const type = earlier.find(q => q.id === value.field_id)?.type;
    const numeric = NUMERIC.includes(type ?? "");
    const parse = (input: string) => type === "yes_no" ? input === "true" : input;
    const ops = ["eq", "ne", "in", "contains", "is_set", ...(ORDERED.includes(type ?? "") ? ["gt", "gte", "lt", "lte"] : [])];
    return <div className="grid gap-2 rounded-lg border border-line p-2 sm:grid-cols-3">
      <label className="grid gap-1 text-sm">{t`Earlier question`}<select className="desk-input" value={value.field_id} onChange={e => onChange({ field_id: e.target.value, op: "is_set" })}>{earlier.map(q => <option key={q.id} value={q.id}>{q.label}</option>)}</select></label>
      <label className="grid gap-1 text-sm">{t`Comparison`}<select className="desk-input" value={value.op} onChange={e => onChange({ ...value, op: e.target.value as typeof value.op, value: e.target.value === "is_set" ? true : e.target.value === "in" ? [] : "" })}>{ops.map(op => <option key={op} value={op}>{conditionOpLabel(op)}</option>)}</select></label>
      {value.op === "is_set" ? <label className="grid gap-1 text-sm">{t`Answer state`}<select className="desk-input" value={value.value === false ? "false" : "true"} onChange={e => onChange({ ...value, value: e.target.value === "true" })}><option value="true">{t`Answered`}</option><option value="false">{t`Not answered`}</option></select></label> : numeric ? <NumericValue key={`${value.field_id}:${value.op}`} value={value.value} multiple={value.op === "in"} onChange={next => onChange({ ...value, value: next })} /> : <label className="grid gap-1 text-sm">{value.op === "in" ? t`Values (comma separated)` : t`Value`}<input className="desk-input" value={Array.isArray(value.value) ? value.value.join(",") : String(value.value ?? "")} onChange={e => onChange({ ...value, value: value.op === "in" ? e.target.value.split(",").map(item => parse(item.trim())) : parse(e.target.value) })} /></label>}
      <button className="desk-button justify-self-start" type="button" onClick={() => onChange(undefined)}>{t`Remove condition`}</button>
    </div>;
  }
  const group = "all" in value ? "all" : "any";
  const children = "all" in value ? value.all : value.any;
  const commit = (next: Condition[]) => onChange(next.length ? group === "all" ? { all: next } : { any: next } : undefined);
  return <fieldset className="grid gap-2 rounded-lg border border-line p-2"><legend className="text-xs">{t`Condition group · level ${depth}`}</legend>
    <label className="grid gap-1 text-sm">{t`Match`}<select className="desk-input" value={group} onChange={e => onChange(e.target.value === "all" ? { all: children } : { any: children })}><option value="all">{t`All conditions`}</option><option value="any">{t`Any condition`}</option></select></label>
    {children.map((child, index) => <ConditionNode key={index} value={child} earlier={earlier} depth={depth + 1} total={total} onChange={next => commit(next ? children.map((item, i) => i === index ? next : item) : children.filter((_, i) => i !== index))} />)}
    <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={total >= 20 || !earlier.length || depth >= 3} onClick={() => commit([...children, { field_id: earlier[0].id, op: "is_set" }])}>{t`Add comparison`}</button>{depth < 2 ? <button className="desk-button" type="button" disabled={total >= 20 || !earlier.length} onClick={() => commit([...children, { any: [{ field_id: earlier[0].id, op: "is_set" }] }])}>{t`Add nested group`}</button> : null}</div>
  </fieldset>;
}
