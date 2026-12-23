import { t } from "@lingui/core/macro";
import { useRef, useState, type SelectHTMLAttributes } from "react";

/**
 * A select whose choice takes effect at once when picked with a pointer, but waits for a button when the keyboard
 * changed it (WCAG 3.2.2, screens-01b F25). Arrowing through a closed select fires a change at every value it passes,
 * so saving or navigating on each one would act on choices nobody made.
 */
export function CommitSelect({ value, onCommit, commitLabel, disabled, children, ...rest }:
  Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange"> & { value: string; onCommit: (value: string) => void; commitLabel?: string }) {
  const [held, setHeld] = useState<string | null>(null);
  const keyed = useRef(false);
  return <span className="flex min-w-0 flex-wrap items-center gap-2">
    <select {...rest} disabled={disabled} value={held ?? value}
      onKeyDown={event => { if (event.key !== "Tab") keyed.current = true; }}
      onPointerDown={() => { keyed.current = false; }}
      onBlur={() => { keyed.current = false; }}
      onChange={event => {
        const next = event.target.value;
        if (keyed.current) { setHeld(next === value ? null : next); return; }
        setHeld(null);
        onCommit(next);
      }}>{children}</select>
    {held !== null ? <button type="button" className="desk-button" data-settings-unsaved disabled={disabled}
      onClick={() => { const next = held; setHeld(null); onCommit(next); }}>{commitLabel ?? t`Save this choice`}</button> : null}
  </span>;
}
