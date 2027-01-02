import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { FlowLayout } from "../../components/layouts";
import { ErrorText } from "../../components/ui";
import { BackupReleaseNote } from "./BackupArchiveRows";
import type { BackupArchive, RestoreOperation } from "./backupApi";
import { ConfirmWordInput } from "../../components/ui/ConfirmWordInput";

export function BackupRestoreDialog({ archives, pending, error, onCancel, onRestore }: {
  archives: BackupArchive[]; pending: boolean; error: Error | null; onCancel: () => void;
  onRestore: (id: string, kind: RestoreOperation["kind"]) => void;
}) {
  const [archiveId, setArchiveId] = useState(archives[0]?.id ?? "");
  const [kind, setKind] = useState<RestoreOperation["kind"]>("rollback_in_place");
  const chosen = archives.find(archive => archive.id === archiveId);
  const otherRelease = chosen?.restores_on_this_release === false;
  const [confirmation, setConfirmation] = useState("");
  // P4-F6: the word the operator is told to type is the word that is checked, in every locale.
  const word = t({ context: "Typed to confirm a deployment restore", message: "deployment" });
  const confirmed = confirmation.trim().toLocaleLowerCase() === word.toLocaleLowerCase();
  return <FlowLayout presentation="dialog" open title={t`Restore this deployment`} subject={t`Review the archive and recovery kind. A restore replaces live deployment data.`}
    state={{ status: "ready" }} current="review" steps={[{ key: "review", label: t`Review restore`, state: "current" }]}
    work={<div className="grid gap-4">
      <label className="grid gap-2 text-sm">{t`Backup archive`}<select className="desk-input max-w-full" value={archiveId} onChange={event => setArchiveId(event.target.value)}>{archives.map(archive => <option key={archive.id} value={archive.id}>{new Date(archive.created_at).toLocaleString(formatLocale())} … {archive.id}</option>)}</select></label>
      {chosen ? <div role="status"><BackupReleaseNote archive={chosen} /></div> : null}
      <label className="grid gap-2 text-sm">{t`Recovery kind`}<select className="desk-input max-w-full" value={kind} onChange={event => setKind(event.target.value as RestoreOperation["kind"])}><option value="rollback_in_place">{t`Roll back in place`}</option><option value="disaster">{t`Disaster recovery`}</option></select></label>
      <label className="grid gap-2 text-sm">{t`Type ${ph({ word })} to confirm`}<ConfirmWordInput value={confirmation} onChange={event => setConfirmation(event.target.value)} /></label>
      <p className="text-sm text-danger">{t`All users may lose access while the restore runs. Review the all-table report before the final decision.`}</p>
      {error ? <ErrorText message={error.message} /> : null}
    </div>}
    footer={{ next: { label: t`Start restore…`, tone: "danger", disabled: !archiveId || !confirmed || otherRelease, disabledReason: otherRelease ? t({ id: "backup.release.blocked", message: "This backup needs another release. Choose a different one." })
      : t`Choose an archive and type ${ph({ word })} to continue.`, pending, pendingLabel: t`Requesting restore…`, onClick: () => onRestore(archiveId, kind) } }}
    onCancel={onCancel} />;
}
