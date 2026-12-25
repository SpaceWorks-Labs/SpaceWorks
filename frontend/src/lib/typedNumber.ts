import { normalizeDecimalAmount } from "./decimalAmount";
import { formatLocale } from "./format";

/**
 * What a number box holds (decision 2326): nothing, text that is not one clear number, or a number. Empty and
 * unreadable are never 0 and never "no limit"; only the caller decides what an empty optional box means.
 */
export type TypedNumber = { state: "empty" } | { state: "unreadable" } | { state: "number"; value: number; exact: string };

/**
 * The one reader for typed numbers. `decimals` is how many decimals are allowed (0: whole numbers only). Comma and
 * point are both a decimal sign; text where one could be a thousands sign ("1,500" in English) or that mixes signs
 * not in this language's own grouping is never guessed. A box of type "number" gives text in the browser's own form,
 * so read its `value` with `locale` "en-US".
 */
export function readTypedNumber(raw: string, decimals = 0, locale = formatLocale()): TypedNumber {
  const text = raw.trim();
  if (!text) return { state: "empty" };
  const [, sign, digits] = /^(-?)(.*)$/s.exec(text)!;
  const exact = decimals === 0 ? (/^[0-9]+$/.test(digits) ? digits : null) : normalizeDecimalAmount(digits, decimals, locale);
  if (exact === null) return { state: "unreadable" };
  const value = Number(sign + exact);
  return Number.isFinite(value) ? { state: "number", value: value === 0 ? 0 : value, exact: (value < 0 ? "-" : "") + exact } : { state: "unreadable" };
}

/** A number box's own text, or nothing when the browser holds text it could not read ("1e", "-", "1,5" in some). */
export const boxText = (input: HTMLInputElement) => input.validity?.badInput ? "\u0000" : input.value;

/** The number in a box, `NaN` while it is empty or unreadable: a draft that holds NaN must never be saved. */
export const typedNumberOrNaN = (raw: string, decimals = 0, locale?: string) => {
  const read = readTypedNumber(raw, decimals, locale);
  return read.state === "number" ? read.value : Number.NaN;
};
