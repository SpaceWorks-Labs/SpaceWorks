import { LogoLoader } from "../../components/LogoLoader";
import { ph, plural, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { ErrorText, RelativeTime } from "../../components/ui";
import { getBackupSchedule } from "./spaceRestoreApi";
import { isRetryable } from "../../lib/api/errors";
import { ScrollRegion } from "../../components/ui/ScrollRegion";

const UPDATE_GUIDE = "https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/install-and-update.md";

/** One schedule view: the whole-platform nightly backup and every space's nightly backup. */
export function BackupScheduleView({ onPickSpace }: { onPickSpace: (makerspaceId: number) => void }) {
  const schedule = useQuery({ queryKey: ["backup-schedule"], queryFn: getBackupSchedule });
  if (schedule.isError) return <ErrorText resource={t`the backup schedule`} onRetry={isRetryable(schedule.error) ? () => { void schedule.refetch(); } : undefined} />;
  const data = schedule.data;
  if (!data) return <LogoLoader label={t`Loading the schedule…`} />;
  return <div className="grid gap-3 text-sm">
    <p><strong>{data.automatic_backups_enabled ? t`Automatic backups are on.` : t`Automatic backups are off.`}</strong>{" "}{t`Whole platform: ${ph({ platformNightly: data.platform_nightly })}. Each space: ${ph({ spacesNightly: data.spaces_nightly })}. Nightly backups keep ${ph({ dailyKeepDays: data.daily_keep_days })} days plus ${ph({ weeklyKeepWeeks: data.weekly_keep_weeks })} weekly copies; “Back up now” keeps ${ph({ onDemandKeepDays: data.on_demand_keep_days })} days.`}</p>
    {!data.server_restore_key_configured ? <p className="text-danger">{t`This server has no restore key yet, so one-space backups cannot be restored in the app. Run the installer again and choose Update to add it.`}{" "}
      <a className="desk-link" href={UPDATE_GUIDE} target="_blank" rel="noreferrer">{t`How to update ↗`}</a></p> : null}
    {data.spaces_missed ? <p className="text-danger">{plural(ph({ missed: data.spaces_missed }), {
      one: "# space has no finished automatic backup from the last night. The table shows when each space was last backed up.",
      other: "# spaces have no finished automatic backup from the last night. The table shows when each space was last backed up.",
    })}</p> : null}
    <ScrollRegion label={t`Backups per space`}><table className="w-full text-left">
      <thead><tr><th scope="col" className="py-2">{t`Space`}</th><th scope="col">{t`Last nightly`}</th><th scope="col">{t`Last backup`}</th></tr></thead>
      <tbody>{(data.spaces ?? []).map(row => <tr key={row.makerspace_id} className="border-t border-line">
        <td className="py-2"><button className="underline" type="button" onClick={() => onPickSpace(row.makerspace_id)}>{row.name}</button></td>
        <td>{row.move_stopped ? t`A move of this space stopped and it is still paused, so it is not backed up here. Finish the move, or reopen the space on its Move a space page.`
          : row.not_backed_up_here ? t`Not backed up here: it is being moved or has moved.`
          : row.last_nightly_at ? <RelativeTime date={row.last_nightly_at} /> : t`Never`}</td>
        <td>{row.last_backup_at ? <RelativeTime date={row.last_backup_at} /> : t`Never`}</td></tr>)}</tbody>
    </table></ScrollRegion>
  </div>;
}
