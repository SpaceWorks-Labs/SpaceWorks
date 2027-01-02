import { t } from "@lingui/core/macro";
import { Field } from "../../components/ui";
import type { MembershipPlan, PaymentMode, RenewInto } from "./membershipPlansApi";
import type { SmartGroup } from "./groupings/groupingsApi";

// FEAT-RENEWAL: how a plan is paid and what it asks at renewal. Mirrors `payment_mode`, `payment_instructions`,
// `renewal_*` and `renew_into` of the plan serializer; the server re-checks every rule.
export type PaymentRenewalRules = {
  payment_mode: PaymentMode; payment_instructions: string; renewal_requires_approval: boolean; renewal_reask_answers: boolean;
  renewal_reask_photo: boolean; renewal_extra_grace_days: string; into_plan: string; into_by: "age" | "years"; into_value: string; smart_group: string;
};

export const emptyPaymentRenewal: PaymentRenewalRules = {
  payment_mode: "online_or_hand", payment_instructions: "", renewal_requires_approval: false, renewal_reask_answers: false,
  renewal_reask_photo: false, renewal_extra_grace_days: "0", into_plan: "", into_by: "years", into_value: "", smart_group: "",
};

export const PAYMENT_MODES: { value: PaymentMode; label: string; explain: string }[] = [
  { value: "free", label: t`Free`, explain: t`Nothing is charged: no joining fee, no first term, no renewal.` },
  { value: "online_or_hand", label: t`Paid, online or in hand`, explain: t`Members pay online when a payment service is set up, and in hand otherwise.` },
  { value: "hand_only", label: t`Paid, in hand only`, explain: t`Members read your instructions and say they have paid; your team confirms cash, UPI or bank receipt.` },
];

export function paymentRenewalFromPlan(plan: MembershipPlan): PaymentRenewalRules {
  const into = plan.renew_into;
  return {
    payment_mode: plan.payment_mode ?? "online_or_hand", payment_instructions: plan.payment_instructions ?? "",
    renewal_requires_approval: Boolean(plan.renewal_requires_approval), renewal_reask_answers: Boolean(plan.renewal_reask_answers),
    renewal_reask_photo: Boolean(plan.renewal_reask_photo), renewal_extra_grace_days: String(plan.renewal_extra_grace_days ?? 0),
    into_plan: into ? String(into.target_plan_id) : "", into_by: into?.age_at_least ? "age" : "years",
    into_value: into ? String(into.age_at_least ?? into.after_years ?? "") : "",
    smart_group: plan.renewal_smart_group ? String(plan.renewal_smart_group) : "",
  };
}

export function validatePaymentRenewal(rules: PaymentRenewalRules): string | null {
  if (rules.payment_mode === "hand_only" && !rules.payment_instructions.trim()) return t`Tell members how to pay: they see this text, then say they have paid.`;
  if (!/^\d+$/.test(rules.renewal_extra_grace_days) || Number(rules.renewal_extra_grace_days) > 365) return t`Extra grace is a whole number of days between 0 and 365.`;
  if (rules.into_plan && !/^[1-9]\d*$/.test(rules.into_value)) return t`Say the age or the years of membership at which members move to the other plan.`;
  return null;
}

/** Sent only while `membership.plan_rules` is on, like the other per-plan rules. */
export function paymentRenewalInput(rules: PaymentRenewalRules) {
  const renewInto: RenewInto | null = rules.into_plan ? {
    target_plan_id: Number(rules.into_plan),
    ...(rules.into_by === "age" ? { age_at_least: Number(rules.into_value) } : { after_years: Number(rules.into_value) }),
  } : null;
  return {
    payment_mode: rules.payment_mode, payment_instructions: rules.payment_mode === "hand_only" ? rules.payment_instructions.trim() : "",
    renewal_requires_approval: rules.renewal_requires_approval, renewal_reask_answers: rules.renewal_reask_answers,
    renewal_reask_photo: rules.renewal_reask_photo, renewal_extra_grace_days: Number(rules.renewal_extra_grace_days), renew_into: renewInto,
    renewal_smart_group: rules.smart_group ? Number(rules.smart_group) : null,
  };
}

export function PaymentRenewalFields({ value, onChange, plans, selfId, chargesOn = true, smartGroups }: {
  value: PaymentRenewalRules; onChange: (value: PaymentRenewalRules) => void; plans: MembershipPlan[]; selfId?: number; chargesOn?: boolean;
  /** The space's smart groups; omitted while `membership.groupings` is off, which hides the eligibility picker. */
  smartGroups?: SmartGroup[];
}) {
  const set = <K extends keyof PaymentRenewalRules>(key: K, next: PaymentRenewalRules[K]) => onChange({ ...value, [key]: next });
  const mode = PAYMENT_MODES.find((item) => item.value === value.payment_mode) ?? PAYMENT_MODES[1];
  const others = plans.filter((plan) => plan.id !== selfId && !plan.archived_at);
  return <fieldset className="grid gap-3 sm:col-span-3 sm:grid-cols-3 border-t border-line pt-3"><legend className="font-semibold">{t`Payment and renewal conditions`}</legend>
    {chargesOn ? <>
      <Field label={t`How this plan is paid`} hint={mode.explain}>
        <select className="desk-input max-w-full" value={value.payment_mode} onChange={(event) => set("payment_mode", event.target.value as PaymentMode)}>
          {PAYMENT_MODES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></Field>
      {value.payment_mode === "hand_only" ? <Field label={t`Payment instructions`} hint={t`Members see this, for example your UPI id or desk hours.`} className="sm:col-span-2">
        <textarea className="desk-input min-h-16" maxLength={1000} value={value.payment_instructions} onChange={(event) => set("payment_instructions", event.target.value)} /></Field> : null}
    </> : null}
    <label className="flex items-center gap-2 sm:col-span-3"><input type="checkbox" checked={value.renewal_requires_approval} onChange={(event) => set("renewal_requires_approval", event.target.checked)} />{t`Staff approve each renewal`}</label>
    <label className="flex items-center gap-2 sm:col-span-3"><input type="checkbox" checked={value.renewal_reask_answers} onChange={(event) => set("renewal_reask_answers", event.target.checked)} />{t`Members re-confirm their application answers to renew`}</label>
    <label className="flex items-center gap-2 sm:col-span-3"><input type="checkbox" checked={value.renewal_reask_photo} onChange={(event) => set("renewal_reask_photo", event.target.checked)} />{t`Members send a current photo to renew`}</label>
    <Field label={t`Extra grace days`} hint={t`Added to the grace days above.`}><input className="desk-input" inputMode="numeric" value={value.renewal_extra_grace_days} onChange={(event) => set("renewal_extra_grace_days", event.target.value)} /></Field>
    {smartGroups ? <Field label={t`Who can renew automatically`} hint={t`Only members in this smart group renew on their own. Others are not reminded to renew.`}>
      <select className="desk-input max-w-full" value={value.smart_group} onChange={(event) => set("smart_group", event.target.value)}>
        <option value="">{t`Every member on this plan`}</option>
        {smartGroups.filter((group) => !group.archived || String(group.id) === value.smart_group).map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}</select></Field> : null}
    <Field label={t`Renew into another plan`}>
      <select className="desk-input max-w-full" value={value.into_plan} onChange={(event) => set("into_plan", event.target.value)}>
        <option value="">{t`Stay on this plan`}</option>{others.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}</select></Field>
    {value.into_plan ? <>
      <Field label={t`When`}><select className="desk-input max-w-full" value={value.into_by} onChange={(event) => set("into_by", event.target.value as "age" | "years")}>
        <option value="years">{t`After years of membership`}</option><option value="age">{t`From an age`}</option></select></Field>
      <Field label={value.into_by === "age" ? t`Age (years)` : t`Years of membership`} hint={value.into_by === "age" ? t`Uses the date of birth on the member's application.` : undefined}>
        <input className="desk-input" inputMode="numeric" value={value.into_value} onChange={(event) => set("into_value", event.target.value)} /></Field></> : null}
  </fieldset>;
}
