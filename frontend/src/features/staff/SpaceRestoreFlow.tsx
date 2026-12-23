import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { FlowLayout } from "../../components/layouts";
import { Callout, ErrorText, StatusPill } from "../../components/ui";
import { abortSpaceRestore, confirmSpaceRestore, getSpaceRestore, type SpaceRestore } from "./spaceRestoreApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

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
  const query = useQuery({ queryKey: ["space-restore", restoreId], queryFn: () => getSpaceRestore(restoreId),
    refetchInterval: (state) => (["completed", "failed", "aborted"].includes(state.state.data?.stage ?? "") ? false : 2000) });
  const refresh = (data: SpaceRestore) => { client.setQueryData(["space-restore", restoreId], data); return client.invalidateQueries({ queryKey: ["space-restores", data.makerspace] }); };
  // FLOW-PLATFORM: a stage that moved on answers `stage_conflict`; reload so the screen shows where the restore is now.
  const reload = () => { void query.refetch(); };
  const confirm = useMutation({ mutationFn: () => confirmSpaceRestore(restoreId, slug), onSuccess: refresh, onError: reload });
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
  const canConfirm = op?.stage === "preview_ready" && !op.blocked && slug === op.makerspace_slug;
  const next = op?.stage === "preview_ready"
    ? { label: t`Restore this space`, tone: "danger" as const, disabled: !canConfirm, pending: confirm.isPending, pendingLabel: t`Starting…`,
        disabledReason: op.blocked ? t`Rows outside this space would dangle; resolve them first.` : t`Type the space's slug to confirm.`, onClick: () => confirm.mutate() }
    : { label: t`Close`, onClick: onClose, disabled: false };
  return <FlowLayout presentation="dialog" open title={op ? t`Restore ${ph({ makerspaceName: op.makerspace_name })}` : t`Restore a space`}
    subject={t`Nothing changes until you confirm. A safety backup of the space as it is now is taken first.`}
    state={query.isError ? { status: "error", error: t`Could not load this restore.`, onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: op ? "ready" : "loading" }}
    current={step} steps={steps} onCancel={onClose}
    work={op ? <RestoreWork op={op} slug={slug} onSlug={setSlug} /> : null}
    error={confirm.error || abort.error ? { size: "inline", tone: "danger", lead: t`That did not work.`, body: (confirm.error ?? abort.error)!.message } : undefined}
    footer={{ next, back: ["requested", "staging", "preview_ready"].includes(op?.stage ?? "")
      ? { label: t`Cancel this restore`, onClick: () => abort.mutate(), pending: abort.isPending, pendingLabel: t`Cancelling…` } : undefined }} />;
}

function RestoreWork({ op, slug, onSlug }: { op: SpaceRestore; slug: string; onSlug: (value: string) => void }) {
  const preview = op.preview;
  if (op.stage === "requested" || op.stage === "staging") return <LogoLoader label={t`Preparing the preview…`} size={48} className="min-h-16 py-3" />;
  if (op.stage === "applying") return <LiveStatus as="div" className="grid gap-3">
    <StatusPill label={t`Restoring · ${ph({ progressPercent: op.progress.percent ?? 0 })}%`} tone="warn" />
    <progress className="w-full" max={100} value={op.progress.percent ?? 0} aria-label={t`Restore progress`} />
    <p className="text-sm text-muted">{t`Step: ${ph({ restoreStepLabel: restoreStepLabel(op.progress.step ?? "queued") })}. Members cannot change this space until it finishes.`}</p>
  </LiveStatus>;
  if (op.stage === "completed") return <Callout size="panel" tone="success" lead={t`Restored.`} body={t`${ph({ makerspaceName: op.makerspace_name })} is back at its restore point. ${ph({ moneyAfterRestorePointCount: op.report.money_after_restore_point?.length ?? 0 })} payment record(s) made after it were kept for review; ${ph({ objectsRestored: op.report.objects_restored ?? 0 })} file(s) were restored.`} />;
  if (op.stage === "failed") return <ErrorText message={t`${ph({ errorDetail: op.error_detail })} Nothing was changed.`} />;
  if (op.stage === "aborted") return <p className="text-sm text-muted">{t`This restore was cancelled.`}</p>;
  return <div className="grid gap-4 text-sm">
    <p>{t`Restore point taken ${ph({ snapshotAt: preview.snapshot_at ? new Date(preview.snapshot_at).toLocaleString(formatLocale()) : "—" })}. ${ph({ removedRows: preview.totals?.removed_rows ?? 0 })} records created since then go; ${ph({ addedRows: preview.totals?.added_rows ?? 0 })} deleted since then come back. Memberships: ${ph({ removed: preview.memberships?.removed ?? 0 })} removed, ${ph({ restored: preview.memberships?.restored ?? 0 })} restored.`}</p>
    <p>{t`Kept and flagged “after the restore point”: ${ph({ moneyAfterRestorePointCount: preview.money_after_restore_point?.length ?? 0 })} payment record(s). ${ph({ evidenceAfterRestorePoint: preview.evidence_after_restore_point ?? 0 })} newer evidence photo(s) stay as orphaned records. The live audit history is kept.`}</p>
    <p>{t`Accounts are never changed: ${ph({ reattributed: preview.accounts?.reattributed ?? 0 })} reference(s) go to the space's anonymous principal and ${ph({ erasedSince: preview.accounts?.erased_since ?? 0 })} deleted account(s) stay erased. ${ph({ inboundRelinked: preview.inbound_relinked ?? 0 })} row(s) in other spaces re-link to restored records.`}</p>
    {op.blocked ? <Callout size="inline" tone="danger" lead={t`This restore is blocked.`} body={t`${ph({ blockingCount: preview.blocking_count ?? 0 })} row(s) outside this space would point at records the restore removes.`} /> : null}
    <details><summary className="min-h-11 cursor-pointer py-2">{t`What changes, by record type`}</summary>
      <ul className="grid gap-1">{preview.models?.filter(row => row.removed || row.added).map(row =>
        <li key={row.label} className="tabular-nums">{t`${ph({ label: row.label })}: ${ph({ live: row.live })} now → ${ph({ archived: row.archived })}`}</li>)}</ul></details>
    <label className="grid gap-2">{t`Type `}<code>{op.makerspace_slug}</code> {t` to confirm`}<input className="desk-input" autoComplete="off" value={slug} onChange={event => onSlug(event.target.value)} /></label>
  </div>;
}
