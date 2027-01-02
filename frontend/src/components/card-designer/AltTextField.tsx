// Alt text (CARD-STUDIO-CANVA I10): what a picture shows, for screen readers and the on-screen preview. Never printed. Up to 120
// characters; empty is allowed but the Checks panel warns about a picture left without it.
import { t } from "@lingui/core/macro";
import { useId } from "react";

export const MAX_ALT = 120;

export function AltTextField({ value, onChange, disabled }: { value: string | undefined; onChange: (alt: string | undefined) => void; disabled?: boolean }) {
  const text = value ?? "";
  const id = useId();
  // The label holds only its name (so the field's accessible name is "Alt text"); the hint is attached through aria-describedby.
  return <div className="grid gap-1 text-xs font-semibold text-muted">
    <label htmlFor={id}>{t`Alt text`}</label>
    <input id={id} className="desk-input min-h-11" value={text} maxLength={MAX_ALT} disabled={disabled}
      placeholder={t`Describe the picture in a few words`} aria-describedby={`${id}-help`}
      onChange={(event) => onChange(event.target.value.slice(0, MAX_ALT) || undefined)} />
    <span id={`${id}-help`} className="font-normal">{t`Read aloud by screen readers; never printed.`} {text.length}/{MAX_ALT}</span>
  </div>;
}
