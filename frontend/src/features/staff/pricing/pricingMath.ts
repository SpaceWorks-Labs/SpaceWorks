import { t } from "@lingui/core/macro";
import { typedToMinor } from "../../../lib/decimalAmount";
import { currencyExponent, formatMinorMoney } from "../../../lib/money";
import type { LineDraft, PricingDraft } from "./pricingDraft";

/**
 * Exact minor units from a decimal string in the currency's own exponent (cents for EUR, yen for JPY,
 * fils for KWD); null when it is not a valid amount, or has more decimals than the currency has.
 * Called without a currency it keeps the two-decimal behaviour.
 */
export function toCents(value: string | null | undefined, currency = "USD"): number | null {
  const places = currencyExponent(currency);
  const text = (value ?? "").trim();
  if (!/^\d+(\.\d+)?$/.test(text)) return null;
  const [whole, fraction = ""] = text.split(".");
  if (fraction.length > places) return null;
  return Number(whole) * 10 ** places + (places ? Number(fraction.padEnd(places, "0")) : 0);
}

/**
 * The step a charge moves in, in minor units. Stripe and Razorpay need the last digit of a
 * three-decimal currency (KWD, BHD, ...) to be 0, so the server rounds those to 10 fils, once.
 */
export function chargeStep(currency: string): number {
  return currencyExponent(currency) === 3 ? 10 : 1;
}

/**
 * One quote line as the server builds it (`pricing/quote.py` `line`): unit x quantity, the
 * cap applied to that raw amount first, then rounded HALF-UP to cents. The quantity is the
 * fraction `numerator / denominator` so hours (minutes / 60) stay exact.
 */
export function lineCents(unit: number, numerator: number, denominator = 1, cap: number | null = null, step = 1) {
  if (cap !== null && unit * numerator > cap * denominator) return cap;
  return Math.floor((2 * unit * numerator + denominator * step) / (2 * denominator * step)) * step;
}

/** Billed minutes: rounded up to the increment, never below the minimum (a 0-minute job bills none). */
export function billedMinutes(minutes: number, increment: number, minimum = 0) {
  if (minutes <= 0) return 0;
  const step = increment > 1 ? increment : 1;
  return Math.max(Math.ceil(minutes / step) * step, minimum);
}

const money = (minor: number, currency: string) => formatMinorMoney(minor, currency);
const find = (draft: PricingDraft, key: string): LineDraft | undefined => draft.lines.find(line => line.component === key);
const whole = (value?: string) => (/^\d+$/.test(value ?? "") ? Number(value) : 0);

export type WorkedExample = { lead: string; notes: string[] };

/** The live example under the rates, from the unsaved form values. */
export function workedExample(domain: string, draft: PricingDraft, currency: string): WorkedExample | null {
  const free = draft.mode === "free";
  const amount = (line?: LineDraft) => typedToMinor(line?.amount ?? "", currency) ?? 0;
  const cap = (line?: LineDraft) => (line?.cap.trim() ? typedToMinor(line.cap ?? "", currency) : null);
  const step = chargeStep(currency);
  if (domain === "loans") {
    const notes: string[] = [];
    const lending = draft.lending;
    if (!free && lending?.deposit_mode === "fixed" && (typedToMinor(lending.deposit_amount ?? "", currency) ?? 0) > 0) {
      const deposit = money(typedToMinor(lending.deposit_amount ?? "", currency) ?? 0, currency);
      notes.push(t`Plus a refundable deposit of ${deposit} per loan.`);
    } else if (!free && lending?.deposit_mode === "per_product") notes.push(t`Plus each item's own refundable deposit.`);
    const late = typedToMinor(lending?.late_per_day ?? "", currency) ?? 0;
    if (!free && late > 0) {
      const lateCap = typedToMinor(lending?.late_cap ?? "", currency) ?? 0;
      const graceDays = whole(lending?.grace_days), perDay = money(late, currency), upTo = money(lateCap, currency);
      notes.push(lateCap > 0 ? t`Each day late after ${graceDays} grace days adds ${perDay}, up to ${upTo}.`
        : t`Each day late after ${graceDays} grace days adds ${perDay}.`);
    }
    if (free) return { lead: t`Loans are free: a 3-day loan of 1 item costs nothing.`, notes };
    const perDay = find(draft, "rental_per_day");
    const total = amount(find(draft, "rental_per_loan")) + lineCents(amount(perDay), 3, 1, cap(perDay), step);
    const rental = money(total, currency);
    return { lead: t`A 3-day loan of 1 item costs ${rental} in rental.`, notes };
  }
  if (domain === "machines") {
    if (free) return { lead: t`Machines are free: a 90-minute job costs nothing.`, notes: [] };
    const time = find(draft, "time");
    const billed = billedMinutes(90, whole(time?.billing_increment), whole(time?.minimum));
    const material = amount(find(draft, "material"));
    const total = lineCents(amount(time), billed, 60, null, step) + lineCents(material, 10, 1, null, step) + amount(find(draft, "per_job"));
    const notes = billed !== 90 && amount(time) > 0 ? [t`Machine time is billed as ${billed} minutes.`] : [];
    const cost = money(total, currency);
    return { lead: material > 0 ? t`A 90-minute job using 10 units of material costs ${cost}.` : t`A 90-minute job costs ${cost}.`, notes };
  }
  if (domain === "bookings") {
    if (free) return { lead: t`Bookings are free: a 2-hour booking costs nothing.`, notes: [] };
    const hourly = find(draft, "per_hour");
    const billed = billedMinutes(120, whole(hourly?.billing_increment));
    const total = amount(find(draft, "per_booking")) + lineCents(amount(hourly), billed, 60, cap(hourly), step);
    const cost = money(total, currency);
    return { lead: t`A 2-hour booking costs ${cost}.`, notes: [] };
  }
  if (domain === "events") {
    const price = amount(find(draft, "per_registration"));
    const start = money(price, currency);
    return { lead: free || price <= 0 ? t`New events start free.` : t`New events start at ${start} per registration.`,
      notes: [t`Published events keep their own price.`] };
  }
  return null;
}
