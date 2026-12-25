import { t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { memberRequest } from "../../lib/api";
import { formatZonedDateTime } from "../../lib/format";
import type { EventHistory } from "../events/eventHistoryApi";
import type { MemberBooking } from "../bookings/MyBookings";
import { EquipmentPurpose, type EquipmentPurposeValue } from "./EquipmentPurpose";
import { PendingIntake, type RequestFields, type SelfBody, type SelfResult } from "./contextualIntake";
import { KitChoice } from "./KitChoice";
import type { SafeKit } from "./equipmentKitsApi";
import { useContextualIntent } from "./useContextualIntent";
import { PagePager } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";

type BookingPage = { results: MemberBooking[]; count: number; next: string | null };
/** What the panel's one submit button should do: `chosen` means an event, booking or kit was picked here. */
export type ContextualChoice = { chosen: boolean; ready: boolean;
  /** Why it is not ready: an earlier linked request is still open, nothing to borrow, or the choice is gone. */
  blocked?: "earlier" | "items" | "choice"; sending: boolean; submit: () => void };

/** Links a request to the member's event, booking or kit. It has no button of its own: a second one let the
 *  main button send the request without the link (screens-09 F6). */
export function ContextualRequest({ scope, slug, makerspaceId, eventsEnabled, bookingsEnabled, fields, onChoice, onComplete, onSuccess, onLock, onDenied, pendingOwner, admitted }: {
  scope: string; slug: string; makerspaceId: number; eventsEnabled: boolean; bookingsEnabled: boolean; fields: RequestFields; onChoice: (choice?: ContextualChoice) => void; onComplete?: (result: SelfResult) => void; onSuccess?: (result: SelfResult, scope: string) => void; onLock: () => void; onDenied: () => void; pendingOwner: PendingIntake<SelfBody>; admitted: () => boolean;
}) {
  const client = useQueryClient();
  const [denied, setDenied] = useState(false);
  const [value, setValue] = useState<EquipmentPurposeValue>({ eventRegistrationId: null, bookingToken: null });
  const [bookingPage, setBookingPage] = useState(1);
  const [kit, setKit] = useState<SafeKit | null>(null);
  const events = useQuery({ queryKey: ["contextual-intake", scope, "events"], enabled: eventsEnabled && !denied, retry: false,
    queryFn: () => memberRequest<EventHistory>(`/member/makerspaces/${makerspaceId}/event-history/`) });
  const bookings = useQuery({ queryKey: ["contextual-intake", scope, "bookings", bookingPage], enabled: bookingsEnabled && !denied, retry: false,
    queryFn: () => memberRequest<BookingPage>(`/public/${encodeURIComponent(slug)}/my-bookings/?period=upcoming&page=${bookingPage}`) });
  useStepBackPage(bookings, bookingPage, setBookingPage);
  const conceal = () => { setDenied(true); setValue({ eventRegistrationId: null, bookingToken: null }); client.removeQueries({ queryKey: ["contextual-intake", scope] }); };
  const intent = useContextualIntent(scope, slug, pendingOwner, conceal, onDenied, admitted, onSuccess);
  const busy = intent.state === "sending" || intent.state === "uncertain";
  const retryAllowed = Boolean(intent.pendingBody) && (!intent.pendingBody?.event_registration_id || eventsEnabled) && (!intent.pendingBody?.booking_token || bookingsEnabled);
  const eventChoices = events.isError ? [] : (events.data?.registrations ?? []).filter(row => ["registered", "attended"].includes(row.status))
    .map(row => ({ registrationId: row.registration_id, label: row.event.title }));
  const bookingChoices = bookings.isError ? [] : (bookings.data?.results ?? []).filter(row => row.status === "confirmed")
    .map(row => ({ token: row.public_token, label: `${row.space_name} - ${formatZonedDateTime(row.starts_at, row.timezone)}` }));
  const selectedAllowed = (!value.eventRegistrationId || eventsEnabled && !events.isError && eventChoices.some(row => row.registrationId === value.eventRegistrationId))
    && (!value.bookingToken || bookingsEnabled && !bookings.isError && bookingChoices.some(row => row.token === value.bookingToken));
  async function finish(result: Promise<SelfResult | undefined>) {
    const done = await result;
    if (!done) return;
    setValue({ eventRegistrationId: null, bookingToken: null }); setKit(null); // the next request starts unlinked
    if (!onSuccess) onComplete?.(done);
  }
  const selectedFields: RequestFields = kit ? { requested_for: fields.requested_for, website: fields.website, pickup_from: fields.pickup_from, pickup_until: fields.pickup_until, waitlist_entry_id: fields.waitlist_entry_id, kit: { id: kit.id, version: kit.version } } : fields;
  const chosen = !denied && Boolean(kit || value.eventRegistrationId || value.bookingToken);
  const blocked = busy ? "earlier" : !kit && !fields.items?.length ? "items" : selectedAllowed ? undefined : "choice";
  const ready = !denied && !blocked;
  const sending = intent.state === "sending";
  const submit = () => {
    if (!admitted()) { conceal(); return; }
    onLock();
    void finish(intent.begin(selectedFields, value.eventRegistrationId, value.bookingToken));
  };
  // The panel holds a stable function that always runs the latest one.
  const latest = useRef(submit); latest.current = submit;
  useEffect(() => { onChoice({ chosen, ready, blocked, sending, submit: () => latest.current() }); }, [onChoice, chosen, ready, blocked, sending]);
  useEffect(() => () => onChoice(undefined), [onChoice]);
  if (denied) return <LiveStatus className="text-sm text-muted">{t`This request is unavailable for your access.`}</LiveStatus>;
  return <section className="grid gap-3" data-replay-block>
    <EquipmentPurpose value={value} onChange={setValue} events={eventChoices} bookings={bookingChoices} eventsEnabled={eventsEnabled} bookingsEnabled={bookingsEnabled} disabled={busy} />
    <KitChoice scope={scope} slug={slug} value={kit} onChange={setKit} disabled={busy} />
    {kit && fields.items?.length ? <p className="text-sm text-ink">{t`Your request will be for this kit, not for the items you selected.`}</p> : null}
    {events.isError || bookings.isError ? <LiveStatus className="text-sm text-muted">{t`Some choices are unavailable. You can still make an ordinary request.`}</LiveStatus> : null}
    {bookingsEnabled && bookings.data ? <PagePager page={bookingPage} setPage={next => { setValue(v => ({ ...v, bookingToken: null })); setBookingPage(next); }} count={bookings.data.count} next={bookings.data.next} disabled={busy} /> : null}
    {intent.error ? <p className="text-sm text-danger" role="alert">{intent.state === "uncertain" ? t`The request outcome may be unknown. Review your request history or retry the same request.` : t`Check your request and try again.`}</p> : null}
    {intent.state === "uncertain" ? <button type="button" className="desk-button w-fit" disabled={!retryAllowed} onClick={() => void finish(intent.retry())}>{t`Retry the same request`}</button> : null}
  </section>;
}
