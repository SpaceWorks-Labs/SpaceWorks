import { ph, t } from "@lingui/core/macro";
import { useId } from "react";

import { OptionalNumberInput } from "../../../components/ui/NumberInput";
import { wireFieldErrors } from "../fieldErrorWiring";

import type { EligibilityChoices, EligibilityRule } from "./eligibilityApi";

export const AUDIENCE_LABELS: Record<string, () => string> = {
  public: () => t`Anyone`, signed_in: () => t`Anyone signed in`, members: () => t`Members of this space`,
  plans: () => t`Members on a plan`, units: () => t`Members in a unit`, smart_group: () => t`A smart group of members`,
  organisation: () => t`People in an organisation`, certified_for: () => t`Members with a certification`,
  staff: () => t`Staff only`, invite: () => t`Invited people only`,
};
const AUDIENCES = Object.keys(AUDIENCE_LABELS);
const EMPTY: EligibilityChoices = { plans: [], units: [], smart_groups: [], organisations: [], certifications: [] };

type Picker = { audience: string; key: "plan_ids" | "unit_ids" | "organisation_ids" | "certification_type_ids" | "smart_group_id";
  list: keyof EligibilityChoices; label: () => string; none: () => string };
const PICKERS: Picker[] = [
  { audience: "plans", key: "plan_ids", list: "plans", label: () => t`Plans`, none: () => t`Choose at least one plan.` },
  { audience: "units", key: "unit_ids", list: "units", label: () => t`Units`, none: () => t`Choose at least one unit.` },
  { audience: "smart_group", key: "smart_group_id", list: "smart_groups", label: () => t`Smart group`, none: () => t`Choose a group` },
  { audience: "organisation", key: "organisation_ids", list: "organisations", label: () => t`Organisations`,
    none: () => t`Nothing ticked means the organisation that runs this space.` },
  { audience: "certified_for", key: "certification_type_ids", list: "certifications", label: () => t`Certifications`, none: () => t`Choose at least one certification.` },
];

const outside = (value: number | null | undefined, min: number, max: number) => value != null && !(Number.isInteger(value) && value >= min && value <= max);
const ageProblem = (rule: EligibilityRule) => outside(rule.min_age, 1, 120) ? t`Enter a whole number from 1 to 120, or empty the box.` : undefined;
const leadProblem = (rule: EligibilityRule) => outside(rule.member_priority_days, 0, 365) ? t`Enter a whole number from 0 to 365, or empty the box.` : undefined;

/** Whether the rule holds a number that cannot be read or still lacks a required pick (plans, units, a group, a certification). */
export function isIncomplete(rule: EligibilityRule | null): boolean {
  if (!rule) return false;
  // line-web-04b r6: a blank age or lead time means "no such condition", so unreadable text is never saved as blank.
  if (ageProblem(rule) || leadProblem(rule)) return true;
  return (rule.audience === "plans" && !rule.plan_ids?.length) || (rule.audience === "units" && !rule.unit_ids?.length)
    || (rule.audience === "certified_for" && !rule.certification_type_ids?.length)
    || (rule.audience === "smart_group" && !rule.smart_group_id);
}

/** UX-B: the API field names this editor shows for `rule`, so a 400 on any of them is placed on it. */
export function ruleFieldNames(rule: EligibilityRule | null): string[] {
  const picker = PICKERS.find(item => item.audience === rule?.audience);
  return ["audience", ...(picker ? [picker.key] : []), ...(rule ? ["good_standing", "guardian_consent", "min_age", "member_priority_days"] : [])];
}

/** The audience, its picker and the extra conditions; the parent owns the state and the Save button.
 *  `errorOn` (UX-B) is a placed 400's message for a rule field, shown on that field. */
export function RuleEditor({ rule, onChange, choices, builtIn, errorOn = () => undefined }: { rule: EligibilityRule | null;
  onChange: (rule: EligibilityRule | null) => void; choices?: EligibilityChoices; builtIn: string; errorOn?: (name: string) => string | undefined }) {
  const lists = choices ?? EMPTY;
  const wire = wireFieldErrors(name => (rule && name === "min_age" ? ageProblem(rule) : rule && name === "member_priority_days" ? leadProblem(rule) : undefined) ?? errorOn(name), useId());
  const patch = (changes: Partial<EligibilityRule>) => onChange({ audience: "members", ...rule, ...changes });
  // A new audience drops only the old audience's own picks; every extra condition stays as it was set.
  const choose = (audience: string) => {
    if (!audience) { onChange(null); return; }
    const kept: EligibilityRule = { ...rule, audience };
    for (const item of PICKERS) delete kept[item.key];
    onChange(kept);
  };
  const picker = PICKERS.find(item => item.audience === rule?.audience);
  const chosen = picker && picker.key !== "smart_group_id" ? rule?.[picker.key] ?? [] : [];
  const toggle = (id: number, on: boolean) => {
    if (picker && picker.key !== "smart_group_id") patch({ [picker.key]: on ? [...chosen, id] : chosen.filter(item => item !== id) });
  };
  const offered = picker ? lists[picker.list] : [];
  // Keep a saved pick that is no longer offered visible, so it can be taken out instead of being dropped silently.
  const rows = [...offered, ...chosen.filter(id => !offered.some(row => row.id === id)).map(id => ({ id, name: t`No longer available (number ${ph({ id })})` }))];
  return <div className="grid gap-3">
    <label className="grid gap-1 text-sm">{t`Who can use this`}
      <select className="desk-input" value={rule?.audience ?? ""} onChange={event => choose(event.target.value)} {...wire("audience").control}>
        <option value="">{t`Keep the built-in behaviour (${builtIn})`}</option>
        {AUDIENCES.map(key => <option key={key} value={key}>{AUDIENCE_LABELS[key]()}</option>)}
      </select>{wire("audience").message}</label>
    {picker?.key === "smart_group_id" ? <label className="grid gap-1 text-sm">{picker.label()}
      <select className="desk-input" value={rule?.smart_group_id ?? ""} onChange={event => patch({ smart_group_id: event.target.value ? Number(event.target.value) : undefined })} {...wire(picker.key).control}>
        <option value="">{picker.none()}</option>
        {offered.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select>{wire(picker.key).message}</label> : null}
    {picker && picker.key !== "smart_group_id" ? <fieldset className="grid gap-1 text-sm" {...wire(picker.key).control}><legend>{picker.label()}</legend>
      <p className="text-muted">{chosen.length ? t`Anyone who matches at least one of these.` : picker.none()}</p>
      <div className="grid max-h-60 gap-1 overflow-y-auto">{rows.map(row => <label key={row.id} className="flex min-h-11 items-center gap-2">
        <input type="checkbox" className="h-5 w-5 accent-accent" checked={chosen.includes(row.id)} onChange={event => toggle(row.id, event.target.checked)} />{row.name}</label>)}</div>
      {wire(picker.key).message}</fieldset> : null}
    {rule ? <div className="flex flex-wrap items-end gap-4">
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={Boolean(rule.good_standing)}
        onChange={event => patch({ good_standing: event.target.checked })} {...wire("good_standing").control} />{t`Only members in good standing`}{wire("good_standing").message}</label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={Boolean(rule.guardian_consent)}
        onChange={event => patch({ guardian_consent: event.target.checked })} {...wire("guardian_consent").control} />{t`Minors need a guardian's consent`}{wire("guardian_consent").message}</label>
      <label className="grid gap-1 text-sm">{t`Minimum age`}
        <OptionalNumberInput className="desk-input w-24" min={1} max={120} step={1} value={rule.min_age ?? null}
          onChange={next => patch({ min_age: next ?? undefined })} {...wire("min_age").control} />{wire("min_age").message}</label>
      <label className="grid gap-1 text-sm">{t`Non-members only this many days ahead`}
        <OptionalNumberInput className="desk-input w-24" min={0} max={365} step={1} value={rule.member_priority_days ?? null}
          onChange={next => patch({ member_priority_days: next ?? undefined })} {...wire("member_priority_days").control} />{wire("member_priority_days").message}</label>
    </div> : null}
  </div>;
}
