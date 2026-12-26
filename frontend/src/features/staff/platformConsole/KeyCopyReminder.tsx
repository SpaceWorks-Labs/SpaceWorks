import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { BoxArt } from "../../../components/BoxSpinner";
import { ErrorText } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { isRetryable } from "../../../lib/api/errors";
import { confirmKeyCopy, getBackupSettings } from "../backupApi";
import { actionErrorText } from "../platformSpaces/ActionDialog";

const GUIDE = "https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/hosting/backups.md#copy-the-keys-off-the-server";

function keyText(kind: string) {
  return kind === "platform" ? t`Platform key: opens the backups of the whole server.`
    : t`Restore key: opens the backups of one space, and a space that is moved here.`;
}

/** Decision 2248: stays on the platform pages until a superadmin confirms the key files are copied; comes back after a key change. */
export function KeyCopyReminder() {
  const client = useQueryClient();
  const settings = useQuery({ queryKey: ["backup-settings"], queryFn: getBackupSettings });
  const [checked, setChecked] = useState(false);
  const confirm = useMutation({ mutationFn: confirmKeyCopy, onSuccess: data => {
    client.setQueryData(["backup-settings"], data);
    toast(t`Thank you. The copy is recorded in the audit log.`);
  } });
  // Without this answer nobody would know that a key file still has no copy.
  if (!settings.data && settings.error && isRetryable(settings.error))
    return <div className="mb-6"><ErrorText resource={t`the key file reminder`} onRetry={() => void settings.refetch()} /></div>;
  if (!settings.data?.key_copy_due) return null;
  const files = settings.data.key_copies ?? [];
  return <section aria-labelledby="key-copy-title" className="mb-6 grid gap-4 rounded-xl border-2 border-warn bg-panel p-5">
    <div className="grid gap-1">
      <h2 id="key-copy-title" className="font-display text-lg">{t`Copy your key files off the server`}</h2>
      <p className="text-sm text-muted">{t`If the server is lost and you have no copy of these files, nobody can open your backups.`}</p>
    </div>
    <ul className="grid gap-3 text-sm">
      {files.map(item => <li key={item.kind}>{keyText(item.kind)}{item.file ? <code className="mt-1 block break-all">{item.file}</code> : null}</li>)}
      <li>{t`Settings file (.env, in the install folder): holds every other key and your settings.`}</li>
    </ul>
    <a className="desk-link inline-flex min-h-11 items-center justify-self-start" href={GUIDE} target="_blank" rel="noreferrer">{t`How to copy the files and check the copies ↗`}</a>
    <label className="flex min-h-11 items-center gap-3 text-sm">
      <input type="checkbox" checked={checked} onChange={event => setChecked(event.target.checked)} />
      {t`I copied every file to a safe place away from this server and checked each copy.`}
    </label>
    {confirm.error ? <p role="alert" className="text-sm text-danger">{actionErrorText(confirm.error)}</p> : null}
    <button type="button" className="desk-button-primary w-full sm:w-fit" disabled={!checked || confirm.isPending} onClick={() => confirm.mutate()}>
      {confirm.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Confirm the copy`}
    </button>
  </section>;
}
