import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { StructuredApiError } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { formatMinorMoney } from "../../../lib/money";
import { ActionDialog } from "./ActionDialog";
import { useSpaceAction, type HealthCard } from "./spacesApi";
import { ConfirmWordInput } from "../../../components/ui/ConfirmWordInput";

/** The outstanding amounts a purge refusal names: pending payments (decimal strings) and open event payouts (minor units), per currency. */
export function unsettledLines(amounts: unknown): string[] {
  if (!amounts || typeof amounts !== "object") return [];
  const { pending_payments: pending, open_event_payouts_minor: payouts } = amounts as { pending_payments?: Record<string, string>; open_event_payouts_minor?: Record<string, number> };
  const lines: string[] = [];
  for (const [currency, value] of Object.entries(pending ?? {})) { const code = currency.toUpperCase(); lines.push(t`Pending payments: ${value} ${code}`); }
  for (const [currency, minor] of Object.entries(payouts ?? {})) { const money = formatMinorMoney(minor, currency); lines.push(t`Open event payouts: ${money}`); }
  return lines;
}

/** What the health card of an aborted import says a purge takes with it. Read as unknown until the API types name it. */
function importPurge(card: object): { unsettled?: unknown; peopleRecorded: boolean } {
  const told = "import_purge" in card ? card.import_purge : null;
  if (!told || typeof told !== "object") return { peopleRecorded: true };
  return { unsettled: "unsettled" in told ? told.unsettled : null, peopleRecorded: !("people_recorded" in told) || told.people_recorded !== false };
}

/** Where a moved space went. Read as unknown until the API types name it. */
function movedOut(card: object): { server: string; fingerprint: string; date: string } | null {
  const told = "moved_out" in card ? card.moved_out : null;
  if (!told || typeof told !== "object") return null;
  const { server, fingerprint, moved_at: at } = told as Record<string, unknown>;
  return { server: String(server ?? ""), fingerprint: String(fingerprint ?? ""), date: typeof at === "string" ? formatDate(at) : "" };
}

/** Purge deletes an archived space, or an aborted import, for good, so the slug must be typed out to confirm. */
export function PurgeDialog({ card, onClose }: { card: HealthCard; onClose: () => void }) {
  const [slug, setSlug] = useState("");
  const [runsThere, setRunsThere] = useState(false);
  const mutation = useSpaceAction<void>(card.id, "purge", () => { toast(t`${ph({ cardName: card.name })} was purged.`); onClose(); });
  // Decision 1132(a): a space that still owes or is owed money is never purged. The service raises 409
  // `purge_refused_unsettled_money` with `amounts`; the purge route today re-wraps it as `lifecycle_refused` with the
  // sentence only (backend gap B5), so both are handled and the amounts show whenever the body carries them.
  const refusal = mutation.error instanceof StructuredApiError && mutation.error.status === 409 ? mutation.error : null;
  const unsettled = refusal?.code === "purge_refused_unsettled_money";
  const owed = unsettled ? unsettledLines(refusal?.body.amounts) : [];
  const copy = importPurge(card);
  const moved = movedOut(card);
  const copied = unsettledLines(copy.unsettled);
  const refused = Boolean(refusal) && (unsettled || refusal?.code === "lifecycle_refused");
  return <ActionDialog title={t`Purge this space`} tone="danger" confirmLabel={t`Purge for good`} pending={mutation.isPending}
    error={mutation.error} canSubmit={slug.trim() === card.slug && (!moved || runsThere)} onCancel={onClose}
    message={<><Trans>Every record, file and account link of <strong className="text-ink">{ph({ cardName: card.name })}</strong> is deleted. This cannot be undone.</Trans>
      {card.lifecycle_state === "aborted" ? <>{" "}{copy.peopleRecorded
        ? <Trans>People who came only with this import are deleted too.</Trans>
        : <Trans>This import has no record of the people it created, so they stay.</Trans>}</> : null}</>}
    onSubmit={() => mutation.mutate({ confirm_slug: slug.trim() })}>
    {moved ? <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-3 text-sm text-warn-ink">
      <p className="break-words">{t`This space moved to another server on ${ph({ date: moved.date })}: ${ph({ server: moved.server })}, fingerprint ${ph({ fingerprint: moved.fingerprint })}. First make sure that it is switched on there. Until then this may be the only complete copy.`}</p>
      <label className="flex min-h-11 items-start gap-2"><input type="checkbox" className="mt-1" checked={runsThere} onChange={event => setRunsThere(event.target.checked)} />{t`The space is switched on there, or nobody needs it any more.`}</label>
    </div> : null}
    {copied.length ? <div role="note" className="grid gap-1 text-sm text-muted">
      <ul className="list-disc pl-5">{copied.map(line => <li key={line}>{line}</li>)}</ul>
      <p>{t`This money is settled on the old server. Make sure that server has the space back before you delete this copy.`}</p>
    </div> : null}
    {refused ? <div role="note" className="grid gap-1 text-sm text-muted">
      <p>{t`Nothing was deleted. If money is outstanding, settle each pending payment or open event payout in this space, or cancel it, then purge again. Payment records are never purged while money is owed.`}</p>
      {owed.length ? <ul className="list-disc pl-5">{owed.map(line => <li key={line}>{line}</li>)}</ul> : null}
    </div> : null}
    <Field label={t`Type ${ph({ cardSlug: card.slug })} to confirm`}>
      <ConfirmWordInput value={slug} onChange={event => setSlug(event.target.value)} />
    </Field>
  </ActionDialog>;
}
