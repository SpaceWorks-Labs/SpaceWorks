import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";
import { amountProblem } from "../../lib/decimalAmount";
import { boxText, readTypedAmount, readTypedNumber, refusedText, shownBoxText } from "../../lib/typedNumber";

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
 * the screen knows it), or `decimals`. A plain decimal the person did not type is the stored value, also when it
 * arrives after the box was drawn, and is always accepted. Refused text goes into the draft with the "unreadable" mark
 * (`refusedText`), so a box that is hidden and shown again still refuses it, and it is never sent as an amount (review B-1).
 */
export function NumberTextInput({ value: given, onChange, money = false, currency, decimals = 0, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
    value: string | null | undefined; onChange: (text: string) => void; money?: boolean; currency?: string; decimals?: number;
  }) {
  const value = given ?? ""; // an older stored record may lack the field: an empty box
  const [typed, setTyped] = useState<string | null>(null);
  const problemOf = (text: string) => numberTextProblem(text, money ? { money, currency } : { decimals });
  const shown = shownBoxText(value), marked = shown !== value;
  const stored = !marked && value !== typed && /^(?:-?[0-9]+(?:\.[0-9]+)?)?$/.test(value);
  const problem = stored ? null : problemOf(shown || value);
  // Another currency can make typed text clear or unclear: the draft's mark follows.
  const due = stored ? value : problem ? refusedText(shown) : shown;
  const report = useRef(onChange); report.current = onChange;
  useEffect(() => { if (due !== value) report.current(due); }, [due, value]);
  return <input step={money || decimals ? "any" : undefined} min={money ? 0 : undefined} {...rest} className={className} type="number" value={shown}
    ref={box => { box?.setCustomValidity(problem ?? ""); }} aria-invalid={problem ? true : rest["aria-invalid"]}
    data-number-blank={problem ? "unreadable" : undefined} onChange={event => {
      const next = boxText(event.target); setTyped(shownBoxText(next));
      onChange(problemOf(next) ? refusedText(next) : next);
    }} />;
}
