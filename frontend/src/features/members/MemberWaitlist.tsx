import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, Field, ListRow, StatusPill } from "../../components/ui";
import { submitPublicRequest } from "../inventory/api";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { formatWhen, waitlistApi, waitlistKeys, type WaitlistEntry } from "../inventory/waitlistApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** My waitlist places: position while waiting, the hold deadline once offered, and Leave. */
export function MemberWaitlist({ makerspaceId, makerspaceSlug, timeZone }: { makerspaceId: number; makerspaceSlug: string; timeZone?: string }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: waitlistKeys.member(makerspaceId), queryFn: () => waitlistApi.mine(makerspaceId), retry: false });
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: waitlistKeys.member(makerspaceId) }),
    client.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] }),
  ]);
  const [leaving, setLeaving] = useState<WaitlistEntry | null>(null);
  const leave = useMutation({ mutationFn: (entry: WaitlistEntry) => waitlistApi.leave(makerspaceId, entry.id),
    onSuccess: () => { setLeaving(null); return refresh(); } });
  const rows = (query.data ?? []).filter(entry => entry.status !== "claimed");
  if (query.isLoading || (!rows.length && !query.error)) return null;
  return <section aria-label={t`Waitlist`} className="grid gap-3">
    <h2 className="title-panel">{t`Waitlist`}</h2>
    {/* Decision 588: a refusal (403, typed 404) would answer the same again, so only an outage offers Retry. */}
    {query.error ? <ErrorText message={isRetryable(query.error) ? t`Couldn't load your waitlist places. Try again later.` : query.error.message}
      onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} /> : rows.map(entry => <ListRow key={entry.id}
      title={`${entry.product_name} ×${entry.quantity}`}
      identity={{ kind: "icon", icon: entry.status === "offered" ? "CheckCircle" : "Clock", tone: entry.status === "offered" ? "success" : "info" }}
      meta={entry.status === "offered" && entry.offer_expires_at ? t`Held for you until ${ph({ offerExpiresAt: formatWhen(entry.offer_expires_at, timeZone) })}`
        : entry.position ? t`Number ${ph({ position: entry.position })} in line` : t`Waiting`}
      right={<div className="grid justify-items-start gap-2">
        <StatusPill label={entry.status === "offered" ? t`Ready for you` : t`Waiting`} tone={entry.status === "offered" ? "success" : "info"} />
        {entry.status === "offered" ? <ClaimOffer entry={entry} makerspaceSlug={makerspaceSlug} onDone={refresh} /> : null}
        <button type="button" className="desk-button-ghost" disabled={leave.isPending} onClick={() => setLeaving(entry)}>
          {leave.isPending && leave.variables?.id === entry.id ? t`Leaving…` : t`Leave`}</button>
      </div>} />)}
    {leave.error ? <ErrorText message={leave.error.message} onRetry={isRetryable(leave.error) && leave.variables
      ? () => setLeaving(leave.variables ?? null) : undefined} /> : null}
    <ConfirmDialog open={Boolean(leaving)} title={leaving?.product_name ? t`Leave the waitlist for ${ph({ productName: leaving.product_name })}?` : t`Leave the waitlist for this item?`}
      message={leaving?.status === "offered" ? t`The items held for you go to the next person in line.` : t`You lose your place in line.`}
      confirmLabel={t`Leave waitlist`} cancelLabel={t`Stay in line`} tone="danger" pending={leave.isPending}
      onConfirm={() => { if (leaving) { setLeaving(null); leave.mutate(leaving); } }} onCancel={() => setLeaving(null)} />
  </section>;
}

/** Turns a held offer into a borrow request; the server matches it to the offer through `waitlist_entry_id`. */
function ClaimOffer({ entry, makerspaceSlug, onDone }: { entry: WaitlistEntry; makerspaceSlug: string; onDone: () => unknown }) {
  const [open, setOpen] = useState(false);
  const [purpose, setPurpose] = useState("");
  const claim = useMutation({
    mutationFn: () => submitPublicRequest(makerspaceSlug, { requested_for: purpose.trim(),
      items: [{ product_id: entry.product, quantity: entry.quantity }], waitlist_entry_id: entry.id }),
    onSuccess: () => { void onDone(); },
  });
  const fields = placeFieldErrors(claim.error, ["requested_for"]);
  useUnsavedWork(Boolean(purpose.trim()) && !claim.isSuccess);
  if (claim.isSuccess) return <LiveStatus className="text-sm text-muted">{t`Request sent. Staff will review it.`}</LiveStatus>;
  if (!open) return <button type="button" className="desk-button-brand" onClick={() => setOpen(true)}>{t`Request it`}</button>;
  return <form className="grid gap-2" onSubmit={event => { event.preventDefault(); if (!claim.isPending && purpose.trim()) claim.mutate(); }}>
    <Field label={t`What do you need it for?`} error={fields.on("requested_for")}><textarea className="desk-input min-h-20 w-full" required disabled={claim.isPending} value={purpose} onChange={event => setPurpose(event.target.value)} /></Field>
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-brand" disabled={!purpose.trim() || claim.isPending}>{claim.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send request`}</button>
      <button type="button" className="desk-button-ghost" disabled={claim.isPending} onClick={() => setOpen(false)}>{t`Cancel`}</button>
    </div>
    {fields.general ? <ErrorText message={fields.general} onRetry={purpose.trim() && isRetryable(claim.error) && !(claim.error instanceof StructuredApiError && claim.error.status === 429) ? () => claim.mutate() : undefined} /> : null}
  </form>;
}
