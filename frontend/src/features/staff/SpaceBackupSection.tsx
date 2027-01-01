import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyState, ErrorText, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import { ACTIVE_RESTORE_STAGES, listSpaceBackups, listSpaceRestores, requestSpaceBackup, startSpaceRestore } from "./spaceRestoreApi";
import { refreshRestoredSpace, SpaceRestoreFlow } from "./SpaceRestoreFlow";
import { backupArchiveStatusLabel, filesMissingLabel, lastCompleteLabel, spaceRestoreStageLabel, uploadsCheckedLabel } from "./backupLabels";
import type { BackupArchive } from "./backupApi";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

const TRIGGER = (): Record<string, string> => ({ nightly: t`Nightly`, on_demand: t`Back up now`, safety: t`Before a restore`,
  extracted: t`From a whole-platform backup` });

const backingUp = (row: BackupArchive) => ["pending", "running", "promoting"].includes(row.status);

/** One space's restore points, "Back up now" and its restores (superadmin, #111 SEAMLESS). */
export function SpaceBackupSection({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [openRestore, setOpenRestore] = useState<string | null>(null);
  const backupsKey = ["space-backups", makerspaceId];
  const backups = useQuery({ queryKey: backupsKey, queryFn: () => listSpaceBackups(makerspaceId),
    refetchInterval: query => query.state.data?.some(backingUp) ? 2000 : false });
  const restores = useQuery({ queryKey: ["space-restores", makerspaceId], queryFn: () => listSpaceRestores(makerspaceId),
    refetchInterval: (state) => (state.state.data?.some(row => ACTIVE_RESTORE_STAGES.includes(row.stage)) ? 3000 : false) });
  const applying = useRef(new Set<string>());
  useEffect(() => {
    for (const op of restores.data ?? []) {
      if (op.stage === "applying") applying.current.add(op.id);
      else if (applying.current.delete(op.id) && op.stage === "completed" && op.id !== openRestore) refreshRestoredSpace(client, op);
    }
  }, [client, openRestore, restores.data]);
  const backupNow = useMutation({ mutationFn: () => requestSpaceBackup(makerspaceId),
    onSuccess: (started) => {
      client.setQueryData<BackupArchive[]>(backupsKey, current => [
        started, ...(current ?? []).filter(row => row.id !== started.id),
      ]);
      return client.invalidateQueries({ queryKey: backupsKey });
    } });
  const restore = useMutation({ mutationFn: (archive: string) => startSpaceRestore(makerspaceId, archive),
    onSuccess: (op) => { setOpenRestore(op.id); return client.invalidateQueries({ queryKey: ["space-restores", makerspaceId] }); } });
  const active = restores.data?.find(row => ACTIVE_RESTORE_STAGES.includes(row.stage));
  const points = (backups.data ?? []).filter(row => row.status === "available" || backingUp(row));
  const inProgress = points.some(backingUp);
  return <div className="grid gap-4">
    <div className="flex flex-wrap items-center gap-3">
      <button className="desk-button-primary" type="button" disabled={backupNow.isPending || inProgress || !backups.isSuccess} onClick={() => backupNow.mutate()}>
        {backupNow.isPending ? <><BoxArt size={16} mono />{t`Starting backup…`}</> : t`Back up now`}</button>
      {inProgress ? <LiveStatus as="span" className="text-sm text-muted">{t`Backup in progress.`}</LiveStatus> : null}
    </div>
    {backupNow.error ? <ErrorText message={backupNow.error.message} /> : null}
    {active ? <ListRow title={t`Restore in progress`} identity={{ kind: "date", date: active.created_at }}
      meta={<StatusPill label={spaceRestoreStageLabel(active.stage)} tone="warn" />}
      right={<button className="desk-button" type="button" onClick={() => setOpenRestore(active.id)}>{t`Open`}</button>} /> : null}
    {restores.isError ? <ErrorText resource={t`the restores of this space`} onRetry={isRetryable(restores.error) ? () => { void restores.refetch(); } : undefined} /> : null}
    {backups.isError ? <ErrorText resource={t`restore points`} onRetry={isRetryable(backups.error) ? () => { void backups.refetch(); } : undefined} /> : null}
    {backups.isSuccess && !points.length ? <EmptyState message={t`No restore points for this space yet. Back it up now, or wait for tonight's backup.`} /> : null}
    <ul className="grid gap-3" aria-label={t`Restore points`}>{points.map(row => <li key={row.id}><ListRow
      title={TRIGGER()[row.trigger] ?? t`Backup`} identity={{ kind: "date", date: row.completed_at ?? row.created_at }}
      meta={<><RelativeTime date={row.completed_at ?? row.created_at} /> · {row.size_bytes ? `${(row.size_bytes / 1024 / 1024).toFixed(1)} MB` : "—"}{row.status === "available" && row.files_missing
        ? <> <StatusPill tone="warn" label={filesMissingLabel(row.files_missing)} /></> : null}
        {row.uploads_still_checked ? <span className="mt-1 block">{uploadsCheckedLabel(row.uploads_still_checked)}</span> : null}
        {row.last_complete_until ? <span className="mt-1 block">{lastCompleteLabel(row.last_complete_until)}</span> : null}</>}
      right={backingUp(row) ? <StatusPill tone="warn" label={backupArchiveStatusLabel(row.status)} />
        : row.restorable_in_app
        ? <button className="desk-button-danger-outline" type="button" disabled={!restores.data || Boolean(active) || restore.isPending}
            onClick={() => restore.mutate(row.id)}>{t`Restore…`}</button>
        : <span className="text-sm text-muted">{t`Not restorable here`}</span>} /></li>)}</ul>
    {restore.error ? <ErrorText message={restore.error.message} /> : null}
    {restores.data?.filter(row => !ACTIVE_RESTORE_STAGES.includes(row.stage)).slice(0, 5).map(row => <ListRow key={row.id}
      title={t`Restore ${ph({ spaceRestoreStageLabel: spaceRestoreStageLabel(row.stage) })}`} identity={{ kind: "date", date: row.created_at }}
      meta={row.error_detail || (row.finished_at ? <RelativeTime date={row.finished_at} /> : null)}
      right={<button className="desk-button" type="button" onClick={() => setOpenRestore(row.id)}>{t`Details`}</button>} />)}
    {openRestore ? <SpaceRestoreFlow restoreId={openRestore} onClose={() => setOpenRestore(null)} /> : null}
  </div>;
}
