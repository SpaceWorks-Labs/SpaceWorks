import { useState, type InputHTMLAttributes } from "react";

import { amountProblem, minorToTyped, typedToMinor } from "../../lib/decimalAmount";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type" | "pattern" | "inputMode"> & {
  /** The stored amount in the currency's minor units (cents, paise); null/NaN shows an empty box. */
  value: number | null | undefined;
  currency: string;
  /** Receives minor units, or null while the box is empty or not a valid amount in this currency. */
  onChange: (minor: number | null) => void;
  allowNegative?: boolean;
};

/**
 * A decimal money box: people type "12.50", the form keeps integer minor units (1250). The typed text is
 * local state so a half-typed "12." survives a re-render; a different `value` from the parent replaces it.
 */
export function MinorAmountInput({ value, currency, onChange, allowNegative, className, ...rest }: Props) {
  const stored = typeof value === "number" && Number.isSafeInteger(value) ? value : null;
  const [text, setText] = useState(() => minorToTyped(stored, currency));
  // Re-sync only when the parent's value or currency itself changes and no longer matches the typed text.
  const [seen, setSeen] = useState({ value: stored, currency });
  if (seen.value !== stored || seen.currency !== currency) {
    setSeen({ value: stored, currency });
    if (seen.currency !== currency || typedToMinor(text, currency) !== stored) setText(minorToTyped(stored, currency));
  }
  const read = (typed: string) => {
    const minor = typedToMinor(typed, currency);
    return minor !== null && (allowNegative || minor >= 0) ? minor : null;
  };
  // The browser says it when the form is sent; without this an unclear amount would count as an empty box.
  const problem = text.trim() && read(text) === null ? amountProblem(currency) : "";
  return <input {...rest} className={className ?? "desk-input"} type="text" inputMode="decimal"
    ref={box => { box?.setCustomValidity(problem); }} aria-invalid={rest["aria-invalid"] ?? (problem ? true : undefined)}
    value={text} onChange={event => {
      const next = event.target.value;
      setText(next);
      onChange(read(next));
    }} />;
}
