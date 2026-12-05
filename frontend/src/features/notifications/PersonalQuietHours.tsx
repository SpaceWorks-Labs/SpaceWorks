import { t } from "@lingui/core/macro";
import type { Selection } from "./channelsApi";

export function PersonalQuietHours({ value, disabled, onChange }: {
  value: Selection["quiet_hours"]; disabled: boolean; onChange: (value: Selection["quiet_hours"]) => void;
}) {
  const enabled = !!value?.start;
  const schedule = { start: value?.start ?? "22:00", end: value?.end ?? "08:00",
    timezone: value?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone };
  return <div className="grid gap-2">
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" checked={enabled} disabled={disabled}
        onChange={event => onChange(event.target.checked ? schedule : {})} />{t`Quiet hours for this category`}
    </label>
    {enabled ? <div className="flex flex-wrap gap-3">
      <label className="grid gap-1 text-sm">{t`From`}<input type="time" value={schedule?.start ?? "22:00"} disabled={disabled}
        onChange={event => onChange({ ...schedule, start: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Until`}<input type="time" value={schedule?.end ?? "08:00"} disabled={disabled}
        onChange={event => onChange({ ...schedule, end: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Timezone`}<input type="text" value={schedule?.timezone ?? ""} disabled={disabled}
        onChange={event => onChange({ ...schedule, timezone: event.target.value })} /></label>
    </div> : null}
    <p className="text-xs text-muted">{t`Your inbox records immediately. Optional push, SMS and WhatsApp wait until quiet hours end. Required security confirmations arrive immediately.`}</p>
  </div>;
}
