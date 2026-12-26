import { t } from "@lingui/core/macro";
import { useState, type InputHTMLAttributes } from "react";
import { boxText, typedNumberOrNaN } from "../../lib/typedNumber";

/**
 * What a number box means: an emptied box is `NaN` ("nothing entered"), never 0 (class 2105, screens-01b F13), and so
 * is text the browser could not read or that is not one clear number (decision 2326). A box of type "number" gives its
 * value with a point as decimal sign whatever the language, hence "en-US".
 */
export const numberFromInput = (raw: string, decimals = 6) => typedNumberOrNaN(raw, decimals, "en-US");

/**
 * A number box that can be emptied to type a new value. While it is empty the draft holds `NaN`, the box is marked
 * invalid, and because it is `required` the browser refuses to submit its form. A screen that saves without a form
 * checks `hasBlankNumber` through `useBlankNumberCheck`, which finds the box by its `data-number-blank` mark.
 */
const refuse = (bad: boolean) => (box: HTMLInputElement | null) => { box?.setCustomValidity(bad ? t`Enter a number.` : ""); };

export function NumberInput({ value, onChange, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { value: number; onChange: (value: number) => void }) {
  const blank = Number.isNaN(value);
  const [typed, setTyped] = useState("");
  return <input {...rest} ref={refuse(blank)} className={className} type="number" required aria-invalid={blank || rest["aria-invalid"]} data-number-blank={blank ? "" : undefined}
    value={shownText(typed, value, blank ? "" : value)} onChange={event => { setTyped(event.target.value); onChange(numberFromInput(boxText(event.target))); }} />;
}

/**
 * What the box shows: the person's own text while it still means the value the draft holds, so a refused "1e3" stays
 * on screen to be corrected instead of the box emptying itself (line-web-04b r5 F5); otherwise the draft's value.
 */
function shownText(typed: string, value: number | null, otherwise: string | number, decimals = 6) {
  const meant = typed.trim() === "" ? (value === null ? null : Number.NaN) : numberFromInput(typed, decimals);
  return Object.is(meant, value) ? typed : otherwise;
}

/**
 * A number box that may be left empty: empty is `null` (for example "no limit"). Text the browser could not read, or
 * that is not one clear number, is `NaN` and the box is marked "unreadable", so `hasBlankNumber` and
 * `useBlankNumberCheck` refuse the save rather than reading it as empty (decision 2326, line-web-04b r4 F3).
 */
export function OptionalNumberInput({ value, onChange, decimals = 6, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { decimals?: number; value: number | null; onChange: (value: number | null) => void }) {
  const bad = typeof value === "number" && Number.isNaN(value);
  const [typed, setTyped] = useState("");
  return <input {...rest} ref={refuse(bad)} className={className} type="number" aria-invalid={bad || rest["aria-invalid"]} data-number-blank={bad ? "unreadable" : undefined}
    value={shownText(typed, value, value === null || bad ? "" : value, decimals)} onChange={event => {
      setTyped(event.target.value);
      const text = boxText(event.target);
      onChange(text.trim() === "" ? null : numberFromInput(text, decimals));
    }} />;
}

/** True when a draft holds an emptied number box (`NaN`) anywhere; a screen that saves without a form checks this. */
export function hasBlankNumber(value: unknown): boolean {
  if (typeof value === "number") return Number.isNaN(value);
  if (value && typeof value === "object") return Object.values(value).some(hasBlankNumber);
  return false;
}
