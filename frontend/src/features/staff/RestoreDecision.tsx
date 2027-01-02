import { ph, t } from "@lingui/core/macro";
import { ErrorText, StatusPill } from "../../components/ui";
import type { RestoreOperation } from "./backupApi";
import { deploymentRestoreStageLabel } from "./backupLabels";
import { BoxArt } from "../../components/BoxSpinner";
import { ApiCopyBlock } from "../docs/apiReference/ApiCopyBlock";

const RESTORE_GUIDE = "https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/runbooks/restore.md";

/** Nothing starts a requested restore but this command on the server (persona-fx-backup F5). */
function ServerStep({ id }: { id: string }) {
  return <div className="mt-3 grid gap-3 text-sm">
    <p>{t`This step runs on the server. Sign in to it and run this command. The page updates when the restore starts.`}</p>
    <ApiCopyBlock label={t`On the server`} code={`sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore /opt/spaceworks ${id}`} />
    <p className="text-muted">{t`Is Space Works installed in another folder? Put that folder in place of /opt/spaceworks.`}{" "}
      <a className="desk-link" href={RESTORE_GUIDE} target="_blank" rel="noreferrer">{t`Restore guide ↗`}</a></p>
  </div>;
}

export function RestoreDecision({ operation, onDecide, pending = false }: {
  operation: RestoreOperation;
  onDecide: (value: "proceed" | "reset" | "abort") => void;
  pending?: boolean;
}) {
  const waiting = operation.stage === "quiesced" && operation.decision === "pending" && operation.decision_deadline_at;
  const seconds = waiting ? Math.max(0, Math.ceil((new Date(operation.decision_deadline_at!).getTime() - Date.now()) / 1000)) : 0;
  return <section className="rounded-xl border border-danger-line bg-panel p-5">
    <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="title-section">{t`Restore review`}</h3><StatusPill label={deploymentRestoreStageLabel(operation.stage)} tone="warn" /></div>
    {operation.stage === "requested" ? <ServerStep id={operation.id} /> : <><p className="mt-2 text-sm text-muted">{t`${ph({ tablesCompared: operation.restore_diff.tables_compared ?? 0 })} tables compared; ${ph({ tablesChanged: operation.restore_diff.tables_changed ?? 0 })} differ.`}</p>
    <div className="mt-4 grid max-h-72 gap-3 overflow-auto">
      {operation.restore_diff.tables?.map(table => <details key={table.table} className="rounded-control border border-line bg-surface p-3">
        <summary className="min-h-11 cursor-pointer rounded-control py-2 text-sm text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
          <span className="tabular-nums">{table.table}</span> {t` · ${ph({ rowCount: table.live.row_count })} live / ${ph({ archiveRowCount: table.archive.row_count })} archived `}{table.security_relevant ? t`· security-relevant` : ""} {table.noisy ? t`· noisy` : ""}
        </summary>
        {table.row_diff ? <pre tabIndex={0} className="mt-2 overflow-auto text-xs text-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{JSON.stringify(table.row_diff, null, 2)}</pre> : null}
      </details>)}
    </div></>}
    {waiting ? <>
      <p className="mt-4 tabular-nums text-sm">{t`Decision window: ${seconds}s`}</p>
      <p className="mt-2 text-sm text-ink">{t`Read the table report first. “Proceed” keeps the passwords and keys from the backup. “Proceed and reset authority” stops every password, session and key: nobody can sign in until you make a new superadmin password on the server.`}</p>
      <div className="mt-4 flex flex-wrap gap-3">
        <button className="desk-button-primary" disabled={pending} onClick={() => onDecide("proceed")}>{pending ? <><BoxArt size={16} mono />{t`Saving decision…`}</> : t`Proceed`}</button>
        <button className="desk-button" disabled={pending} onClick={() => onDecide("reset")}>{t`Proceed and reset authority`}</button>
        <button className="desk-button-danger-outline" disabled={pending} onClick={() => onDecide("abort")}>{t`Abort safely`}</button>
      </div>
    </> : null}
    {operation.error_detail ? <div className="mt-4"><ErrorText message={operation.error_detail} /></div> : null}
  </section>;
}
