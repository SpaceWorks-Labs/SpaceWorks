// Publish, or submit for approval when this design needs it; approvers approve or send it back.
// Autosave only keeps a draft: cards keep printing the published version until one of these.
import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import type { CardDesign, CardReview } from "./cardTypes";
import { SAVE_STATUS_LABELS, type SaveStatus } from "./useCardDesign";
import { useApproveDesign, usePublishDesign, useRejectDesign, useSubmitDesign } from "./designerApi";

const STATUS_LABELS: Record<CardDesign["status"], string> = {
  draft: t`Draft`, pending_approval: t`Waiting for approval`, published: t`Published`,
};

function submittedMessage({ revision, note }: CardReview) {
  return note ? t`Revision ${revision} was submitted for approval: “${note}”`
    : t`Revision ${revision} was submitted for approval.`;
}

function sentBackMessage({ revision, note }: CardReview) {
  return note ? t`Revision ${revision} was sent back: “${note}”`
    : t`Revision ${revision} was sent back.`;
}

export function DesignActions({ design, saveStatus, saveError, canEdit, flush, onRetry, onReload }: {
  design: CardDesign; saveStatus: SaveStatus; saveError: string | null; canEdit: boolean;
  flush: () => Promise<boolean>; onRetry: () => void; onReload: () => void;
}) {
  const publish = usePublishDesign(design.id);
  const submit = useSubmitDesign(design.id);
  const approve = useApproveDesign(design.id);
  const reject = useRejectDesign(design.id);
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const actionInFlight = useRef(false);
  const [actionPending, setActionPending] = useState(false);
  const failure = [publish, submit, approve, reject].find((mutation) => mutation.isError)?.error;
  const busy = actionPending || saveStatus === "saving" || [publish, submit, approve, reject].some((mutation) => mutation.isPending);
  const pending = design.pending_approval;
  const sentBack = !pending && design.last_review?.decision === "rejected" ? design.last_review : null;
  const changed = design.has_unpublished_changes || saveStatus === "pending";

  async function run(action: () => Promise<unknown>) {
    if (actionInFlight.current) return;
    actionInFlight.current = true;
    setActionPending(true);
    try {
      if (await flush()) await action().catch(() => undefined);
    } finally {
      actionInFlight.current = false;
      setActionPending(false);
    }
  }

  return <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1" aria-label={t`Publishing`} role="group">
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="rounded-full border border-line px-2 py-0.5 font-semibold text-ink">{STATUS_LABELS[design.status]}</span>
      <span aria-live="polite" className={saveStatus === "error" || saveStatus === "conflict" ? "text-danger" : "text-muted"}>
        {SAVE_STATUS_LABELS[saveStatus]}</span>
      {/* A standing state of the design, read with the page; not a status message (liveRegions guard, 2178). */}
      {design.paused_reason ? <span className="basis-full text-xs text-warn-ink">{design.paused_reason}</span> : null}
      {design.published_at && !changed && !(design.paused_reason && design.organization_id) ? <span className="basis-full text-xs text-muted">{t`Cards use this version.`}</span> : null}
      {design.published_at && changed ? <span className="basis-full text-xs text-muted">{t`Cards keep the last published version until you publish.`}</span> : null}
      {!design.published_at ? <span className="basis-full text-xs text-muted">{t`Cards use the built-in design until you publish.`}</span> : null}
    </div>
    {saveStatus === "error" ? <p role="alert" className="basis-full text-sm text-danger">{saveError}
      {" "}<button type="button" className="desk-button-ghost min-h-11 underline" onClick={onRetry}>{t`Try again`}</button></p> : null}
    {saveStatus === "conflict" ? <div role="alert" className="basis-full text-sm text-danger"><p>{t`Someone else saved this design.`}</p><p>{t`Loading their version drops your unsaved edits.`}</p><button type="button" className="desk-button-ghost min-h-11 underline" onClick={onReload}>{t`Load their version`}</button></div> : null}
    {pending ? <p className="basis-full text-sm text-muted">{submittedMessage(pending)}</p> : null}
    {sentBack ? <p className="basis-full text-sm text-warn-ink">{sentBackMessage(sentBack)}</p> : null}
    {failure ? <p role="alert" className="basis-full text-sm text-danger">{failure instanceof Error ? failure.message : t`That didn't work.`}</p> : null}
    <div className="flex flex-wrap gap-2">
      {canEdit && !design.needs_approval ? <button type="button" className="desk-button-primary min-h-11" disabled={busy || saveStatus === "conflict"}
        onClick={() => void run(() => publish.mutateAsync({}))}>{t`Publish`}</button> : null}
      {canEdit && design.needs_approval && !pending ? <button type="button" className="desk-button-primary min-h-11"
        disabled={busy || saveStatus === "conflict"} onClick={() => void run(() => submit.mutateAsync({}))}>{t`Submit for approval`}</button> : null}
      {pending && design.can_approve ? <>
        <button type="button" className="desk-button-success min-h-11" disabled={busy}
          onClick={() => void run(() => approve.mutateAsync({ note: "" }))}>{t`Approve and publish`}</button>
        <button type="button" className="desk-button min-h-11" disabled={busy} aria-expanded={rejecting}
          onClick={() => setRejecting((value) => !value)}>{t`Send back`}</button>
      </> : null}
    </div>
    {rejecting ? <div className="grid gap-2">
      <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`What needs to change`}</span>
        <input className="desk-input min-h-11" maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      <div><button type="button" className="desk-button-danger-outline min-h-11" disabled={busy || note.trim().length < 3}
        onClick={() => void reject.mutateAsync({ note: note.trim() }).then(() => { setRejecting(false); setNote(""); }).catch(() => undefined)}>
        {t`Send back with this note`}</button></div>
    </div> : null}
  </div>;
}
