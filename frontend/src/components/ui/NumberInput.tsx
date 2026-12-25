import type { InputHTMLAttributes } from "react";
import { boxText, typedNumberOrNaN } from "../../lib/typedNumber";

/**
 * What a number box means: an emptied box is `NaN` ("nothing entered"), never 0 (class 2105, screens-01b F13), and so
 * is text the browser could not read or that is not one clear number (decision 2326). A box of type "number" gives its
 * value with a point as decimal sign whatever the language, hence "en-US".
 */
export const numberFromInput = (raw: string) => typedNumberOrNaN(raw, 6, "en-US");

/**
 * A number box that can be emptied to type a new value. While it is empty the draft holds `NaN`, the box is marked
 * invalid, and because it is `required` the browser refuses to submit its form. A screen that saves without a form
 * checks `hasBlankNumber` through `useBlankNumberCheck`, which finds the box by its `data-number-blank` mark.
 */
export function NumberInput({ value, onChange, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { value: number; onChange: (value: number) => void }) {
  const blank = Number.isNaN(value);
  return <input {...rest} className={className} type="number" required aria-invalid={blank || rest["aria-invalid"]} data-number-blank={blank ? "" : undefined}
    value={blank ? "" : value} onChange={event => onChange(numberFromInput(boxText(event.target)))} />;
}

/**
 * A number box that may be left empty: empty is `null` (for example "no limit"). Text the browser could not read, or
 * that is not one clear number, is `NaN` and the box is marked "unreadable", so `hasBlankNumber` and
 * `useBlankNumberCheck` refuse the save rather than reading it as empty (decision 2326, line-web-04b r4 F3).
 */
export function OptionalNumberInput({ value, onChange, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { value: number | null; onChange: (value: number | null) => void }) {
  const bad = typeof value === "number" && Number.isNaN(value);
  return <input {...rest} className={className} type="number" aria-invalid={bad || rest["aria-invalid"]} data-number-blank={bad ? "unreadable" : undefined}
    value={value === null || bad ? "" : value} onChange={event => {
      const text = boxText(event.target);
      onChange(text.trim() === "" ? null : numberFromInput(text));
    }} />;
}

/** True when a draft holds an emptied number box (`NaN`) anywhere; a screen that saves without a form checks this. */
export function hasBlankNumber(value: unknown): boolean {
  if (typeof value === "number") return Number.isNaN(value);
  if (value && typeof value === "object") return Object.values(value).some(hasBlankNumber);
  return false;
}
