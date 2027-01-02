import type { ReactNode } from "react";

type ControlProps = { "aria-invalid"?: true; "aria-describedby"?: string };

/**
 * UX-B: a form whose fields are hand-built `<label>`s (not `Field`) wires a placed 400 message the way `Field` does:
 * `aria-invalid` and `aria-describedby` on the control, the message right under it. `on` is `placeFieldErrors(...).on`;
 * `idPrefix` comes from the form's `useId()` so two copies of a form never share an id.
 */
export function wireFieldErrors(on: (name: string) => string | undefined, idPrefix: string) {
  return (name: string, describedBy?: string): { control: ControlProps; message: ReactNode } => {
    const message = on(name);
    if (!message) return { control: describedBy ? { "aria-describedby": describedBy } : {}, message: null };
    const id = `${idPrefix}-${name}-error`;
    return {
      control: { "aria-invalid": true, "aria-describedby": [describedBy, id].filter(Boolean).join(" ") },
      message: <span id={id} className="text-xs font-normal normal-case tracking-normal text-danger">{message}</span>,
    };
  };
}
