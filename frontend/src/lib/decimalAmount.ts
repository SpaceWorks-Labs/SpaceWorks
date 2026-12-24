import { ph, t } from "@lingui/core/macro";
import { formatLocale } from "./format";
import { currencyExponent } from "./money";

function separators(locale: string) {
  const parts = new Intl.NumberFormat(locale, { numberingSystem: "latn" }).formatToParts(1234567.8);
  return { group: parts.find(part => part.type === "group")?.value, decimal: parts.find(part => part.type === "decimal")?.value ?? "." };
}

/** "1,500" in English: fifteen hundred, or one and a half with three decimals. Never guessed (decision 2272). */
function isUnclear(value: string, locale: string) {
  const match = /^[1-9][0-9]{0,2}([.,])[0-9]{3}$/.exec(value);
  return match !== null && match[1] === separators(locale).group;
}

/** Convert a typed amount to an exact decimal string, preserving significant fractional digits. */
export function normalizeDecimalAmount(input: string, precision: number, locale = formatLocale()): string | null {
  const value = input.trim();
  if (/^[0-9]+$/.test(value)) return value;
  const simple = /^([0-9]+)[.,]([0-9]+)$/.exec(value);
  if (simple && isUnclear(value, locale)) return null;
  if (simple) return simple[2].length <= precision ? simple[1] + "." + simple[2] : null;

  // Grouped values must have an explicit fractional separator and exactly the locale's
  // grouping. Also accept the standard dot-decimal form when it was pasted.
  for (const language of new Set([locale, "en-US"])) {
    const format = new Intl.NumberFormat(language, { numberingSystem: "latn" });
    const parts = format.formatToParts(1234567.8);
    const group = parts.find(part => part.type === "group")?.value;
    const decimal = parts.find(part => part.type === "decimal")?.value;
    if (!group || !decimal) continue;
    const [whole, fraction, ...rest] = value.split(decimal);
    if (!fraction || rest.length || !whole.includes(group) || !/^[0-9]+$/.test(fraction) || fraction.length > precision) continue;
    const digits = whole.split(group).join("");
    if (/^[0-9]+$/.test(digits) && format.format(BigInt(digits)) === whole) return digits + "." + fraction;
  }
  return null;
}

/** A stored amount ("1.500") as this language types it, so a prefilled box is never refused as unclear. */
export function typedAmount(stored: string, locale = formatLocale()): string {
  return isUnclear(stored, locale) ? stored.replace(".", separators(locale).decimal) : stored;
}

/** The one message for an amount that cannot be read: it shows the expected form (decision 2272). */
export function amountProblem(currency: string, locale = formatLocale()): string {
  const digits = currencyExponent(currency);
  const example = new Intl.NumberFormat(locale, { numberingSystem: "latn", useGrouping: false, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(1500);
  return digits ? t`Enter the amount like ${ph({ example })}, without a thousands separator and with no more decimals than the currency has.`
    : t`Enter a whole amount like ${ph({ example })}, without a thousands separator.`;
}
