import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, type MouseEvent } from "react";
import { fieldErrors } from "../../lib/api/errors";

/** The form's fields by API key: the control's DOM `id` and its visible label. */
export type FormErrorFields = Record<string, { id: string; label: string }>;
export type FormErrorSummaryProps = { error: unknown; fields: FormErrorFields; title?: string };

/** UX-8.4: after a failed submit with several field errors, a focusable summary at the top of the
 * form links to each field; with one field error, focus moves straight to that field. Inline errors
 * (`Field error=`) stay. Renders nothing for an error that is not a field validation body, so the
 * form's usual error line keeps handling those. Focus moves once per new `error` object. */
export function FormErrorSummary({ error, fields, title = t`Check the highlighted fields` }: FormErrorSummaryProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const errors = fieldErrors(error);
  const items = Object.entries(errors).map(([key, message]) => ({ key, message, field: fields[key] }));
  const single = items.length === 1 && items[0].field ? items[0].field : null;
  const fieldsRef = useRef(fields);
  fieldsRef.current = fields;
  useEffect(() => {
    const current = fieldErrors(error);
    const keys = Object.keys(current);
    if (!keys.length) return;
    const only = keys.length === 1 ? fieldsRef.current[keys[0]] : undefined;
    const target = only ? document.getElementById(only.id) : ref.current;
    target?.focus();
  }, [error]);
  if (!items.length || single) return null;
  const jump = (id: string) => (event: MouseEvent) => {
    const control = document.getElementById(id);
    if (!control) return;
    event.preventDefault();
    control.focus();
    control.scrollIntoView?.({ block: "center" });
  };
  return <div ref={ref} role="group" tabIndex={-1} aria-labelledby={titleId}
    className="grid gap-2 rounded-control border border-danger-line bg-panel p-4 text-sm text-danger focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
    <p id={titleId} className="font-semibold">{title}</p>
    <ul className="grid gap-1">
      {items.map(({ key, message, field }) => <li key={key} className="break-words">
        {field ? <a href={`#${field.id}`} className="underline" onClick={jump(field.id)}>{t`${ph({ fieldLabel: field.label })}: ${message}`}</a> : message}
      </li>)}
    </ul>
  </div>;
}
