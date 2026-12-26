import { t } from "@lingui/core/macro";
import { useState, type InputHTMLAttributes } from "react";
import { amountProblem } from "../../lib/decimalAmount";
import { boxText, readTypedAmount, readTypedNumber, shownBoxText } from "../../lib/typedNumber";

/** What is wrong with a box's text, or null. An empty box is no problem here: a box that needs a number is `required`. */
export function numberTextProblem(text: string, kind: { money: true; currency?: string } | { decimals: number }): string | null {
  const read = "money" in kind ? readTypedAmount(text, kind.currency || undefined, null, "en-US") : readTypedNumber(text, kind.decimals, "en-US");
  if (read.state === "empty" || read.state === "number" && !("money" in kind && read.value < 0)) return null;
  return "money" in kind ? amountProblem(kind.currency || undefined) : kind.decimals ? t`Enter a number.` : t`Enter a whole number.`;
}

/**
 * A number box whose draft keeps the typed text and sends it as text (line-web-04b r6). The shared reader checks the
 * text: "1e3", "1.000" dollars and text the browser could not read make the box invalid, so its form is not sent and
 * the text is never saved as something else. What passes is already the exact number, so the draft can be sent as it is.
 * A screen that saves without a form also checks `numberTextProblem`. Give `money` for an amount (with the currency when
 * the screen knows it), or `decimals`. A plain decimal the person did not type here is the stored
 * value, also when it arrives after the box was drawn, and is always accepted.
 */
export function NumberTextInput({ value: given, onChange, money = false, currency, decimals = 0, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
    value: string | null | undefined; onChange: (text: string) => void; money?: boolean; currency?: string; decimals?: number;
  }) {
  const value = given ?? ""; // an older stored record may lack the field: an empty box
  const [typed, setTyped] = useState<string | null>(null);
  const stored = value !== typed && /^(?:-?[0-9]+(?:\.[0-9]+)?)?$/.test(value);
  const problem = stored ? null : numberTextProblem(value, money ? { money, currency } : { decimals });
  return <input step={money || decimals ? "any" : undefined} min={money ? 0 : undefined} {...rest} className={className} type="number" value={shownBoxText(value)}
    ref={box => { box?.setCustomValidity(problem ?? ""); }} aria-invalid={problem ? true : rest["aria-invalid"]}
    data-number-blank={problem ? "unreadable" : undefined} onChange={event => { const text = boxText(event.target); setTyped(text); onChange(text); }} />;
}
