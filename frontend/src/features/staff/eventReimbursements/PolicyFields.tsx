import { ph, t } from "@lingui/core/macro";
import { travelCategoryLabel } from "../../events/reimbursements/labels";
import { Field } from "../../../components/ui/Field";
import { CATEGORIES } from "../../events/reimbursements/types";
import { EventTimeInput } from "../../events/EventTimeInput";
import { unreadableDate } from "../../../lib/format";
import { utcInstant } from "../../events/stagedForms/formPayload";
import { useState } from "react";
import { firstFreeKey } from "../../../lib/firstFreeKey";
import type { PolicySettings } from "./types";
import { CommaListField } from "../../events/stagedForms/CommaListField";
import { RequiredSubmissionField } from "./RequiredSubmissionField";
import { MinorAmountInput } from "../../forms/MinorAmountInput";

export function PolicyFields({ value, currency, onChange }: { value: PolicySettings; currency: string; onChange: (value: PolicySettings) => void }) {
  const change = <K extends keyof PolicySettings>(key: K, next: PolicySettings[K]) => onChange({ ...value, [key]: next });
  const tokens = (key: "eligible_countries" | "eligible_cohorts" | "exclusions" | "permitted_venue_sources", label: string) => <CommaListField label={label} hint={t`Comma separated; empty means no additional filter.`} values={value[key]} onChange={parts => change(key, parts)} />;
  const instant = (key: "request_opens_at" | "request_closes_at" | "claim_due_at", label: string) => <EventTimeInput label={label} required={key === "claim_due_at"} value={value[key]}
    onChange={next => change(key, next ? unreadableDate(next) ? next : utcInstant(next) : key === "claim_due_at" ? "" : null)} />;
  return <section className="grid gap-5" aria-label={t`Reimbursement policy`}>
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.enabled} onChange={event => change("enabled", event.target.checked)} />{t`Enable support requests`}</label>
    <Field label={t`Request phase`}><select className="desk-input" value={value.request_phase} onChange={event => change("request_phase", event.target.value as PolicySettings["request_phase"])}><option value="application">{t`During application`}</option><option value="after_acceptance">{t`After acceptance`}</option><option value="both">{t`Both phases`}</option></select></Field>
    <div className="grid gap-4 md:grid-cols-2">{instant("request_opens_at", t`Requests open`)}{instant("request_closes_at", t`Requests close`)}{instant("claim_due_at", t`Claims due`)}</div>
    <Field label={t`Award mode`}><select className="desk-input" value={value.award_mode} onChange={event => onChange({ ...value, award_mode: event.target.value as PolicySettings["award_mode"], tier_rules: event.target.value === "percentage" ? { basis_points: 10000, cap_minor: 1 } : {} })}>
      <option value="need_based">{t`Need based`}</option><option value="fixed_tier">{t`Fixed tier`}</option><option value="route_cap">{t`Route cap`}</option><option value="percentage">{t`Percentage of estimate`}</option></select></Field>
    <RuleFields key={value.award_mode} value={value} currency={currency} onChange={onChange} />
    <fieldset><legend>{t`Eligible categories and category caps (${currency})`}</legend>{CATEGORIES.map(category => <div key={category} className="grid items-center gap-3 sm:grid-cols-2">
      <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.allowed_categories.includes(category)} onChange={event => change("allowed_categories", event.target.checked ? [...value.allowed_categories, category] : value.allowed_categories.filter(item => item !== category))} />{travelCategoryLabel(category)}</label>
      <Field label={t`${ph({ travelCategoryLabel: travelCategoryLabel(category) })} cap`}><MinorAmountInput currency={currency} value={value.category_limits[category]} onChange={minor => {
        const limits = { ...value.category_limits }; if (minor !== null) limits[category] = minor; else delete limits[category]; change("category_limits", limits);
      }} /></Field></div>)}</fieldset>
    <Field label={t`Minimum self-reported travel distance (km)`}><input className="desk-input" inputMode="decimal" pattern="(?:0|[1-9][0-9]{0,4})(?:\.[0-9]{1,3})?" value={value.min_distance_km ?? ""} onChange={event => change("min_distance_km", event.target.value || null)} /></Field>
    <Field label={t`Award acceptance window (days)`}><input className="desk-input" type="number" min={1} max={365} required value={value.award_accept_days} onChange={event => change("award_accept_days", event.target.valueAsNumber)} /></Field>
    {tokens("eligible_countries", t`Eligible country codes`)}{tokens("eligible_cohorts", t`Eligible cohort keys`)}{tokens("exclusions", t`Excluded expenses`)}{tokens("permitted_venue_sources", t`Permitted venue attendance sources`)}
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={value.attendance_required} onChange={event => change("attendance_required", event.target.checked)} />{t`Require venue attendance evidence`}</label>
    <RequiredSubmissionField value={value} onChange={onChange} />
  </section>;
}
function RuleFields({ value, currency, onChange }: { value: PolicySettings; currency: string; onChange: (value: PolicySettings) => void }) {
  if (value.award_mode === "need_based") return null;
  if (value.award_mode === "percentage") {
    const rules = value.tier_rules as { basis_points: number; cap_minor: number };
    return <div className="grid gap-4 md:grid-cols-2"><Field label={t`Percentage of the estimate`}><input className="desk-input" type="number" min={0.01} max={100} step={0.01} required defaultValue={rules.basis_points / 100} onChange={event => onChange({ ...value, tier_rules: { ...rules, basis_points: Math.round(event.target.valueAsNumber * 100) } })} /></Field>
      <Field label={t`Percentage award cap (${currency})`}><MinorAmountInput required currency={currency} value={rules.cap_minor} onChange={minor => onChange({ ...value, tier_rules: { ...rules, cap_minor: minor ?? Number.NaN } })} /></Field></div>;
  }
  return <TierRules value={value} currency={currency} onChange={onChange} />;
}

type TierRow = { id: number; key: string; amount_minor: number };
/** Tiers stay a list while they are edited: as an object, a repeated key would silently delete the other tier. */
function TierRules({ value, currency, onChange }: { value: PolicySettings; currency: string; onChange: (value: PolicySettings) => void }) {
  const [rows, setRows] = useState<TierRow[]>(() => Object.entries(value.tier_rules as Record<string, { amount_minor: number }>).map(([key, rule], id) => ({ id, key, amount_minor: rule.amount_minor })));
  const repeated = (key: string, list = rows) => list.filter(row => row.key === key).length > 1;
  const update = (next: TierRow[]) => {
    setRows(next);
    if (!next.some(row => repeated(row.key, next))) onChange({ ...value, tier_rules: Object.fromEntries(next.map(row => [row.key, { amount_minor: row.amount_minor }])) });
  };
  const edit = (id: number, patch: Partial<TierRow>) => update(rows.map(row => row.id === id ? { ...row, ...patch } : row));
  return <section className="grid gap-3" aria-label={t`Award tier rules`}>{rows.map((row, index) => <div key={row.id} className="grid gap-3 rounded-xl border border-line p-3 md:grid-cols-2">
    <Field label={t`Tier ${ph({ number: index + 1 })} key`} error={repeated(row.key) ? t`Another tier already uses this key.` : undefined}><input className="desk-input" required value={row.key}
      ref={node => node?.setCustomValidity(repeated(row.key) ? t`Another tier already uses this key.` : "")} onChange={event => edit(row.id, { key: event.target.value })} /></Field>
    <Field label={t`Tier ${ph({ number: index + 1 })} cap (${currency})`}><MinorAmountInput required currency={currency} value={row.amount_minor} onChange={minor => edit(row.id, { amount_minor: minor ?? Number.NaN })} /></Field>
    <button type="button" className="desk-button" onClick={() => update(rows.filter(item => item.id !== row.id))}>{t`Remove tier`}</button></div>)}
    <button type="button" className="desk-button" onClick={() => update([...rows, { id: Math.max(-1, ...rows.map(row => row.id)) + 1, key: firstFreeKey("tier", rows.map(row => row.key)), amount_minor: 1 }])}>{t`Add tier`}</button></section>;
}
