import { ph, t } from "@lingui/core/macro";
import { useId, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ConfirmDialog, ErrorText, Field, Modal } from "../../../components/ui";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export const BULK_LIMIT = 50;
/** `version`: the row as it was on screen; sent with a decision that must not approve what nobody read (decision 2331). */
export type BulkRow = { id: number; label: string; version?: number };
export type BulkDecision = {
  key: string; label: string; needsReason?: boolean; danger?: boolean;
  confirmMessage?: (ids: number[]) => string;
  canSubmit?: (ids: number[]) => boolean;
  confirmMembership?: (ids: number[]) => boolean;
  sendVersions?: boolean;
};
type Result = { decided: number; ids: number[] };
type Batch = { path: string; ids: number[]; reason: string; keep_membership?: boolean; versions?: Record<string, number> };

function causeText(cause: unknown): string {
  if (cause === "not_found") return new StructuredApiError(404, { code: "not_found" }).message;
  if (typeof cause === "string") return cause;
  if (Array.isArray(cause)) return cause.map(causeText).filter(Boolean).join(" ");
  if (cause && typeof cause === "object") {
    return "detail" in cause ? causeText(cause.detail) : Object.entries(cause)
      .filter(([key]) => key !== "code").map(([, value]) => causeText(value)).filter(Boolean).join(" ");
  }
  return "";
}

/** Plain words for a refused batch: nothing changed, which row stopped it, and why (the server's 409 `failed_id`). */
export function bulkErrorText(error: unknown, rows: BulkRow[]) {
  if (error instanceof StructuredApiError && error.status === 409 && typeof error.body.failed_id === "number") {
    const id = error.body.failed_id;
    const row = rows.find(item => item.id === id);
    const why = causeText(error.body.cause) || t`It may have been decided already, or you can't decide it.`;
    return t`Nothing was changed. ${ph({ label: row?.label ?? t`Item #${id}` })} could not be decided: ${why} Untick it and try again.`;
  }
  return error instanceof Error ? error.message : t`That didn't work. Nothing was changed.`;
}

/**
 * Decision 242 / U5: pick up to 50 waiting items and decide them together. The server treats the batch
 * as all-or-nothing (one transaction, one audit row per item): if any item is refused, none change and
 * the reply names the one that stopped it.
 */
type BarProps = { title: string; rows: BulkRow[]; decisions: BulkDecision[]; path: (decision: string) => string; onDone: () => void;
  /** After a refusal, so the rows on screen are the current ones again. */ onRefused?: () => void };

export function BulkDecisionBar(props: BarProps) {
  // With fewer than two waiting rows there is nothing to batch: render nothing and start no mutation.
  return props.rows.length < 2 ? null : <BulkDecisionPanel {...props} />;
}

function BulkDecisionPanel({ title, rows, decisions, path, onDone, onRefused }: BarProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  // The version that was on screen when a row was ticked: a list that loads again must not change what was read (api-contract-r5 F3).
  const [picked, setPicked] = useState<ReadonlyMap<number, number | undefined>>(new Map());
  // Only rows still on screen are sent: a row decided elsewhere drops out of the list and the batch.
  const selected = [...picked.keys()].filter(value => rows.some(row => row.id === value));
  const [reason, setReason] = useState("");
  useUnsavedWork(open && Boolean(reason.trim()));
  // UX-8.7: a danger decision (reject, decline) for many people asks first, naming the count.
  const [confirming, setConfirming] = useState<BulkDecision | null>(null);
  const [keepMembership, setKeepMembership] = useState<boolean | null>(null);
  const sending = useRef(false);
  const decisionLabel = confirming?.label ?? "";
  const count = selected.length;
  const chooseMembership = confirming?.confirmMembership?.(selected) === true;
  const decide = useMutation({
    mutationFn: ({ path, ...body }: Batch) => staffRequest<Result>(path, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => { setPicked(new Map()); setReason(""); onDone(); },
    onError: error => { if (!isRetryable(error)) onRefused?.(); },
    onSettled: () => { sending.current = false; setConfirming(null); },
  });
  const send = (batch: Batch) => {
    if (sending.current || decide.isPending) return;
    sending.current = true;
    decide.mutate(batch);
  };
  const submit = (decision: BulkDecision) => {
    if (!selected.length || (decision.needsReason && !reason.trim()) || decision.canSubmit?.(selected) === false) return;
    const membership = decision.confirmMembership?.(selected) === true;
    if (membership && keepMembership === null) return;
    send({ path: path(decision.key), ids: selected, reason: reason.trim(),
      ...(decision.sendVersions ? { versions: Object.fromEntries(selected.flatMap(rowId => { const read = picked.get(rowId); return read ? [[rowId, read]] : []; })) } : {}),
      ...(membership ? { keep_membership: keepMembership! } : {}) });
  };
  const visible = rows;
  const toggle = (row: BulkRow) => {
    const next = new Map(selected.map(rowId => [rowId, picked.get(rowId)]));
    if (!next.delete(row.id) && next.size < BULK_LIMIT) next.set(row.id, row.version);
    setPicked(next);
  };
  const allPicked = visible.length > 0 && visible.slice(0, BULK_LIMIT).every(row => selected.includes(row.id));
  const needsReason = decisions.some(decision => decision.needsReason);
  const errors = placeFieldErrors(decide.error, needsReason ? ["reason"] : [], decide.error ? bulkErrorText(decide.error, rows) : "");
  const last = decide.variables;
  const retry = last && isRetryable(decide.error) && last.reason === reason.trim()
    && last.ids.length === selected.length && last.ids.every(id => selected.includes(id))
    && decisions.some(decision => path(decision.key) === last.path) ? () => send(last) : undefined;
  return <div className="mb-4 grid gap-2">
    <button type="button" className="desk-button min-h-11 w-fit" aria-expanded={open} aria-controls={`${id}-panel`}
      onClick={() => setOpen(value => !value)}>{open ? t`Close bulk decisions` : t`Decide several at once`}</button>
    {decide.isSuccess && !open ? <LiveStatus className="text-sm text-muted">{t`Done: ${ph({ decided: decide.data.decided })} decided.`}</LiveStatus> : null}
    {open ? <fieldset id={`${id}-panel`} className="grid gap-3 rounded-xl border border-line bg-panel p-3">
      <legend className="title-section px-1">{title}</legend>
      <p className="text-sm text-muted">{t`Pick up to ${BULK_LIMIT}. If any one can't be decided, nothing changes and we tell you which one.`}</p>
      <label className="flex min-h-11 items-center gap-2 text-sm font-semibold">
        <input type="checkbox" className="h-4 w-4" checked={allPicked}
          onChange={() => setPicked(new Map(allPicked ? [] : visible.slice(0, BULK_LIMIT).map(row => [row.id, row.version])))} />
        {visible.length > BULK_LIMIT ? t`Select the first ${BULK_LIMIT}` : t`Select all ${ph({ visibleCount: visible.length })}`}
      </label>
      <ul className="grid gap-1 sm:grid-cols-2">{visible.map(row => <li key={row.id}><label className="flex min-h-11 items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4" checked={selected.includes(row.id)} onChange={() => toggle(row)}
          disabled={!selected.includes(row.id) && selected.length >= BULK_LIMIT} />
        <span className="min-w-0 [overflow-wrap:anywhere]">{row.label}</span>
      </label></li>)}</ul>
      {needsReason ? <Field label={t`Reason (shown to the person; needed to decline)`} error={errors.on("reason")}>
        <input className="desk-input" maxLength={500} value={reason} onChange={event => setReason(event.target.value)} />
      </Field> : null}
      <div className="flex flex-wrap gap-2">{decisions.map(decision => {
        const blocked = !selected.length || decide.isPending || Boolean(decision.needsReason && !reason.trim()) || decision.canSubmit?.(selected) === false;
        const needsConfirmation = decision.danger || Boolean(decision.confirmMessage);
        return <button key={decision.key} type="button" className={decision.danger ? "desk-button-danger min-h-11" : "desk-button-primary min-h-11"}
          disabled={blocked} onClick={() => { if (needsConfirmation) { setKeepMembership(null); setConfirming(decision); } else submit(decision); }}>
          {`${decision.label}${needsConfirmation ? "…" : ""} (${selected.length})`}</button>;
      })}</div>
      <LiveStatus className="text-sm text-muted">{decide.isPending ? t`Deciding ${ph({ count: selected.length })}…` : decide.isSuccess && !selected.length ? t`Done: ${ph({ decided: decide.data.decided })} decided.` : t`${ph({ count: selected.length })} selected`}</LiveStatus>
      {errors.general ? <ErrorText message={errors.general} onRetry={retry} /> : null}
    </fieldset> : null}
    <ConfirmDialog open={Boolean(confirming) && !chooseMembership} tone="danger" pending={decide.isPending}
      title={t`${decisionLabel} ${count} selected?`}
      message={confirming?.confirmMessage?.(selected) ?? t`All ${count} selected are decided together, and this cannot be undone from here.`}
      confirmLabel={`${decisionLabel} (${count})`}
      onCancel={() => setConfirming(null)}
      onConfirm={() => { if (confirming) submit(confirming); }} />
    <Modal open={chooseMembership} busy={decide.isPending} title={t`${decisionLabel} ${count} selected?`}
      onClose={() => setConfirming(null)} footer={<div className="desk-actions flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button" disabled={decide.isPending} onClick={() => setConfirming(null)}>{t`Cancel`}</button>
        <button type="button" className="desk-button-primary" disabled={decide.isPending || keepMembership === null}
          onClick={() => { if (confirming) submit(confirming); }}>{decisionLabel}</button>
      </div>}>
      <p className="text-sm">{confirming?.confirmMessage?.(selected)}</p>
      <fieldset className="mt-3" disabled={decide.isPending}>
        <legend className="font-semibold">{t`Membership terms for these refunds`}</legend>
        <label className="flex min-h-11 items-center gap-2"><input type="radio" name={`${id}-membership`}
          checked={keepMembership === true} onChange={() => setKeepMembership(true)} />{t`Keep the memberships`}</label>
        <label className="flex min-h-11 items-center gap-2"><input type="radio" name={`${id}-membership`}
          checked={keepMembership === false} onChange={() => setKeepMembership(false)} />{t`End the membership terms`}</label>
      </fieldset>
    </Modal>
  </div>;
}
