import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { FlowLayout } from "../../components/layouts";
import { Callout, ErrorText, StatusPill } from "../../components/ui";
import { abortSpaceRestore, confirmSpaceRestore, getSpaceRestore, type SpaceRestore } from "./spaceRestoreApi";
import { PaymentsWithoutSubject, AlsoDeleted, SharedDesignsKept, SpaceRestorePreview, WithdrawalsKept } from "./SpaceRestorePreview";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { ConfirmWordInput } from "../../components/ui/ConfirmWordInput";

const STEP: Record<SpaceRestore["stage"], string> = {
  requested: "preview", staging: "preview", preview_ready: "confirm", applying: "progress",
  completed: "progress", failed: "progress", aborted: "progress",
};

/** Preview -> confirm (re-authentication + typed slug) -> live progress, for one restore. */
const restoreStepLabel = (step: string) => ({ queued: t`queued`, preview: t`preparing the preview`, preview_ready: t`preview ready`,
  safety_backup: t`taking a safety backup`, restoring: t`restoring`, objects: t`restoring files`, completed: t`completed` } as Record<string, string>)[step] ?? step.replace(/_/g, " ");

export function refreshRestoredSpace(client: QueryClient, op: Pick<SpaceRestore, "makerspace" | "makerspace_slug">) {
  void client.invalidateQueries({ predicate: ({ queryKey }) =>
    queryKey[0] !== "space-backups" && (queryKey.includes(op.makerspace) || queryKey.includes(op.makerspace_slug)) });
  void client.invalidateQueries({ queryKey: ["space-backups", op.makerspace] });
  void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
}

export function SpaceRestoreFlow({ restoreId, onClose }: { restoreId: string; onClose: () => void }) {
  const client = useQueryClient();
  const [slug, setSlug] = useState("");
  const [withoutFiles, setWithoutFiles] = useState(false);
  const query = useQuery({ queryKey: ["space-restore", restoreId], queryFn: () => getSpaceRestore(restoreId),
    refetchInterval: (state) => (["completed", "failed", "aborted"].includes(state.state.data?.stage ?? "") ? false : 2000) });
  const refresh = (data: SpaceRestore) => { client.setQueryData(["space-restore", restoreId], data); return client.invalidateQueries({ queryKey: ["space-restores", data.makerspace] }); };
  // FLOW-PLATFORM: a stage that moved on answers `stage_conflict`; reload so the screen shows where the restore is now.
  const reload = () => { void query.refetch(); };
  const confirm = useMutation({ mutationFn: () => confirmSpaceRestore(restoreId, slug, withoutFiles), onSuccess: refresh, onError: reload });
  const abort = useMutation({ mutationFn: () => abortSpaceRestore(restoreId), onSuccess: refresh, onError: reload });
  const op = query.data;
  const previous = useRef<{ id: string; stage: SpaceRestore["stage"] } | null>(null);
  useEffect(() => {
    if (!op) return;
    const last = previous.current;
    previous.current = { id: op.id, stage: op.stage };
    if (op.stage !== "completed" || last?.id !== op.id || last.stage === "completed") return;
    refreshRestoredSpace(client, op);
  }, [client, op]);
  const step = op ? STEP[op.stage] : "preview";
  const steps = [{ key: "preview", label: t`Preview` }, { key: "confirm", label: t`Confirm` }, { key: "progress", label: t`Restore` }]
    .map((item, index, all) => ({ ...item, state: item.key === step ? "current" as const
      : all.findIndex(entry => entry.key === step) > index ? "done" as const : "todo" as const }));
  const missingFiles = op?.preview.damaged_files?.count ?? 0;
  const canConfirm = op?.stage === "preview_ready" && !op.blocked && slug === op.makerspace_slug && (!missingFiles || withoutFiles);
  const next = op?.stage === "preview_ready"
    ? { label: t`Restore this space`, tone: "danger" as const, disabled: !canConfirm, pending: confirm.isPending, pendingLabel: t`Starting…`,
        disabledReason: op.blocked ? t`This restore is blocked. The list above says what to resolve first.`
          : missingFiles && !withoutFiles ? t`Tick the box about the missing files and type the space's slug to confirm.` : t`Type the space's slug to confirm.`, onClick: () => confirm.mutate() }
    : { label: t`Close`, onClick: onClose, disabled: false };
  return <FlowLayout presentation="dialog" open title={op ? t`Restore ${ph({ makerspaceName: op.makerspace_name })}` : t`Restore a space`}
    subject={t`Nothing changes until you confirm. A safety backup of the space as it is now is taken first.`}
    state={query.isError && !op ? { status: "error", error: t`Could not load this restore.`, onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: op ? "ready" : "loading" }}
    current={step} steps={steps} onCancel={onClose}
    work={op ? <RestoreWork op={op} slug={slug} onSlug={setSlug} withoutFiles={withoutFiles} onWithoutFiles={setWithoutFiles} /> : null}
    error={confirm.error || abort.error ? { size: "inline", tone: "danger", lead: t`That did not work.`, body: (confirm.error ?? abort.error)!.message }
      // F22: one missed poll never replaces live progress; the next one is two seconds away.
      : query.isError ? { size: "inline", tone: "warn", lead: t`Could not refresh the progress.`, body: t`Trying again. The restore itself is not affected.` } : undefined}
    footer={{ next, back: ["requested", "staging", "preview_ready"].includes(op?.stage ?? "")
      ? { label: t`Cancel this restore`, onClick: () => abort.mutate(), pending: abort.isPending, pendingLabel: t`Cancelling…` } : undefined }} />;
}

/** After `objects_incomplete` the records are already back and only files are missing. */
function failureText(op: SpaceRestore) {
  const unchanged = t`Nothing was changed.`;
  return op.error_code === "objects_incomplete" || op.error_detail.endsWith(unchanged) ? op.error_detail : `${op.error_detail} ${unchanged}`.trim();
}

function RestoreWork({ op, slug, onSlug, withoutFiles, onWithoutFiles }: { op: SpaceRestore; slug: string; onSlug: (value: string) => void;
  withoutFiles: boolean; onWithoutFiles: (value: boolean) => void }) {
  const preview = op.preview;
  if (op.stage === "requested" || op.stage === "staging") return <LogoLoader label={t`Preparing the preview…`} size={48} className="min-h-16 py-3" />;
  if (op.stage === "applying") return <LiveStatus as="div" className="grid gap-3">
    <StatusPill label={t`Restoring · ${ph({ progressPercent: op.progress.percent ?? 0 })}%`} tone="warn" />
    <progress className="w-full" max={100} value={op.progress.percent ?? 0} aria-label={t`Restore progress`} />
    <p className="text-sm text-muted">{t`Step: ${ph({ restoreStepLabel: restoreStepLabel(op.progress.step ?? "queued") })}. Members cannot change this space until it finishes.`}</p>
  </LiveStatus>;
  if (op.stage === "completed") return <>
    <Callout size="panel" tone="success" lead={t`Restored.`} body={t`${ph({ makerspaceName: op.makerspace_name })} is back at its restore point. Payment records made after it and kept for review: ${ph({ moneyAfterRestorePointCount: op.report.money_after_restore_point?.length ?? 0 })}. Files restored: ${ph({ objectsRestored: op.report.objects_restored ?? 0 })}.`} />
    <PaymentsWithoutSubject payments={op.report.payments_without_subject} />
    {op.report.files_missing ? <Callout size="panel" tone="warn" lead={t`Restored without files that were damaged or missing.`} body={t`Files: ${ph({ missingCount: op.report.files_missing })}.`} /> : null}
    {op.report.safety_backup_lacks ? <Callout size="panel" tone="warn" lead={t`The safety backup is not complete.`} body={t`Files that were already gone from the storage, so the safety backup taken before this restore lacks them: ${ph({ lackingCount: op.report.safety_backup_lacks })}.`} /> : null}
    <AlsoDeleted rows={op.report.also_deleted} />
    <SharedDesignsKept designs={op.report.shared_card_designs_kept} />
    <WithdrawalsKept rows={op.report.withdrawals_kept} />
    {op.report.no_manager_left ? <Callout size="panel" tone="warn" lead={t`Nobody can manage the whole space now.`} body={t`Name a Space Manager with Transfer ownership in the space's platform controls.`} /> : null}
  </>;
  if (op.stage === "failed") return <ErrorText message={failureText(op)} />;
  if (op.stage === "aborted") return <p className="text-sm text-muted">{t`This restore was cancelled.`}</p>;
  return <div className="grid gap-4 text-sm">
    <p>{t`Restore point taken ${ph({ snapshotAt: preview.snapshot_at ? new Date(preview.snapshot_at).toLocaleString(formatLocale()) : "—" })}. Records created since then that go: ${ph({ removedRows: preview.totals?.removed_rows ?? 0 })}. Records deleted since then that come back: ${ph({ addedRows: preview.totals?.added_rows ?? 0 })}. Memberships removed: ${ph({ removed: preview.memberships?.removed ?? 0 })}. Memberships restored: ${ph({ restored: preview.memberships?.restored ?? 0 })}.`}</p>
    <p>{t`Payment records kept and marked “after the restore point”: ${ph({ moneyAfterRestorePointCount: preview.money_after_restore_point?.length ?? 0 })}. Newer handover photos kept without their request: ${ph({ evidenceAfterRestorePoint: preview.evidence_after_restore_point ?? 0 })}. The activity history is kept.`}</p>
    <p>{t`Accounts are never changed. Records whose person no longer exists, shown as anonymous: ${ph({ reattributed: preview.accounts?.reattributed ?? 0 })}. Deleted accounts that stay deleted: ${ph({ erasedSince: preview.accounts?.erased_since ?? 0 })}. Records in other spaces linked again to restored ones: ${ph({ inboundRelinked: preview.inbound_relinked ?? 0 })}.`}</p>
    <SpaceRestorePreview op={op} />
    {preview.damaged_files?.count ? <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={withoutFiles} onChange={event => onWithoutFiles(event.target.checked)} /><span>{t`Restore without these ${ph({ damagedCount: preview.damaged_files.count })} files`}</span></label> : null}
    <label className="grid gap-2"><span><Trans>Type <code>{ph({ spaceSlug: op.makerspace_slug })}</code> to confirm</Trans></span><ConfirmWordInput value={slug} onChange={event => onSlug(event.target.value)} /></label>
  </div>;
}
