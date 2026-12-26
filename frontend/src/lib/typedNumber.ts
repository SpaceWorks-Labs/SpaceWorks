import { enteredAmount, normalizeDecimalAmount } from "./decimalAmount";
import { formatLocale } from "./format";
import { currencyExponent } from "./money";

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
  const [, sign, typed] = /^(-?)(.*)$/s.exec(text)!;
  const digits = leadingZero(typed);
  const exact = decimals === 0 ? (/^[0-9]+$/.test(digits) ? digits : null) : normalizeDecimalAmount(digits, decimals, locale);
  return numberOf(sign, exact);
}

/** ".5" or ",5" has one meaning only, 0.5 (line-web-04b r5 F5): a leading decimal sign is read as "0" before it. */
const leadingZero = (digits: string) => /^[.,][0-9]+$/.test(digits) ? "0" + digits : digits;

function numberOf(sign: string, exact: string | null): TypedNumber {
  if (exact === null) return { state: "unreadable" };
  const value = Number(sign + exact);
  return Number.isFinite(value) ? { state: "number", value: value === 0 ? 0 : value, exact: (value < 0 ? "-" : "") + exact } : { state: "unreadable" };
}

/**
 * The one reader for a typed amount of money (line-web-04b r5 F2-F4). It allows as many decimals as `currency` has
 * and refuses more, never rounding them away: "1.000" is a thousand-or-one in a dollar space and is refused, while in a
 * dinar space it is one dinar. Text left as `typedAmount` showed the `stored` amount is that stored amount, always, so
 * a box the person did not touch never shows an error they did not cause ("1,000" dinars in German). Pass `stored`
 * only while the currency is the one it was stored in, and a blank currency is the space's own. When a screen cannot
 * know the currency (undefined), three decimals are allowed but "1.000" and "1.250", which may be thousands, are refused.
 */
export function readTypedAmount(raw: string, currency: string | undefined, stored?: string | null, locale = formatLocale()): TypedNumber {
  const text = raw.trim();
  if (!text) return { state: "empty" };
  if (!currency) return stored && text === stored ? numberOf("", stored)
    : /^-?[1-9][0-9]{0,2}[.,][0-9]{3}$/.test(text) ? { state: "unreadable" } : readTypedNumber(text, 3, locale);
  const [, sign, typed] = /^(-?)(.*)$/s.exec(text)!;
  return numberOf(sign, enteredAmount(leadingZero(typed), sign ? null : stored, currencyExponent(currency), locale));
}

/** A number box's own text, or nothing when the browser holds text it could not read ("1e", "-", "1,5" in some). */
export const boxText = (input: HTMLInputElement) => input.validity?.badInput ? "\u0000" : input.value;

/** Refused text as a draft keeps it: marked, so no reader or server takes it as a number after its box was hidden. */
export const refusedText = (text: string) => "\u0000" + shownBoxText(text);

/** The text to show in a box that keeps its `boxText`: the mark for unreadable text is never shown. */
export const shownBoxText = (text: string) => text.replace("\u0000", "");

/** The number in a box, `NaN` while it is empty or unreadable: a draft that holds NaN must never be saved. */
export const typedNumberOrNaN = (raw: string, decimals = 0, locale?: string) => {
  const read = readTypedNumber(raw, decimals, locale);
  return read.state === "number" ? read.value : Number.NaN;
};
