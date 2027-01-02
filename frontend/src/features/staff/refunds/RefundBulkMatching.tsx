import { ph, plural, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ConfirmDialog, Field } from "../../../components/ui";
import { MATCHING_LIMIT, collectMatching, decideMatching, type MatchingDecision, type MatchingResult } from "./refundMatchingBatches";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Interrupted = Error & Partial<MatchingResult>;

/**
 * Persona-fx-events F10: "decide all N matching" for the filtered refund view (one event, say), across
 * every page rather than the rows on screen. The server still decides each case's authority; a case it
 * refuses, or one that needs its own amount, receipt or membership choice, is skipped and listed.
 */
export function RefundBulkMatching({ makerspaceId, eventId, count, onDone }: {
  makerspaceId: number; eventId?: number; count: number; onDone: () => void;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  useUnsavedWork(open && Boolean(reason.trim()));
  const [confirming, setConfirming] = useState<MatchingDecision | null>(null);
  const run = useMutation({
    mutationFn: async (decision: MatchingDecision) => {
      const { rows } = await collectMatching(makerspaceId, eventId);
      return decideMatching(makerspaceId, decision, reason.trim(), rows);
    },
    onSuccess: () => setReason(""),
    onSettled: () => { setConfirming(null); onDone(); },
  });
  const shown = Math.min(count, MATCHING_LIMIT);
  const failure = run.error as Interrupted | null;
  const result: Partial<MatchingResult> | undefined = run.data ?? (failure ? { decided: failure.decided, skipped: failure.skipped } : undefined);
  const skipped = result?.skipped ?? [];
  return <div className="mb-4 grid gap-2">
    <button type="button" className="desk-button min-h-11 w-fit" aria-expanded={open} aria-controls={`${id}-panel`}
      onClick={() => setOpen(value => !value)}>{open ? t`Close` : t`Decide all ${count} matching`}</button>
    {open ? <fieldset id={`${id}-panel`} className="grid gap-3 rounded-xl border border-line bg-panel p-3" disabled={run.isPending}>
      <legend className="title-section px-1">{t`Decide every refund in this view`}</legend>
      <p className="text-sm text-muted">{count > MATCHING_LIMIT
        ? t`This acts on the first ${MATCHING_LIMIT} of ${count} waiting refunds in this view, on every page. Run it again for the rest.`
        : plural(ph({ count: count }), { one: "This acts on the # waiting refund in this view.", other: "This acts on all # waiting refunds in this view, on every page." })}{" "}
        {t`Refunds you can't decide, or that need their own amount, receipt or membership choice, are skipped and listed.`}</p>
      <Field label={t`Reason (shown to the person; needed to decline)`}>
        <input className="desk-input" maxLength={500} value={reason} onChange={event => setReason(event.target.value)} />
      </Field>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button-primary min-h-11" onClick={() => setConfirming("approve")}>{t`Approve all ${shown}…`}</button>
        <button type="button" className="desk-button-danger min-h-11" disabled={!reason.trim()}
          onClick={() => setConfirming("decline")}>{t`Decline all ${shown}…`}</button>
      </div>
    </fieldset> : null}
    {result && (run.isSuccess || failure) ? <LiveStatus as="div" className="grid gap-1 text-sm">
      <p>{plural(ph({ count: result.decided?.length ?? 0 }), { one: "# refund decided.", other: "# refunds decided." })}{" "}
        {plural(ph({ count: skipped.length }), { one: "# refund skipped.", other: "# refunds skipped." })}</p>
      {skipped.length ? <ul className="grid gap-1 text-muted">{skipped.map(row =>
        <li key={row.id} className="[overflow-wrap:anywhere]">{t`${ph({ label: row.label })}: ${ph({ why: row.why })}`}</li>)}</ul> : null}
    </LiveStatus> : null}
    {failure ? <p role="alert" className="text-sm text-danger">{t`Stopped before the end: ${ph({ failureMessage: failure.message })} Refresh the list and try again for the rest.`}</p> : null}
    <ConfirmDialog open={confirming !== null} tone={confirming === "decline" ? "danger" : "default"} pending={run.isPending}
      title={confirming === "decline" ? t`Decline these refunds` : t`Approve these refunds`}
      message={confirming === "decline" ? plural(ph({ count: shown }), { one: "Decline # refund? The member sees your reason.", other: "Decline up to # refunds? Each member sees your reason." })
        : plural(ph({ count: shown }), { one: "Approve # refund for its due amount? The money goes back through the payment provider.", other: "Approve up to # refunds, each for its due amount? The money goes back through the payment providers." })}
      confirmLabel={confirming === "decline" ? t`Decline all` : t`Approve all`}
      onCancel={() => { if (!run.isPending) setConfirming(null); }}
      onConfirm={() => { if (confirming && !run.isPending) run.mutate(confirming); }} />
  </div>;
}
