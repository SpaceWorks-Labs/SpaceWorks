import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import type { HealthCard } from "../platformSpaces/spacesApi";
import { useArchiveKeyJob, type ArchiveJob, type StaleArchive } from "./spaceKeysApi";
import { TypedConfirmDialog } from "./TypedConfirmDialog";

const TONES = { queued: "neutral", running: "warn", done: "success", failed: "danger" } as const;
/** The job pill: which action, in which state, as one message. */
function jobLabel(job: ArchiveJob) {
  const states = { queued: t`Queued`, running: t`Working`, done: t`Done`, failed: t`Failed` };
  const state = states[job.state];
  return job.action === "purge" ? t`Purge: ${state}` : t`Re-encrypt: ${state}`;
}
/** A failed job's code (backend backup/space_archive_keys.py); an unknown one shows as sent. */
const errorLabel = (code: string) => code === "not_queued" ? t`could not be queued` : code === "failed" ? t`failed` : code;
type Pending = { row: StaleArchive; action: "reencrypt" | "purge" };

/** This space's own archives still on a retired backup key: re-encrypt to today's keys, or purge. */
export function StaleArchivesList({ card, rows }: { card: HealthCard; rows: StaleArchive[] }) {
  const job = useArchiveKeyJob(card.id);
  const [pending, setPending] = useState<Pending | null>(null);
  const open = (next: Pending) => { job.reset(); setPending(next); };
  if (!rows.length) return <p className="text-sm text-muted">{t`No archive of this space is on a retired backup key.`}</p>;
  return <div className="grid gap-2">
    {rows.map(row => {
      const working = row.job?.state === "queued" || row.job?.state === "running";
      return <ListRow key={row.id} title={t`Archive ${ph({ id: row.id.slice(0, 8) })}`}
        meta={<>{row.completed_at ? <Trans>made <RelativeTime date={row.completed_at} inline exact /></Trans> : t`not finished`}
          {row.job?.error_code ? ` · ${errorLabel(row.job.error_code)}` : ""}</>}
        right={<div className="flex flex-wrap items-center gap-2">
          {row.job ? <StatusPill label={jobLabel(row.job)} tone={TONES[row.job.state]} /> : null}
          {row.reencryptable ? <button type="button" className="desk-button" disabled={working}
            onClick={() => open({ row, action: "reencrypt" })}>{t`Re-encrypt…`}</button> : null}
          <button type="button" className="desk-button-danger-outline" disabled={working}
            onClick={() => open({ row, action: "purge" })}>{t`Purge…`}</button>
        </div>} />;
    })}
    {pending ? <TypedConfirmDialog title={pending.action === "purge" ? t`Purge this archive` : t`Re-encrypt this archive`}
      confirmLabel={pending.action === "purge" ? t`Purge for good` : t`Re-encrypt`} expected={card.slug} hint={t`The space's web address name, exactly.`}
      message={pending.action === "purge" ? t`The archive's files are deleted now. It can no longer be restored.`
        : t`The archive is opened with this server's key and written again to today's keys, in the background.`}
      pending={job.isPending} error={job.error} onCancel={() => setPending(null)}
      onConfirm={typed => job.mutate({ archiveId: pending.row.id, action: pending.action, confirm_slug: typed },
        { onSuccess: () => { toast(t`Archive job queued.`); setPending(null); } })} /> : null}
  </div>;
}
