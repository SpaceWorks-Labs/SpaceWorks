import { t } from "@lingui/core/macro";
import { useId } from "react";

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
  { audience: "plans", key: "plan_ids", list: "plans", label: () => t`Plan`, none: () => t`Choose a plan` },
  { audience: "units", key: "unit_ids", list: "units", label: () => t`Unit`, none: () => t`Choose a unit` },
  { audience: "smart_group", key: "smart_group_id", list: "smart_groups", label: () => t`Smart group`, none: () => t`Choose a group` },
  { audience: "organisation", key: "organisation_ids", list: "organisations", label: () => t`Organisation`,
    none: () => t`The organisation that runs this space` },
  { audience: "certified_for", key: "certification_type_ids", list: "certifications", label: () => t`Certification`, none: () => t`Choose a certification` },
];

/** Whether the rule still lacks a required pick (plans, units, a group, a certification). */
export function isIncomplete(rule: EligibilityRule | null): boolean {
  if (!rule) return false;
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
  const wire = wireFieldErrors(errorOn, useId());
  const patch = (changes: Partial<EligibilityRule>) => onChange({ audience: "members", ...rule, ...changes });
  const choose = (audience: string) => onChange(audience ? { audience, ...(rule?.min_age ? { min_age: rule.min_age } : {}),
    ...(rule?.good_standing ? { good_standing: true } : {}) } : null);
  const picker = PICKERS.find(item => item.audience === rule?.audience);
  const value = picker && rule ? (picker.key === "smart_group_id" ? rule.smart_group_id : rule[picker.key]?.[0]) ?? "" : "";
  const pick = (raw: string) => {
    if (!picker) return;
    const id = raw ? Number(raw) : undefined;
    patch(picker.key === "smart_group_id" ? { smart_group_id: id } : { [picker.key]: id ? [id] : [] });
  };
  return <div className="grid gap-3">
    <label className="grid gap-1 text-sm">{t`Who can use this`}
      <select className="desk-input" value={rule?.audience ?? ""} onChange={event => choose(event.target.value)} {...wire("audience").control}>
        <option value="">{t`Keep the built-in behaviour (${builtIn})`}</option>
        {AUDIENCES.map(key => <option key={key} value={key}>{AUDIENCE_LABELS[key]()}</option>)}
      </select>{wire("audience").message}</label>
    {picker ? <label className="grid gap-1 text-sm">{picker.label()}
      <select className="desk-input" value={value} onChange={event => pick(event.target.value)} {...wire(picker.key).control}>
        <option value="">{picker.none()}</option>
        {lists[picker.list].map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select>{wire(picker.key).message}</label> : null}
    {rule ? <div className="flex flex-wrap items-end gap-4">
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={Boolean(rule.good_standing)}
        onChange={event => patch({ good_standing: event.target.checked })} {...wire("good_standing").control} />{t`Only members in good standing`}{wire("good_standing").message}</label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={Boolean(rule.guardian_consent)}
        onChange={event => patch({ guardian_consent: event.target.checked })} {...wire("guardian_consent").control} />{t`Minors need a guardian's consent`}{wire("guardian_consent").message}</label>
      <label className="grid gap-1 text-sm">{t`Minimum age`}
        <input className="desk-input w-24" type="number" min={1} max={120} value={rule.min_age ?? ""}
          onChange={event => patch({ min_age: event.target.value ? Number(event.target.value) : undefined })} {...wire("min_age").control} />{wire("min_age").message}</label>
      <label className="grid gap-1 text-sm">{t`Non-members only this many days ahead`}
        <input className="desk-input w-24" type="number" min={0} max={365} value={rule.member_priority_days ?? ""}
          onChange={event => patch({ member_priority_days: event.target.value ? Number(event.target.value) : undefined })} {...wire("member_priority_days").control} />{wire("member_priority_days").message}</label>
    </div> : null}
  </div>;
}
