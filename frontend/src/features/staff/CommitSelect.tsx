import { t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState, type SelectHTMLAttributes } from "react";

import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { focusIsLost } from "../../components/ui/dialogFocus";

/**
 * A select whose choice takes effect at once when picked with a pointer, but waits for a button when the keyboard
 * changed it (WCAG 3.2.2, screens-01b F25). Arrowing through a closed select fires a change at every value it passes,
 * so saving or navigating on each one would act on choices nobody made. A waiting choice says that it is not saved yet,
 * and pressing the button, which then disappears, gives the focus back to the select (screens-01b-r2 F7).
 */
export function CommitSelect({ value, onCommit, commitLabel, disabled, children, ...rest }:
  Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange"> & { value: string; onCommit: (value: string) => void; commitLabel?: string }) {
  const [held, setHeld] = useState<string | null>(null);
  useUnsavedWork(held !== null);
  const keyed = useRef(false);
  const select = useRef<HTMLSelectElement>(null);
  const refocus = useRef(false);
  const noteId = useId();
  // Most callers disable the select while they save, which drops the focus: hand it back when the save is over.
  useEffect(() => {
    if (disabled || !refocus.current) return;
    if (focusIsLost()) select.current?.focus();
  }, [disabled]);
  return <span className="flex min-w-0 flex-wrap items-center gap-2">
    <select {...rest} ref={select} aria-describedby={[rest["aria-describedby"], held !== null ? noteId : ""].filter(Boolean).join(" ") || undefined}
      disabled={disabled} value={held ?? value}
      onKeyDown={event => { if (event.key !== "Tab") keyed.current = true; }}
      onPointerDown={() => { keyed.current = false; }}
      onFocus={() => { refocus.current = false; }}
      onBlur={() => { keyed.current = false; }}
      onChange={event => {
        const next = event.target.value;
        if (keyed.current) { setHeld(next === value ? null : next); return; }
        setHeld(null);
        onCommit(next);
      }}>{children}</select>
    {held !== null ? <LiveStatus as="span" id={noteId} className="text-sm text-muted">{t`Not saved yet`}</LiveStatus> : null}
    {held !== null ? <button type="button" className="desk-button" data-settings-unsaved disabled={disabled}
      onClick={() => { const next = held; setHeld(null); select.current?.focus(); refocus.current = true; onCommit(next); }}>{commitLabel ?? t`Save this choice`}</button> : null}
  </span>;
}
