import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Card, ConfirmDialog, ErrorText, Field } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { useTenantPath } from "../../../lib/tenant";
import { fetchShop, money, ticketingKeys } from "./ticketingApi";
import { changeTicketType, previewTicketChange, safeCheckoutUrl, type OpenTransferOffer } from "./ticketingMemberApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { TransferCard } from "./TransferCard";

/** `needs_approval`: staff approve every guest of this event, so nobody can pass a ticket on (decision 2361). */
export type TransferState = "allowed" | "payment_due" | "needs_approval" | "unavailable";

type Props = {
  makerspaceId: number; makerspaceSlug: string; registrationId: number; status: string;
  event: { public_token: string; starts_at: string; timezone_name?: string }; currentTicketTypeId?: number | null;
  /** From the ticket: the server decides, so nobody types an address only to be refused (journeys-leads-2 F5). */
  transfer?: TransferState;
  transferOffer?: OpenTransferOffer | null;
};

function errorMessage(error: unknown) {
  if (error instanceof StructuredApiError) return error.detail ?? error.message;
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}

/** Release 2 L6 (G32, X39): pass my ticket to someone else, or switch to another ticket type.
 * Only for a confirmed place at an event that has not started; the server decides the money. */
export function TicketManageActions({ makerspaceId, makerspaceSlug, registrationId, status, event, currentTicketTypeId, transfer, transferOffer = null }: Props) {
  const tenantPath = useTenantPath(makerspaceSlug);
  const confirmed = status === "registered" || status === "attended";
  const upcoming = Date.parse(event.starts_at) > Date.now();
  if (!confirmed || !upcoming || !makerspaceId) return null;
  return <div className="grid gap-4">
    {transfer === "allowed" || transferOffer ? <TransferCard key={`${makerspaceId}:${registrationId}`} makerspaceId={makerspaceId} registrationId={registrationId} timeZone={event.timezone_name}
      offer={transferOffer} canOffer={transfer === "allowed"} /> : null}
    {transfer === "payment_due" ? <Card><h2 className="title-section">{t`Transfer this ticket`}</h2>
      <p className="mt-2 text-sm text-muted">{t`Something is still owed on this ticket. Pay it first, then you can pass the ticket on.`}</p>
      <a className="desk-button mt-3 w-fit" href={tenantPath("member/payments")}>{t`See what you owe`}</a></Card> : null}
    {transfer === "needs_approval" ? <Card><h2 className="title-section">{t`Pass this ticket on`}</h2>
      <p className="mt-2 text-sm text-muted">{t`You can't pass this ticket on, because the organisers approve every guest of this event. If you can't come, give your place back, or ask the organisers.`}</p></Card> : null}
    <ChangeTypeCard makerspaceId={makerspaceId} makerspaceSlug={makerspaceSlug} registrationId={registrationId}
      publicToken={event.public_token} currentTicketTypeId={currentTicketTypeId ?? null} />
  </div>;
}

function ChangeTypeCard({ makerspaceId, makerspaceSlug, registrationId, publicToken, currentTicketTypeId }: {
  makerspaceId: number; makerspaceSlug: string; registrationId: number; publicToken: string; currentTicketTypeId: number | null;
}) {
  const client = useQueryClient();
  const tenantPath = useTenantPath(makerspaceSlug);
  const shop = useQuery({ queryKey: ticketingKeys.shop(makerspaceSlug, publicToken), retry: false,
    enabled: Boolean(makerspaceSlug && publicToken), queryFn: () => fetchShop(makerspaceSlug, publicToken) });
  const [choice, setChoice] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const operation = useRef<{ digest: string; key: string } | null>(null);
  const previewKey = ["ticket-change", makerspaceId, registrationId];
  const availability = useQuery({ queryKey: [...previewKey, "status"], retry: false,
    enabled: shop.data?.orders_enabled === true, queryFn: () => previewTicketChange(makerspaceId, registrationId) });
  const preview = useQuery({ queryKey: [...previewKey, choice], retry: false,
    enabled: choice > 0 && availability.data?.status === "available",
    queryFn: () => previewTicketChange(makerspaceId, registrationId, choice) });
  const quote = preview.data?.status === "quoted" ? preview.data : undefined;
  const change = useMutation({ mutationFn: ({ ticket, digest }: { ticket: number; digest: string }) => {
    if (operation.current?.digest !== digest) operation.current = { digest, key: crypto.randomUUID() };
    return changeTicketType(makerspaceId, registrationId, ticket, digest, operation.current.key);
  }, onSuccess: result => {
    operation.current = null;
    if (result.status === "changed") {
      setChoice(0);
      void client.invalidateQueries({ queryKey: ["event-ticket"] });
    }
    void client.invalidateQueries({ queryKey: previewKey });
  }, onError: error => {
    if (error instanceof StructuredApiError && ["price_changed", "type_change_pending"].includes(error.code ?? "")) {
      void client.invalidateQueries({ queryKey: previewKey });
    }
  } });
  const options = (shop.data?.ticket_types ?? []).filter(row => !row.sold_out && row.id !== currentTicketTypeId
    && row.pricing_mode === "fixed" && row.seats_per_ticket === 1);
  if (shop.isLoading) return null;
  if (shop.error || !shop.data?.orders_enabled || availability.isPending) return null;
  if (availability.error instanceof StructuredApiError && [404, 409].includes(availability.error.status)) return null;
  const result = change.data ?? (availability.data?.status === "available" ? preview.data : availability.data);
  const checkout = safeCheckoutUrl(result?.checkout_url);
  const pending = result?.status === "payment_required" || result?.status === "payment_pending";
  if (!options.length && !pending && result?.status !== "changed") return null;
  const difference = Number(quote?.difference);
  const amount = quote?.currency ? money(Math.abs(difference).toString(), quote.currency) : "";
  const terms = difference > 0 ? t`You pay ${amount} to finish the change.`
    : difference < 0 ? t`Staff will review a refund of up to ${amount}.` : t`There is no price difference.`;
  // line-web-02-r5 F2: one always-mounted status node per card carries the terms, the result or the pending step.
  const status = pending ? (result?.status === "payment_pending" ? t`A payment must be settled before you can change this ticket.`
    : t`Pay the difference to finish the change.`) : result?.status === "changed" ? t`Your ticket type is changed.` : quote ? terms : "";
  return <Card><form className="grid gap-3" onSubmit={e => { e.preventDefault(); if (quote?.digest && !pending && !change.isPending) setConfirming(true); }}>
    <h2 className="title-section">{t`Change ticket type`}</h2>
    {!pending && options.length ? <Field label={t`New ticket type`}><select className="desk-input" value={choice} required disabled={change.isPending} onChange={e => {
      change.reset(); setChoice(Number(e.target.value));
    }}>
      <option value={0} disabled>{t`Choose a ticket type`}</option>
      {options.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
    </select></Field> : null}
    <p role="status" className={!status ? "sr-only" : status === terms ? undefined : "text-sm text-ink"}>{status}</p>
    {availability.error || preview.error ? <ErrorText message={errorMessage(availability.error ?? preview.error)} /> : null}
    {change.error ? <ErrorText message={errorMessage(change.error)} /> : null}
    {pending ? <div className="flex flex-wrap gap-2">
      {checkout ? <a className="desk-button" href={checkout}>{t`Pay the difference`}</a> : null}
      {result?.order ? <a className="desk-button" href={tenantPath(`member/orders/${result.order.id}`)}>{t`View the order`}</a> : null}
    </div> : null}
    {!pending && options.length ? <button type="submit" className="desk-button justify-self-start" disabled={change.isPending || preview.isFetching || !quote?.digest}>
      {change.isPending ? <><BoxArt size={16} mono />{t`Changing…`}</> : t`Change my ticket`}</button> : null}
    <ConfirmDialog open={confirming} title={t`Change your ticket type?`} message={terms} confirmLabel={t`Confirm ticket change`}
      onCancel={() => setConfirming(false)} onConfirm={() => {
        setConfirming(false);
        if (quote?.digest && !pending && !change.isPending) change.mutate({ ticket: choice, digest: quote.digest });
      }} />
  </form></Card>;
}
