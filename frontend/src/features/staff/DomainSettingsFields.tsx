import { t } from "@lingui/core/macro";
import { useId, useState, type ReactNode } from "react";

import { ErrorText, SettingsRow } from "../../components/ui";
import { SettingsEditorActions } from "./SettingsEditorActions";
import type { DomainSettingValues } from "./domainSettingsApi";
import { wireFieldErrors } from "./fieldErrorWiring";
import { audienceLabels, useStaffMembershipOn } from "./EventAudienceOptions";

type Field = keyof DomainSettingValues;
type Draft = Partial<Record<Field, string | boolean>>;
type Audience = NonNullable<DomainSettingValues["event_default_registration_audience"]>;
type FieldProblem = { field: Field; message: string };

const copy = (): Record<Field, { label: string; helper: string }> => ({
  event_default_registration_audience: {
    label: t`Default registration audience`,
    helper: t`New events and recurring series start with this audience. Existing events keep theirs.`,
  },
  event_reminder_lead_hours: {
    label: t`Event reminder lead hours`,
    helper: t`Hours before a confirmed event to email members, for example: 24, 2. Leave blank to disable.`,
  },
  booking_requester_notifications_enabled: {
    label: t`Email booking requesters`,
    helper: t`Default for booking submitted, confirmed and rejected emails. Each space may override it.`,
  },
  booking_reminder_lead_hours: {
    label: t`Booking reminder lead hours`,
    helper: t`Hours before a confirmed booking to email the booker, for example: 24, 2. Leave blank to disable.`,
  },
  filament_low_stock_threshold_grams: {
    label: t`Filament low-stock threshold (grams)`,
    helper: t`Spools at or below this weight can suggest a reorder. 0 turns it off.`,
  },
});

const audiences = (): [Audience, string][] => [
  ["members", audienceLabels().members], ["accounts", audienceLabels().accounts], ["invite", audienceLabels().invite],
  ["participating_organizations", audienceLabels().participating_organizations],
];
const hoursError = () => t`Enter unique whole hours from 1 to 8760, separated by commas, or leave blank to disable.`;

function toDraft(values: DomainSettingValues): Draft {
  return Object.fromEntries(Object.entries(values).map(([key, value]) =>
    [key, Array.isArray(value) ? value.join(", ") : typeof value === "boolean" ? value : String(value)]));
}

function parseHours(text: string): number[] | null {
  const parts = text.trim() ? text.split(",").map((part) => part.trim()) : [];
  const hours = parts.map(Number);
  const valid = parts.every((part) => /^\d+$/.test(part)) && hours.length <= 100
    && hours.every((hour) => hour >= 1 && hour <= 8760) && new Set(hours).size === hours.length;
  return valid ? hours : null;
}

/** The changed fields, parsed back to the API's types, or the first client-side error. */
function changes(fields: Field[], initial: Draft, draft: Draft): { patch: DomainSettingValues } | { error: FieldProblem } {
  const patch: DomainSettingValues = {};
  for (const field of fields) {
    const value = draft[field];
    if (value === initial[field]) continue;
    if (field === "event_reminder_lead_hours" || field === "booking_reminder_lead_hours") {
      const hours = parseHours(String(value));
      if (!hours) return { error: { field, message: hoursError() } };
      patch[field] = hours;
    } else if (field === "filament_low_stock_threshold_grams") {
      const weight = String(value).trim();
      if (!/^\d+(\.\d{1,2})?$/.test(weight)) return { error: { field, message: t`Enter a weight of 0 or more grams.` } };
      patch[field] = weight;
    } else if (field === "booking_requester_notifications_enabled" && typeof value === "boolean") {
      patch[field] = value;
    } else if (field === "event_default_registration_audience") {
      const audience = audiences().find(([key]) => key === value);
      if (audience) patch[field] = audience[0];
    }
  }
  return { patch };
}

export function DomainSettingsFields({ values, disabled, pending, error, errorOn, onSave, onRetry, lockedFields, renderLock }: {
  values: DomainSettingValues;
  disabled: boolean;
  pending: boolean;
  error?: string;
  errorOn?: (field: string) => string | undefined;
  onSave: (patch: DomainSettingValues) => void;
  onRetry?: () => void;
  /** Fields this caller may not change because the Space Manager locked them (#101). */
  lockedFields?: ReadonlySet<string>;
  /** The lock control or lock notice shown under a field. */
  renderLock?: (field: string, label: string) => ReactNode;
}) {
  const id = useId();
  const [initial] = useState(() => toDraft(values));
  const [draft, setDraft] = useState(initial);
  const [problem, setProblem] = useState<FieldProblem | null>(null);
  const labels = copy();
  // Decision 2150: without the membership module "Members" is not offered (a stored value still shows, disabled).
  const membershipOn = useStaffMembershipOn();
  const fields = Object.keys(initial).filter((key): key is Field => Object.prototype.hasOwnProperty.call(labels, key));
  const dirty = fields.some(field => initial[field] !== draft[field]);
  const wire = wireFieldErrors(field => problem?.field === field ? problem.message : errorOn?.(field), id);
  const set = (field: Field, value: string | boolean) => {
    if (disabled || lockedFields?.has(field)) return;
    setDraft((current) => ({ ...current, [field]: value }));
    setProblem(null);
  };

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (disabled || pending || !dirty) return;
    const result = changes(fields, initial, draft);
    if ("error" in result) { setProblem(result.error); return; }
    setProblem(null);
    onSave(result.patch);
  }

  return <form className="grid min-w-0" onSubmit={submit}>
    {fields.map((field) => {
      const inputId = `${id}-${field}`;
      const value = draft[field];
      const fieldDisabled = disabled || (lockedFields?.has(field) ?? false);
      const fieldError = wire(field);
      return <SettingsRow key={field} label={labels[field].label} helper={labels[field].helper} htmlFor={inputId}>
        <div className="grid min-w-0 gap-2">
          {typeof value === "boolean" ? (
            <label className="min-h-11 flex items-start gap-3 text-sm text-ink">
              <input id={inputId} className="mt-1 h-4 w-4" type="checkbox" checked={value} disabled={fieldDisabled}
                {...fieldError.control} onChange={(event) => set(field, event.target.checked)} />
              <span>{value ? t`On` : t`Off`}</span>
            </label>
          ) : field === "event_default_registration_audience" ? (
            <select id={inputId} className="desk-input w-full min-w-0" value={String(value)} disabled={fieldDisabled}
              {...fieldError.control} onChange={(event) => set(field, event.target.value)}>
              {audiences().filter(([key]) => key !== "members" || membershipOn || initial[field] === "members")
                .map(([key, label]) => <option key={key} value={key} disabled={key === "members" && !membershipOn}>{label}</option>)}
            </select>
          ) : (
            <input id={inputId} className="desk-input w-full min-w-0" value={String(value ?? "")} disabled={fieldDisabled}
              inputMode={field === "filament_low_stock_threshold_grams" ? "decimal" : "numeric"}
              {...fieldError.control} onChange={(event) => set(field, event.target.value)} />
          )}
          {problem?.field === field ? <div role="alert">{fieldError.message}</div> : fieldError.message}
          {renderLock?.(field, labels[field].label)}
        </div>
      </SettingsRow>;
    })}
    <ErrorText message={error} onRetry={onRetry} />
    <SettingsEditorActions dirty={dirty} pending={pending} disabled={disabled || !dirty}
      onDiscard={() => { setDraft(initial); setProblem(null); }} />
  </form>;
}
