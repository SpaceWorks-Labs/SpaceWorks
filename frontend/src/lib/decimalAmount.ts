import { formatLocale } from "./format";

/** Convert a typed amount to an exact decimal string, preserving significant fractional digits. */
export function normalizeDecimalAmount(input: string, precision: number, locale = formatLocale()): string | null {
  const value = input.trim();
  if (/^[0-9]+$/.test(value)) return value;
  const simple = /^([0-9]+)[.,]([0-9]+)$/.exec(value);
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
