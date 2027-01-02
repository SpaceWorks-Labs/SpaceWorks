import { t } from "@lingui/core/macro";
import { hasBlankNumber, NumberInput, OptionalNumberInput } from "../../components/ui/NumberInput";
import type { AdmissionSettings, AutoApprovalCondition, JoinOrder } from "../members/membershipAdmissionApi";
import { AutoApprovalTargetConditions } from "./AutoApprovalTargetConditions";

/** The simple yes/no conditions, in the order the server evaluates them (decision 975). */
export const SIMPLE_CONDITIONS: { type: string; label: () => string }[] = [
  { type: "form_complete", label: () => t`The required form is complete` },
  { type: "verified_email", label: () => t`The email address is verified` },
  { type: "verified_phone", label: () => t`The phone number is verified` },
  { type: "payment_received", label: () => t`Nothing is owed, or the charge is already paid` },
  { type: "invite_code", label: () => t`They joined through an invite link or invitation` },
];

const ORDERS: { value: JoinOrder; label: () => string; help: () => string }[] = [
  { value: "form_first", label: () => t`Form first`, help: () => t`The applicant sends the form together with the request.` },
  { value: "request_first", label: () => t`Request first, then form`, help: () => t`A short request now; the form is asked after staff accept it, by a due date.` },
  { value: "direct", label: () => t`Direct`, help: () => t`The form and payment are done up front and the member activates automatically.` },
];

export function setCondition(list: AutoApprovalCondition[], next: AutoApprovalCondition, on: boolean): AutoApprovalCondition[] {
  const rest = list.filter((item) => item.type !== next.type);
  return on ? [...rest, next] : rest;
}

/** Join order and automatic approval, each shown only while its switch is on (#95). */
export function MembershipJoinOrderSettings({ value, features, onChange, makerspaceId }: {
  value: AdmissionSettings; features: string[]; onChange: (next: AdmissionSettings) => void;
  /** Needed for the smart-group and unit pickers; without it only the simple conditions and the age range are offered. */
  makerspaceId?: number;
}) {
  const conditions = value.auto_approval_conditions ?? [];
  const age = conditions.find((item) => item.type === "age_range");
  const setAge = (min: number | null, max: number | null) => {
    const next: AutoApprovalCondition = { type: "age_range", ...(min === null ? {} : { min }), ...(max === null ? {} : { max }) };
    onChange({ ...value, auto_approval_conditions: setCondition(conditions, next, min !== null || max !== null) });
  };
  const order = value.join_order ?? "form_first";
  // r3 F2: an emptied due-days box that another order hides is left out of the save, so the saved number stays.
  const setOrder = (join_order: JoinOrder) => {
    const { form_due_days, ...rest } = value;
    onChange({ ...rest, join_order, ...(Number.isNaN(form_due_days) ? {} : { form_due_days }) });
  };
  // An age box that holds no clear number must not be saved as "no limit" once this switch hides it (review B-1).
  const setAutoApprove = (auto_approve: boolean) => onChange({ ...value, auto_approve,
    ...(hasBlankNumber([age?.min, age?.max]) ? { auto_approval_conditions: conditions.filter((item) => item !== age) } : {}) });
  return <>
    {features.includes("membership.join_order") ? <fieldset className="grid gap-3 rounded border border-line p-3">
      <legend className="text-sm font-semibold text-ink">{t`Join order`}</legend>
      <label className="grid gap-1 text-sm text-ink">{t`When is the form asked?`}
        <select className="desk-input max-w-full" value={order} onChange={(event) => setOrder(event.target.value as JoinOrder)}>
          {ORDERS.map((item) => <option key={item.value} value={item.value}>{item.label()}</option>)}</select>
        <span className="text-muted">{ORDERS.find((item) => item.value === order)?.help()}</span></label>
      {order === "request_first" ? <label className="grid gap-1 text-sm text-ink">{t`Days to complete the form after acceptance`}
        <NumberInput min={1} max={90} step={1} value={value.form_due_days ?? 7}
          onChange={(days) => onChange({ ...value, form_due_days: days })} /></label> : null}
      <p className="text-sm text-muted">{t`Who may join (open, approval, invite only, vouch) is the join mode above and works with every order. Each plan can override the order.`}</p>
    </fieldset> : null}
    {features.includes("membership.auto_approval") ? <fieldset className="grid gap-3 rounded border border-line p-3">
      <legend className="text-sm font-semibold text-ink">{t`Automatic approval`}</legend>
      <label className="min-h-11 flex gap-2 text-sm text-ink"><input type="checkbox" checked={Boolean(value.auto_approve)}
        onChange={(event) => setAutoApprove(event.target.checked)} />{t`Approve applications automatically when all conditions below hold`}</label>
      {value.auto_approve ? <>
        {SIMPLE_CONDITIONS.map((item) => <label key={item.type} className="min-h-11 flex gap-2 text-sm text-ink">
          <input type="checkbox" checked={conditions.some((entry) => entry.type === item.type)}
            onChange={(event) => onChange({ ...value, auto_approval_conditions: setCondition(conditions, { type: item.type }, event.target.checked) })} />{item.label()}</label>)}
        <div className="grid gap-3 @md:grid-cols-2">
          <label className="grid gap-1 text-sm text-ink">{t`Minimum age (years)`}<OptionalNumberInput decimals={0} min={0} max={120} value={age?.min ?? null}
            onChange={(min) => setAge(min, age?.max ?? null)} /></label>
          <label className="grid gap-1 text-sm text-ink">{t`Maximum age (years)`}<OptionalNumberInput decimals={0} min={0} max={120} value={age?.max ?? null}
            onChange={(max) => setAge(age?.min ?? null, max)} /></label>
        </div>
        {makerspaceId ? <AutoApprovalTargetConditions makerspaceId={makerspaceId} features={features} conditions={conditions}
          onChange={(next) => onChange({ ...value, auto_approval_conditions: next })} /> : null}
        <p className="text-sm text-muted">{t`An application that misses any condition waits for staff, and the audit log records which conditions passed and failed. With no condition ticked, every application is approved on submit.`}</p>
      </> : null}
    </fieldset> : null}
  </>;
}
