import { ph, t } from "@lingui/core/macro";
import { EmptyState, ErrorText, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import { toneSurfaceClasses } from "../../components/ui/tones";
import type { BackupArchive } from "./backupApi";
import { backupArchiveStatusLabel, filesMissingLabel, lastCompleteLabel, uploadsCheckedLabel } from "./backupLabels";

export function ArchiveDisclosure({ deployment }: { deployment: boolean }) {
  return <p className={`rounded-xl border p-4 text-sm ${toneSurfaceClasses.warn}`}>{deployment ? t`This deployment archive contains production data and continuity secrets, encrypted to the configured age recipient. Downloaded copies are outside makerspace purge guarantees; delete retained copies separately.` : t`This makerspace archive contains this makerspace's live data, encrypted to the configured age recipient. Downloaded copies are outside makerspace purge guarantees; delete retained copies separately.`}</p>;
}
/** Which release a whole-server backup needs, where people pick one. */
export function BackupReleaseNote({ archive }: { archive: BackupArchive }) {
  const release = archive.made_with_release;
  if (archive.scope !== "deployment" || (!release && archive.restores_on_this_release !== false)) return null;
  return <span className="mt-2 grid gap-1 text-sm">
    {release ? <span>{t({ id: "backup.release.only", message: `Restores only on release ${ph({ release })}, which made it.` })}</span> : null}
    {archive.restores_on_this_release === false ? <span className="text-warn-ink">{archive.release_command
      ? t({ id: "backup.release.otherCommand", message: "This server runs another release. Get the right one on the server first:" })
      : t({ id: "backup.release.other", message: "This server runs another release, so this backup can't be restored here. Backups made before 1.0.0 don't name their release." })}</span> : null}
    {archive.release_command ? <code className="break-all">{archive.release_command}</code> : null}
    {archive.release_command?.startsWith("curl") ? <span>{t({ id: "backup.release.emptyServer", message: "Use a new, empty server. An older release can't be put on this one. Installed from a fork? Add --repo and its owner/name." })}</span> : null}
  </span>;
}
export function BackupArchiveRows({ rows, onDownload, downloading }: { rows: BackupArchive[]; onDownload: (id: string) => void; downloading?: string }) {
  return <div className="grid gap-3">{!rows.length ? <EmptyState message={t`No backups yet. Create one before you change anything big.`} /> : rows.map(row => <ListRow key={row.id}
    title={row.scope === "deployment" ? t`Full deployment` : t`Makerspace`} identity={{ kind: "date", date: row.created_at }}
    meta={<><RelativeTime date={row.created_at} /> · {row.size_bytes ? `${(row.size_bytes / 1024 / 1024).toFixed(1)} MB` : "—"} … <StatusPill label={row.status === "available" && row.files_missing ? filesMissingLabel(row.files_missing) : backupArchiveStatusLabel(row.status)}
        tone={row.status === "available" && row.files_missing ? "warn" : row.status === "available" ? "success" : row.status === "failed" ? "danger" : "neutral"} />
      {row.failure_detail ? <span className="mt-2 block"><ErrorText message={row.failure_detail} /></span> : null}<BackupReleaseNote archive={row} />
      {row.uploads_still_checked ? <span className="mt-2 block">{uploadsCheckedLabel(row.uploads_still_checked)}</span> : null}
      {row.last_complete_until ? <span className="mt-2 block">{lastCompleteLabel(row.last_complete_until)}</span> : null}</>}
    right={row.status === "available" ? <button className="desk-button" type="button" disabled={downloading === row.id} onClick={() => onDownload(row.id)}>{downloading === row.id ? t`Preparing link…` : t`Download`}</button> : undefined} />)}</div>;
}
