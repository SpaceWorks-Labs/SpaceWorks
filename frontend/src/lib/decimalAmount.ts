import { ph, t } from "@lingui/core/macro";
import { formatLocale } from "./format";
import { currencyExponent, decimalToMinor, minorToDecimal } from "./money";

function separators(locale: string) {
  const parts = new Intl.NumberFormat(locale, { numberingSystem: "latn" }).formatToParts(1234567.8);
  return { group: parts.find(part => part.type === "group")?.value, decimal: parts.find(part => part.type === "decimal")?.value ?? "." };
}

/** "1,500" in English: fifteen hundred, or one and a half with three decimals. Never guessed (decision 2272). */
function isUnclear(value: string, locale: string) {
  const match = /^[1-9][0-9]{0,2}([.,])[0-9]{3}$/.exec(value);
  return match !== null && match[1] === separators(locale).group;
}

/**
 * "1500.00" yen is 1500: zeros the currency has no place for are dropped, as the server does. "1.000" is left alone
 * whatever the language, because somebody may mean a thousand.
 */
function withoutSpareZeros(whole: string, fraction: string, precision: number) {
  if (/^[1-9][0-9]{0,2}$/.test(whole) && fraction.length === 3) return fraction;
  const spare = fraction.slice(precision);
  return /^0*$/.test(spare) ? fraction.slice(0, precision) : fraction;
}
const joined = (whole: string, fraction: string) => fraction ? whole + "." + fraction : whole;

/** Convert a typed amount to an exact decimal string, preserving significant fractional digits. */
export function normalizeDecimalAmount(input: string, precision: number, locale = formatLocale()): string | null {
  const value = input.trim();
  if (/^[0-9]+$/.test(value)) return value;
  const simple = /^([0-9]+)[.,]([0-9]+)$/.exec(value);
  if (simple && isUnclear(value, locale)) return null;
  if (simple) {
    const fraction = withoutSpareZeros(simple[1], simple[2], precision);
    return fraction.length <= precision ? joined(simple[1], fraction) : null;
  }

  // Grouped values must have an explicit fractional separator and exactly the locale's
  // grouping. Also accept the standard dot-decimal form when it was pasted.
  for (const language of new Set([locale, "en-US"])) {
    const format = new Intl.NumberFormat(language, { numberingSystem: "latn" });
    const parts = format.formatToParts(1234567.8);
    const group = parts.find(part => part.type === "group")?.value;
    const decimal = parts.find(part => part.type === "decimal")?.value;
    if (!group || !decimal) continue;
    const [whole, fraction, ...rest] = value.split(decimal);
    if (!fraction || rest.length || !whole.includes(group) || !/^[0-9]+$/.test(fraction)) continue;
    const digits = whole.split(group).join("");
    const kept = withoutSpareZeros(digits, fraction, precision);
    if (kept.length > precision) continue;
    if (/^[0-9]+$/.test(digits) && format.format(BigInt(digits)) === whole) return joined(digits, kept);
  }
  return null;
}

/**
 * A stored amount as this language types it: "1500" for "1500.00" yen, and "1.500" with the language's own decimal
 * sign, so a prefilled box is never refused as unclear.
 */
export function typedAmount(stored: string, precision = 3, locale = formatLocale()): string {
  const [whole, fraction = ""] = stored.split(".");
  const text = /[1-9]/.test(fraction.slice(precision)) ? stored : joined(whole, fraction.slice(0, precision));
  return isUnclear(text, locale) ? text.replace(".", separators(locale).decimal) : text;
}

/** The amount in a box that started from `stored`: text the person did not change is that amount, always. */
export function enteredAmount(typed: string, stored: string | null | undefined, precision: number, locale = formatLocale()): string | null {
  return normalizeDecimalAmount(typed, precision, locale) ?? (stored && typed === typedAmount(stored, precision, locale) ? stored : null);
}

/**
 * Typed text as minor units, null when it is not one clear amount ("1.500" dinars in German). "7." is 7, so a
 * half-typed amount counts.
 */
export function typedToMinor(text: string, currency: string, locale = formatLocale()): number | null {
  const [, sign, digits] = /^(-?)(.*?)[.,]?$/s.exec(text.trim())!;
  const exact = normalizeDecimalAmount(digits, currencyExponent(currency), locale);
  return exact === null ? null : decimalToMinor(sign + exact, currency);
}

/** Minor units as this language types them; `typedToMinor` reads the same amount back. */
export function minorToTyped(minor: number | null | undefined, currency: string, locale = formatLocale()): string {
  const [, sign, digits] = /^(-?)(.*)$/.exec(minorToDecimal(minor, currency))!;
  return digits && sign + typedAmount(digits, currencyExponent(currency), locale);
}

/** The one message for an amount that cannot be read: it shows the expected form (decision 2272). */
export function amountProblem(currency: string | undefined, locale = formatLocale()): string {
  if (!currency) return t`Enter an amount like 12.50, without a thousands separator.`;
  const digits = currencyExponent(currency);
  const example = new Intl.NumberFormat(locale, { numberingSystem: "latn", useGrouping: false, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(1500);
  return digits ? t`Enter the amount like ${ph({ example })}, without a thousands separator and with no more decimals than the currency has.`
    : t`Enter a whole amount like ${ph({ example })}, without a thousands separator.`;
}
