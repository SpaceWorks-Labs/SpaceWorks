import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";

type Props = {
  label: string;
  kind: "material" | "colour";
  values: string[];
  disabled?: boolean;
  onChange: (values: string[]) => void;
};

/**
 * line-web-02-r7 F2: whole sentences per kind, chosen at render time. A sentence glued around a translated noun cannot
 * agree in gender ("Neues Material", "Neue Farbe") and lowercasing it is wrong where nouns are capitalised.
 */
function presetMessages(kind: Props["kind"]) {
  return kind === "material" ? {
    blank: t`Material cannot be blank.`,
    duplicate: t`This material already exists.`,
    draft: t`New material`,
    add: t`Add material`,
    remove: (value: string) => t`Remove material ${ph({ value })}`,
  } : {
    blank: t`Colour cannot be blank.`,
    duplicate: t`This colour already exists.`,
    draft: t`New colour`,
    add: t`Add colour`,
    remove: (value: string) => t`Remove colour ${ph({ value })}`,
  };
}

export function CapabilityPresetListEditor({ label, kind, values, disabled = false, onChange }: Props) {
  const inputId = useId();
  const errorId = useId();
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const messages = presetMessages(kind);

  const addValue = () => {
    const value = draft.trim();
    if (!value) {
      setError(messages.blank);
      return;
    }
    if (values.some((existing) => existing.toLocaleLowerCase() === value.toLocaleLowerCase())) {
      setError(messages.duplicate);
      return;
    }
    onChange([...values, value]);
    setDraft("");
    setError("");
  };

  return (
    <fieldset className="grid gap-2 rounded-lg border border-line p-3" disabled={disabled}>
      <legend className="eyebrow px-1">{label}</legend>
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <label className="eyebrow grid gap-1" htmlFor={inputId}>
          {messages.draft}
          <input
            id={inputId}
            className="desk-input min-h-11 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            value={draft}
            aria-describedby={error ? errorId : undefined}
            onChange={(event) => { setDraft(event.target.value); setError(""); }}
          />
        </label>
        <button className="desk-button min-h-11 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" type="button" onClick={addValue}>
          {messages.add}
        </button>
      </div>
      {error ? <p id={errorId} className="text-sm text-danger" role="alert">{error}</p> : null}
      {values.length ? (
        <ul className="flex flex-wrap gap-2">
          {values.map((value) => (
            <li key={value} className="flex items-center gap-1 rounded-lg bg-surface p-1 pl-3 text-sm text-ink">
              <span>{value}</span>
              <button
                aria-label={messages.remove(value)}
                className="desk-button-ghost min-h-11 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
                type="button"
                onClick={() => onChange(values.filter((existing) => existing !== value))}
              >
                {t`Remove`}</button>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-muted">{t`No presets. The consumable form will use free text.`}</p>}
    </fieldset>
  );
}
