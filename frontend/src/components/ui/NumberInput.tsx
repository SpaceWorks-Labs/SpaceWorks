import type { InputHTMLAttributes } from "react";

/** What a number box means: an emptied box is `NaN` ("nothing entered"), never 0 (class 2105, screens-01b F13). */
export const numberFromInput = (raw: string) => raw.trim() === "" ? Number.NaN : Number(raw);

/**
 * A number box that can be emptied to type a new value. While it is empty the draft holds `NaN`, the box is marked
 * invalid, and because it is `required` the browser refuses to submit its form. A screen that saves without a form
 * checks `hasBlankNumber` through `useBlankNumberCheck`, which finds the box by its `data-number-blank` mark.
 */
export function NumberInput({ value, onChange, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { value: number; onChange: (value: number) => void }) {
  const blank = Number.isNaN(value);
  return <input {...rest} className={className} type="number" required aria-invalid={blank || rest["aria-invalid"]} data-number-blank={blank ? "" : undefined}
    value={blank ? "" : value} onChange={event => onChange(numberFromInput(event.target.value))} />;
}

/** True when a draft holds an emptied number box (`NaN`) anywhere; a screen that saves without a form checks this. */
export function hasBlankNumber(value: unknown): boolean {
  if (typeof value === "number") return Number.isNaN(value);
  if (value && typeof value === "object") return Object.values(value).some(hasBlankNumber);
  return false;
}
