import { t } from "@lingui/core/macro";
import { readTypedNumber } from "./typedNumber";

/** What a whole-number box currently holds: a value only when the text is a valid integer in range. */
export type IntegerDraft = { value: number | null; error: string | null };

/**
 * Parse the raw text of a whole-number input (class 2105: an emptied box is never 0).
 *
 * Number inputs are kept as strings in component state so the user can clear the box and
 * type a value whose first digits fall outside the range ("5" on the way to "50"). The
 * caller commits `value` only when `error` is null and shows `error` beside the field.
 */
export function parseIntegerDraft(raw: string, min: number, max?: number): IntegerDraft {
  const read = readTypedNumber(raw);
  if (read.state === "empty") return { value: null, error: t`Enter a number.` };
  if (read.state === "unreadable") return { value: null, error: t`Enter a whole number.` };
  const { value } = read;
  if (max === undefined && value < min) return { value: null, error: t`Enter ${min} or more.` };
  if (max !== undefined && (value < min || value > max)) return { value: null, error: t`Enter a number from ${min} to ${max}.` };
  return { value, error: null };
}
