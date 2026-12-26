import { t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { EmptyState, ErrorText, Field, ListRow, Pagination, RelativeTime, StatusPill, type Tone } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "../platformSpaces/ActionDialog";
import { PAGE_SIZE } from "./parityRequest";
import { SelfhostMoveDialog } from "./SelfhostMoveDialog";
import { MoveReadinessNotice } from "../MoveReadinessNotice";
import { moveStatusLabels, useMoveDownload, useSelfhostMoves, type MoveAction, type MoveStatus, type SelfhostMove } from "./selfhostMovesApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const TONES: Record<MoveStatus, Tone> = {
  requested: "info", approved: "accent", exporting: "warn", exported: "success", rejected: "neutral", failed: "danger", cancelled: "neutral",
};

/** One sentence for each failure code the server records (`run_export`); any other code is shown for support. */
function failureLabel(code: string): string {
  const labels: Record<string, string> = {
    actor_missing: t`The account that started the export no longer exists. Export again.`,
    not_superadmin: t`The person who started the export is no longer a superadmin. Export again.`,
    export_interrupted: t`The export was interrupted. Export again.`,
    pii_access_required: t`Personal data access closed before the export began. Open it and export again.`,
    platform_key_missing: t`This server has no platform key. Set BACKUP_AGE_RECIPIENT on the server, then export again.`,
    platform_key_retired: t`This server still uses a platform key that was replaced. Set the new key on the server, then export again.`,
    recipient_key_invalid: t`The new server's encryption key was not accepted. Copy it again and export again.`,
    closure_admission_failed: t`The list of people who move could not be approved. Export again.`,
    closure_changed: t`The people in the space changed while the export began. Export again.`,
    tenant_migration_quiesced: t`Another move, export or restore was working on the space. Wait until it is done, then export again.`,
    tenant_migration_stale_owner: t`Another move, export or restore took over the space. Wait until it is done, then export again.`,
    source_encryption_off: t`Encryption of personal data is off on this server. Turn it on, then export again.`,
    source_preflight_failed: t`The server is not ready to move this space: check its encryption key, key service and file storage, then export again.`,
    tenant_migration_gate_unavailable: t`The server could not pause the space. Wait a few minutes, then export again.`,
  };
  return labels[code]
    ?? t`The export did not finish. The space is open again. Try once more; if it fails again, send this code to support: ${code}`;
}

function Meta({ move }: { move: SelfhostMove }) {
  const requested = <RelativeTime date={move.requested_at} inline exact />;
  const decided = move.decided_at ? <RelativeTime date={move.decided_at} inline exact /> : null;
  const exported = move.exported_at ? <RelativeTime date={move.exported_at} inline exact /> : null;
  const { note, decision_note: decisionNote, recipient_fingerprint: fingerprint } = move;
  const digest = move.artifact_sha256.slice(0, 16);
  const failure = failureLabel(move.failure_code);
  return <><Trans>requested {requested}</Trans>{note ? t` · "${note}"` : ""}
    {decided ? <Trans> · decided {decided}</Trans> : null}
    {decisionNote ? t` · decision note: "${decisionNote}"` : ""}
    {exported ? <Trans> · exported {exported}</Trans> : null}
    {fingerprint ? t` · key ${fingerprint}` : ""}
    {digest ? t` · SHA-256 ${digest}…` : ""}
    {move.failure_code ? t` · ${failure}` : ""}</>;
}

function Buttons({ move, onAction }: { move: SelfhostMove; onAction: (action: MoveAction) => void }) {
  const download = useMoveDownload();
  const space = move.makerspace_name;
  return <div className="flex flex-wrap items-center gap-2">
    <StatusPill label={move.status_label || moveStatusLabels()[move.status]} tone={TONES[move.status] ?? "neutral"} />
    {move.status === "requested" ? <>
      <button type="button" className="desk-button" aria-label={t`Approve the move of ${space}`} onClick={() => onAction("approve")}>{t`Approve…`}</button>
      <button type="button" className="desk-button-danger-outline" aria-label={t`Decline the move of ${space}`} onClick={() => onAction("reject")}>{t`Decline…`}</button>
    </> : null}
    {move.status === "approved" || move.status === "failed" ? <button type="button" className="desk-button"
      onClick={() => onAction("export")}>{move.status === "failed" ? t`Export again…` : t`Export…`}{" "}<span className="sr-only">{space}</span></button> : null}
    {move.status === "exported" && move.has_file ? <button type="button" className="desk-button-primary" disabled={download.isPending}
      onClick={() => download.mutate(move.id, {
        onError: error => toast(actionErrorText(error), { tone: "error" }) })}>{download.isPending ? t`Preparing…` : t`Download`}{" "}<span className="sr-only">{space}</span></button> : null}
    {move.has_file ? <button type="button" className="desk-button-danger-outline"
      onClick={() => onAction("discard")}>{t`Delete file…`}{" "}<span className="sr-only">{space}</span></button> : null}
  </div>;
}

/** Requests from spaces to move to their own server: decide, export to the target's key, hand over the file. */
export function SelfhostMovesSection() {
  const [status, setStatus] = useState<MoveStatus | "">("");
  const [page, setPage] = useState(1);
  const [acting, setActing] = useState<{ move: SelfhostMove; action: MoveAction } | null>(null);
  const list = useSelfhostMoves(status, page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  return <div className="grid gap-4">
    <p className="text-sm text-muted">
      {t`The export is encrypted to the new server's encryption key (starts with age1). Downloads use a one-use link that lasts five minutes.`}</p>
    <MoveReadinessNotice encryptionOn={rows[0]?.encryption_on} />
    <Field label={t`Status`} className="sm:max-w-64">
      <select className="desk-input" value={status} onChange={event => { setStatus(event.target.value as MoveStatus | ""); setPage(1); }}>
        <option value="">{t`Every status`}</option>
        {(Object.entries(moveStatusLabels()) as [MoveStatus, string][]).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </Field>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`move requests`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={status ? t`No move requests with this status.` : t`No space has asked to move yet.`} />
      : <div className="grid gap-3">{rows.map(move => <ListRow key={move.id} title={move.makerspace_name} meta={<Meta move={move} />}
        right={<Buttons move={move} onAction={action => setActing({ move, action })} />} />)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    {acting ? <SelfhostMoveDialog move={acting.move} action={acting.action} onClose={() => setActing(null)} /> : null}
  </div>;
}
