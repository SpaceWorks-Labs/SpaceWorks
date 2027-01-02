import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorText, RelativeTime, SettingsActions, SettingsRow } from "../../components/ui";
import { parseIntegerDraft } from "../../lib/integerDraft";
import type { BackupSettings } from "./backupApi";
import { DeploymentNotices } from "../deployment/DeploymentNotices";
import type { DeploymentNoticeData } from "../deployment/types";

export function BackupScheduleSettings({ data, pending, onSave, deployment }: { data: BackupSettings; pending: boolean; onSave: (payload: Partial<BackupSettings>, onSaved?: () => void) => void; deployment?: DeploymentNoticeData }) {
  // P4-F12: the typed text is kept as typed; an emptied box is an error, never 0.
  const [draft, setDraft] = useState<string | null>(null);
  const text = draft ?? String(data.retention_days);
  const parsed = parseIntegerDraft(text, 1, 3650);
  const dirty = draft !== null && text !== String(data.retention_days);
  if (deployment?.mode === "managed" || deployment?.profile === "free") return <DeploymentNotices data={deployment} />;
  return <>
    <SettingsRow label={t`Daily full backup`} helper={t`Create a full deployment archive each day. Each is kept ${ph({ dailyKeepDays: data.daily_keep_days })} days, and the first of each week is kept ${ph({ weeklyKeepWeeks: data.weekly_keep_weeks })} weeks.`}>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input className="h-5 w-5 accent-accent" role="switch" aria-label={t`Create a full deployment archive each day`} type="checkbox" checked={data.automatic_backups_enabled} disabled={pending} onChange={event => onSave({ automatic_backups_enabled: event.target.checked })} />{data.automatic_backups_enabled ? t`On` : t`Off`}</label>
      <p className="mt-2 text-sm text-muted">{t`Last successful archive: `}{data.last_success_at ? <RelativeTime date={data.last_success_at} /> : t`Never`}</p>
    </SettingsRow>
    <SettingsRow label={t`Keep on-demand archives for`} helper={t`Archives you request by hand. Choose between 1 and 3,650 days.`}><label className="grid gap-2 text-sm">{t`On-demand archive retention (days)`}<input className="desk-input" type="number" inputMode="numeric" min={1} max={3650} disabled={pending} value={text}
      aria-invalid={Boolean(parsed.error)} aria-describedby={parsed.error ? "backup-retention-error" : undefined} onChange={event => setDraft(event.target.value)} />
      {parsed.error ? <span id="backup-retention-error" className="text-xs text-danger">{parsed.error}</span> : null}</label></SettingsRow>
    {data.last_error ? <ErrorText message={data.last_error} /> : null}
    {dirty ? <SettingsActions onDiscard={() => setDraft(null)} onSave={() => { if (parsed.value !== null) onSave({ retention_days: parsed.value }, () => setDraft(null)); }} pending={pending} disabled={parsed.value === null} /> : null}
  </>;
}
