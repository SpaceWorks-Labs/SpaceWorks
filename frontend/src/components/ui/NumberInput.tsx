import type { InputHTMLAttributes } from "react";

/** What a number box means: an emptied box is `NaN` ("nothing entered"), never 0 (class 2105, screens-01b F13). */
export const numberFromInput = (raw: string) => raw.trim() === "" ? Number.NaN : Number(raw);

/**
 * A number box that can be emptied to type a new value. While it is empty the draft holds `NaN`, the box is marked
 * invalid, and because it is `required` the browser refuses to submit its form. A screen that saves without a form
 * must check `Number.isNaN` itself.
 */
export function NumberInput({ value, onChange, className = "desk-input", ...rest }:
  Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & { value: number; onChange: (value: number) => void }) {
  const blank = Number.isNaN(value);
  return <input {...rest} className={className} type="number" required aria-invalid={blank || undefined}
    value={blank ? "" : value} onChange={event => onChange(numberFromInput(event.target.value))} />;
}
