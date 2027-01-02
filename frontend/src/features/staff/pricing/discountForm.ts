import { ph, t } from "@lingui/core/macro";
import { amountProblem, typedAmount } from "../../../lib/decimalAmount";
import { currencyExponent } from "../../../lib/money";
import { readTypedAmount, readTypedNumber, typedNumberOrNaN } from "../../../lib/typedNumber";
import { dateProblem } from "../../../lib/dateProblem";
import { isoToWallTime, knownZone, typedInstant, unreadableDate } from "../../../lib/format";
import { formatMoney } from "../paymentsApi";
import { componentLabel, domainLabel, type PriceDiscount, type PricingDomain } from "./pricingApi";

export type DiscountForm = {
  name: string; audience: PriceDiscount["audience"]; plan: number | null; member: { id: number; label: string } | null;
  kind: "percent" | "amount"; value: string; domains: PricingDomain[]; components: string[];
  starts_at: string; ends_at: string; is_active: boolean;
};

export const EMPTY_DISCOUNT: DiscountForm = {
  name: "", audience: "all_members", plan: null, member: null, kind: "percent", value: "", domains: [], components: [],
  starts_at: "", ends_at: "", is_active: true,
};

/** ISO -> the `datetime-local` value on the space's clock: a discount window decides prices in the space
 *  (space-clock-r2 F5). Without a known zone, the browser's. */
export function toLocalInput(iso: string | null | undefined, timeZone?: string) {
  return isoToWallTime(iso, knownZone(timeZone));
}

export function toForm(rule: PriceDiscount, timeZone?: string, currency?: string): DiscountForm {
  const percent = rule.percent_bps !== null && rule.percent_bps !== undefined;
  return {
    name: rule.name, audience: rule.audience, plan: rule.plan ?? null,
    member: rule.member ? { id: rule.member, label: rule.member_name ?? t`Member ${ph({ member: rule.member })}` } : null,
    kind: percent ? "percent" : "amount", value: percent ? String((rule.percent_bps ?? 0) / 100) : rule.amount_off && currency ? typedAmount(rule.amount_off, currencyExponent(currency)) : rule.amount_off ?? "",
    domains: rule.domains ?? [], components: rule.components ?? [], starts_at: toLocalInput(rule.starts_at, timeZone),
    ends_at: toLocalInput(rule.ends_at, timeZone), is_active: rule.is_active ?? true,
  };
}

/** The amount off in the space's own currency: "1.000" is refused in a dollar space, never saved as 1.00 (line-web-04b r6 F2). */
const amountOff = (form: DiscountForm, currency?: string, stored?: PriceDiscount | null) => readTypedAmount(form.value, currency || undefined, stored?.amount_off);

export function validateDiscount(form: DiscountForm, currency?: string, stored?: PriceDiscount | null): Record<string, string> {
  const problems: Record<string, string> = {};
  if (!form.name.trim()) problems.name = t`Give the discount a name.`;
  if (form.audience === "plan" && !form.plan) problems.plan = t`Choose the plan whose members get this discount.`;
  if (form.audience === "member" && !form.member) problems.member = t`Choose the member who gets this discount.`;
  const read = form.kind === "percent" ? readTypedNumber(form.value, 2) : amountOff(form, currency, stored);
  if (form.kind === "percent") {
    if (read.state !== "number" || read.value <= 0 || read.value > 100) problems.value = t`Enter a percentage above 0 and up to 100.`;
  } else if (read.state !== "number" || read.value <= 0 || read.value >= 1e10) {
    problems.value = read.state === "unreadable" && currency ? amountProblem(currency) : t`Enter an amount above 0, with no more decimals than the currency has.`;
  }
  for (const key of ["starts_at", "ends_at"] as const) if (unreadableDate(form[key])) problems[key] = dateProblem(form[key]);
  if (form.starts_at && form.ends_at && new Date(form.ends_at) <= new Date(form.starts_at)) {
    problems.ends_at = t`The end must be after the start.`;
  }
  return problems;
}

/** `stored`: the rule being edited. A time left as it was keeps its stored moment (decision 2339). */
/** `loaded`: the form as first opened. Untouched means the same text as then, not as the stored time reads in a
 *  zone that arrived later (space-clock-r3 F4). */
export function toBody(form: DiscountForm, timeZone?: string, stored?: PriceDiscount | null, loaded?: DiscountForm, currency?: string): Partial<PriceDiscount> {
  const off = amountOff(form, currency, stored);
  const zone = knownZone(timeZone);
  const instant = (typed: string, kept?: string | null, first?: string) => kept && typed === (first ?? toLocalInput(kept, zone)) ? kept : typedInstant(typed, zone);
  return {
    name: form.name.trim(), audience: form.audience,
    plan: form.audience === "plan" ? form.plan : null, member: form.audience === "member" ? form.member?.id ?? null : null,
    percent_bps: form.kind === "percent" ? Math.round(typedNumberOrNaN(form.value, 2) * 100) : null,
    amount_off: form.kind === "amount" ? off.state === "number" ? off.exact : "" : null,
    domains: form.domains, components: form.components,
    starts_at: instant(form.starts_at, stored?.starts_at, loaded?.starts_at),
    ends_at: instant(form.ends_at, stored?.ends_at, loaded?.ends_at),
    is_active: form.is_active,
  };
}

/** One-line summary for the list: how much, for whom, where. */
export function describeDiscount(rule: PriceDiscount, currency: string) {
  const off = currency ? formatMoney(rule.amount_off ?? "0", currency) : rule.amount_off ?? "0";
  const amount = rule.percent_bps ? t`${ph({ percent: rule.percent_bps / 100 })}% off` : t`${off} off`;
  const who = rule.audience === "plan" ? (rule.plan_name ? t`Members on ${ph({ planName: rule.plan_name })}` : t`Members on a plan`)
    : rule.audience === "member" ? rule.member_name ?? t`One member` : t`All members`;
  const where = rule.components?.length ? rule.components.map(componentLabel).join(", ")
    : rule.domains?.length ? rule.domains.map(domainLabel).join(", ") : t`Every area`;
  return `${amount} · ${who} · ${where}`;
}
