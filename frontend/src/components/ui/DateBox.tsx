import { useEffect, useId, useRef, type ComponentProps } from "react";

import { dateProblem } from "../../lib/dateProblem";

/**
 * A date or date-and-time box. A browser hands on a mistyped year such as 20266 as text that no helper can read, and
 * read as "none" that gave access with no end. The box says so itself, and as a native validity problem it stops the
 * submit of the form it is in (that form must not have `noValidate`). A half-typed date is stopped by the browser.
 */
export function DateBox({ value, "aria-describedby": describedBy, "aria-invalid": invalid, ...props }:
  Omit<ComponentProps<"input">, "type" | "value" | "ref"> & { type: "date" | "datetime-local"; value: string }) {
  const box = useRef<HTMLInputElement>(null);
  const id = useId();
  const problem = dateProblem(value);
  useEffect(() => { box.current?.setCustomValidity(problem); }, [problem]);
  return <>
    <input {...props} ref={box} value={value} aria-invalid={problem ? true : invalid}
      aria-describedby={[describedBy, problem ? id : null].filter(Boolean).join(" ") || undefined} />
    {problem ? <span id={id} role="alert" className="text-xs font-normal normal-case tracking-normal text-danger">{problem}</span> : null}
  </>;
}
