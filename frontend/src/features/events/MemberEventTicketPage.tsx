import { formatEventDateTime } from "./formatEventDateTime";
import { t } from "@lingui/core/macro";
import { refusalText } from "../inventory/publicErrorState";
import { AppShell } from "../../components/shell";
import { CalendarDays } from "lucide-react";
import { saveCalendarBlob } from "./eventCalendar";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { LayoutFrame } from "../../components/layouts/LayoutFrame";
import { ErrorText, Icon, StatusBadge, TicketCard } from "../../components/ui";
import { RouteLink } from "../../components/ui/RouteLink";
import { getAccessToken, memberRequest, memberRequestBlob, refreshAccessToken, StructuredApiError } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { chargesOn } from "../../lib/charges";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { registrationStatusLabel } from "../members/registrationLabels";
import { googleCalendarUrl, saveTicketBlob, type CalendarFields } from "./eventConfirmation";
import { LiveTicketState } from "./eventPresentation/LiveTicketState";
import { DesignedTicket } from "./DesignedTicket";
import { PhotoChoice } from "./eventPresentation/PhotoChoice";
import { TicketManageActions } from "./ticketing/TicketManageActions";
import { AddonOnlyShop } from "./ticketing/AddonOnlyShop";
import { EventMerchLink } from "../shop/EventShopOffers";
import { MemberEventEquipment, memberEventEquipmentEnabled } from "./MemberEventEquipment";
import { safeExternalUrl } from "../../lib/urlSafety";
import { PayByNotice } from "./PayByNotice";
import { MemberEventCancel } from "../members/MemberEventCancel";
import { MemberEventAnswers } from "./MemberEventAnswers";
import { TicketCheckInQrImage, useTicketQr } from "./TicketCheckInQr";

export type MemberEventTicket = Omit<import('../../generated/api').ProgrammeTicket, 'event'> & {
  event: CalendarFields & { id?: number; public_token: string; timezone_name: string; status: string };
  // L1 (G3, X1): the join link only for a confirmed registrant, and the venue map link.
  delivery_mode?: "in_person" | "online" | "hybrid" | null; join_url?: string | null; map_url?: string | null; pay_by?: string | null;
  // persona-fx-public F3: the cancel rule, so an account-only guest cancels here rather than from a membership dashboard.
  can_cancel?: boolean; cancellation_cutoff_at?: string;
  /** Whether the holder may pass the ticket on now, by the rule that decides the offer. */
  transfer?: "allowed" | "payment_due" | "unavailable";
  transfer_offer?: { to_email: string; expires_at: string } | null;
};

const confirmed = (status: string) => ["registered", "attended"].includes(status);

export function MemberEventTicketPage() {
  const { slug, registrationId = "" } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const bootstrap = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const makerspaceId = tenant.mode === "single" ? tenant.makerspaceId : bootstrap.data?.makerspace.id;
  const space = tenant.mode === "single" ? tenant.bootstrap : bootstrap.data;
  const spaceName = space?.branding?.display_name || space?.makerspace.name || t`Makerspace`;
  const [restoring, setRestoring] = useState(!getAccessToken());
  // eslint-disable-next-line react-hooks/exhaustive-deps -- restoring is read only as its mount-time value: one token restore per mount, and re-running after setRestoring(false) would refresh the token again
  useEffect(() => { if (restoring) refreshAccessToken().finally(() => setRestoring(false)); }, []);
  const identity = useQuery({
    queryKey: ["member", "ticket-account"], queryFn: () => memberRequest<{ id: number }>("/auth/me"),
    enabled: !restoring, retry: false, staleTime: 0, gcTime: 0, refetchOnMount: "always",
  });
  const base = `/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}`;
  const ticket = useQuery({
    queryKey: ["event-ticket", makerspaceId, identity.data?.id, registrationId],
    queryFn: () => memberRequest<MemberEventTicket>(`${base}/ticket/`),
    enabled: !restoring && !(identity.error && !isRetryable(identity.error)) && Boolean(identity.data?.id && makerspaceId) && /^\d+$/.test(registrationId),
    retry: false, staleTime: 0, gcTime: 0, refetchOnMount: "always",
    // A lost answer at the door is no refusal: the loaded ticket stays and the page asks again, more slowly (screens-05-r2 F1).
    // An attended ticket keeps polling: the desk can undo a check-in (checkin_lists.undo), and the ticket must follow it back.
    refetchInterval: (query) => (!query.state.error || isRetryable(query.state.error)) && query.state.data && confirmed(query.state.data.status)
      && query.state.data.event.status === "published" ? (query.state.error ? 15_000 : 5000) : false,
    refetchOnWindowFocus: true,
  });
  const download = useMutation({ mutationFn: async () => {
    const blob = await memberRequestBlob(`${base}/ticket.png`);
    saveTicketBlob(blob, ticket.data?.event.title ?? "", ticket.data?.event.id);
  } });
  // persona-fx-public r2 F2: a cancel made here is confirmed in words and focus, after the cancel control has gone.
  const [cancelledHere, setCancelledHere] = useState(false);
  const cancelledNotice = useRef<HTMLDivElement>(null);
  const cancelledNow = ticket.data?.status === "cancelled";
  useEffect(() => { if (cancelledHere && cancelledNow) cancelledNotice.current?.focus(); }, [cancelledHere, cancelledNow]);
  const qrWanted = Boolean(ticket.data && ["published", "completed"].includes(ticket.data.event.status) && ticket.data.ticket_png_available
    && ticket.data.status === "registered");
  const qr = useTicketQr(makerspaceId ?? undefined, ticket.data?.registration_id ?? 0, qrWanted);
  const calendar = useMutation({ mutationFn: async () => {
    const blob = await memberRequestBlob(`${base}/calendar.ics`);
    saveCalendarBlob(blob, ticket.data?.event.title ?? "", ticket.data?.event.id);
  } });
  const failures = [identity.error, ticket.error];
  // Only a refusal takes a loaded ticket away; after an outage it stays, marked as last loaded.
  const refused = failures.find(error => error && !isRetryable(error)) ?? null;
  const authError = refused ?? (ticket.data ? null : failures.find(Boolean) ?? null);
  const stale = !authError && Boolean(ticket.error);
  const unauthenticated = authError instanceof StructuredApiError && authError.status === 401;
  const current = authError ? undefined : ticket.data;
  // The central portal's /member/events/:id/ticket has no selected space: say where tickets live (signing in won't help).
  if (!makerspaceSlug) return <LayoutFrame standalone width="narrow">
    <p role="alert">{t`Open your ticket from a makerspace's member area.`}</p></LayoutFrame>;
  // The sign-in screen is a whole page of its own; nesting it would give this page two h1s.
  if (unauthenticated) return <MemberAuthPanel makerspaceSlug={makerspaceSlug}
    tenantBrand={space ? { name: spaceName, logo: space.branding?.logo_url || space.makerspace.logo_url || undefined } : undefined}
    onAuthenticated={() => { void identity.refetch(); }} />;
  const eventHasTickets = current && ["published", "completed"].includes(current.event.status);
  const mapUrl = safeExternalUrl(current?.map_url);
  const joinUrl = safeExternalUrl(current?.join_url);
  const canDownload = Boolean(current && eventHasTickets && current.ticket_png_available && confirmed(current.status));
  const showQr = canDownload && current?.status === "registered" && qr.state === "loaded";
  const mark = <div className={`grid h-full place-items-center rounded-xl ${canDownload ? "bg-success-soft text-success-ink" : "bg-warn-soft text-warn-ink"}`}>
    <Icon name={canDownload ? "CheckCircle" : "Clock"} className="h-16 w-16" /></div>;
  // Shown on the generic card, and beside a designed ticket's picture (screens-05 F1).
  const facts = current ? [
    { label: t`When`, value: <time dateTime={current.event.starts_at}>{formatEventDateTime(current.event.starts_at, current.event.timezone_name)}</time> },
    ...(current.event.location || mapUrl ? [{ label: t`Where`, value: <span className="grid gap-1">
      {current.event.location ? <span>{current.event.location}</span> : null}
      {mapUrl ? <a className="text-brand-ink underline" href={mapUrl} target="_blank" rel="noopener noreferrer">{t`Open the map`}<span className="sr-only">{" "}{t`(opens in a new tab)`}</span></a> : null}
    </span> }] : []),
    ...(joinUrl ? [{ label: t`Join online`, value: <a className="break-all text-brand-ink underline" href={joinUrl} target="_blank" rel="noopener noreferrer">{joinUrl}</a> }] : []),
    { label: t`Status`, value: <StatusBadge status={current.status} label={registrationStatusLabel(current.status)} /> },
    { label: t`Registration`, value: `#${current.registration_id}` },
  ] : [];
  const allEvents = { label: t`All events`, href: tenantPath("events") };
  return <AppShell variant="member" compactNav="drawer" activeKey="ticket" nav={[{ key: 'events', items: [
    { key: 'events', label: t`Events`, href: tenantPath('events'), icon: CalendarDays },
    { key: 'ticket', label: t`Tickets and certificates`, href: tenantPath('member/events/history'), icon: CalendarDays },
  ] }]} user={{ name: t`Your account`, menu: [{ label: t`Account`, href: tenantPath('member/account') }] }}><CenteredCardLayout standalone={false} width={480} eyebrow={spaceName} title={t`Your event ticket`}
    state={restoring || identity.isLoading || ticket.isLoading || bootstrap.isLoading ? { status: "loading" } : { status: "ready" }}
    body={current?.event.status === "cancelled" ? t`This event was cancelled.` : current?.status === "cancelled" ? undefined : !eventHasTickets ? t`This ticket is not available right now.`
      : canDownload ? t`Download your ticket and bring it to event check-in.` : t`A ticket download is available once your registration is confirmed.`}
    content={<div className="grid gap-4">
      {authError ? <ErrorText message={authError instanceof StructuredApiError && authError.status === 404 ? t`Ticket not found.` : isRetryable(authError) ? t`Couldn't load this ticket. Try again.` : refusalText(authError)} onRetry={isRetryable(authError) ? () => { void (identity.error ? identity.refetch() : ticket.refetch()); } : undefined} /> : null}
      {stale ? <ErrorText announcement="status" message={t`We couldn't refresh your ticket. This is your ticket as last loaded.`} onRetry={() => { void ticket.refetch(); }} /> : null}
      {/* Decision 588: Retry only for an outage; "Ticket not found." and other refusals keep the nav and All events way out. */}
      {bootstrap.error ? <ErrorText message={isRetryable(bootstrap.error) ? (t`Unable to load this makerspace.`) : refusalText(bootstrap.error)} onRetry={isRetryable(bootstrap.error) ? () => { void bootstrap.refetch(); } : undefined} /> : null}
      {current ? <>
        {/* Only a confirmed or used place is "ready for check-in"; a cancelled, waitlisted or pending one is not. */}
        {eventHasTickets && (current.status === "registered" || current.status === "attended")
          ? <LiveTicketState status={current.status} attendedAt={current.attended_at} timeZone={current.event.timezone_name} /> : null}
        {/* A cancel made here moves focus to it, which reads it; otherwise it is the page (aud-a11y-r2 F5). */}
        {current.status === "cancelled" && current.event.status !== "cancelled" ? <div ref={cancelledNotice} tabIndex={-1}
          className="grid gap-1 rounded-control border border-line p-3 text-sm focus-visible:outline-2 focus-visible:outline-focus">
          <p className="font-semibold text-ink">{cancelledHere ? t`You cancelled this registration.` : t`This registration was cancelled.`}</p>
          <p className="text-muted">{t`If you paid, any refund follows the event's cancellation policy.`}</p>
        </div> : null}
        <PayByNotice payBy={current.pay_by} audience="guest" timeZone={current.event.timezone_name} />
        {/* Parity D17: the space's designed ticket while the place is confirmed and not yet used. */}
        <DesignedTicket registrationId={current.registration_id} eventTitle={current.event.title}
          enabled={current.status === "registered" && canDownload && Boolean(space?.features?.includes("events.ticket_designs"))}
          facts={facts}
          fallback={<TicketCard organisation={spaceName} title={current.event.title}
          fields={facts}
          qr={showQr && qr.src ? <TicketCheckInQrImage src={qr.src} eventTitle={current.event.title} /> : mark}
          caption={showQr ? t`Show this code at event check-in. The downloadable ticket carries the same code.`
            : qr.state === "failed" ? t`Your check-in code could not be loaded. Try again, or download the ticket: it carries the same code.`
            : qr.state === "loading" ? t`Loading your check-in code…` : canDownload ? t`Your check-in code is on the downloadable ticket.` : current.status === "cancelled" ? t`No check-in code: this registration was cancelled.` : eventHasTickets ? t`Your check-in code appears once the makerspace confirms your place.` : t`Ticket downloads are closed.`} />} />
        {qr.state === "failed" ? <button type="button" className="desk-button" onClick={qr.retry}>{t`Try again`}</button> : null}
        <div className="flex flex-wrap gap-2">
          {confirmed(current.status) && eventHasTickets ? <a className="desk-button flex-1" href={googleCalendarUrl(current.event)} target="_blank" rel="noopener noreferrer">{t`Add to Google Calendar`}</a> : null}
          <button className="desk-button flex-1" type="button" disabled={calendar.isPending} onClick={() => calendar.mutate()}>{t`Download registration calendar`}</button>
        </div>
        {makerspaceId ? <TicketManageActions makerspaceId={makerspaceId} makerspaceSlug={makerspaceSlug} registrationId={current.registration_id} status={current.status} event={current.event}
          currentTicketTypeId={current.ticket_type_id ?? null} transfer={current.transfer} transferOffer={current.transfer_offer} /> : null}
        {makerspaceId ? <MemberEventAnswers makerspaceId={makerspaceId} registrationId={current.registration_id} status={current.status} /> : null}
        {makerspaceId ? <MemberEventCancel makerspaceId={makerspaceId} makerspaceSlug={makerspaceSlug} registrationId={current.registration_id} status={current.status}
          canCancel={current.can_cancel} cutoffAt={current.cancellation_cutoff_at} timeZone={current.event.timezone_name} onCancelled={() => setCancelledHere(true)} /> : null}
        {/* Decision 214: a confirmed registrant's own event equipment; hidden unless the space lends for events. */}
        {confirmed(current.status) && makerspaceId && memberEventEquipmentEnabled(space) ? <MemberEventEquipment makerspaceId={makerspaceId} registrationId={current.registration_id}
          timeZone={current.event.timezone_name} requestHref={tenantPath("inventory")} historyHref={tenantPath("member/loans/history")} /> : null}
        <RouteLink className="desk-button" href={tenantPath("member/events/history")}>{t`Your event history`}</RouteLink>
        {/* Hack-money G9: a confirmed place on an approval event may buy add-ons alone. */}
        {confirmed(current.status) && makerspaceId && space?.features?.includes("events.accepted_addons") && space.features.includes("events.addons")
          ? <AddonOnlyShop makerspaceSlug={makerspaceSlug} makerspaceId={makerspaceId} publicToken={current.event.public_token} free={!chargesOn(space, "events")}
            ordersHref={orderId => tenantPath(`member/orders/${orderId}`)} /> : null}
        {/* #135 Q-S18: shop merch for this event is its own shop order, never part of the registration. */}
        {confirmed(current.status) ? <EventMerchLink slug={makerspaceSlug} publicToken={current.event.public_token} bootstrap={space} path={tenantPath} /> : null}
        {current.event.id && makerspaceId ? <PhotoChoice actorId={identity.data?.id} makerspaceId={makerspaceId} eventId={current.event.id} eventName={current.event.title} /> : null}
        {calendar.error ? <ErrorText message={t`Could not download this calendar.`} /> : null}
        {download.error ? <ErrorText message={download.error instanceof StructuredApiError && download.error.status === 429 ? t`Please wait before downloading another ticket.` : t`Could not download this ticket. Try again.`} /> : null}
      </> : null}
    </div>}
    primary={canDownload ? { label: t`Download ticket PNG`, pending: download.isPending, pendingLabel: t`Preparing ticket…`, onClick: () => download.mutate() } : allEvents}
    escape={canDownload ? allEvents : undefined} /></AppShell>;
}
