import { ph, t } from "@lingui/core/macro";
import { Modal } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { formatDateTime, wallTimeToIso } from "../../lib/format";
import type { MemberBooking } from "./MyBookings";
import { AvailabilityCalendar } from "./AvailabilityCalendar";
import { bookingRefusalText } from "./bookingRefusals";
import { changedConfirmation, StaffPriceConfirmation } from "../staff/StaffPriceConfirmation";
import type { StaffBookingQuote } from "../staff/staffBookingApi";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** 2186: a 409 `price_changed` without a price to confirm: the booking is paid or being paid. */
function priceText(error: unknown, canConfirm: boolean) {
  if (!(error instanceof StructuredApiError) || error.code !== "price_changed") return undefined;
  return canConfirm
    ? t({ id: "bookings.reschedule.priceReview", message: "The new time changes the price. Review it, then confirm to save the new time." })
    : t({ id: "bookings.reschedule.priceAskStaff", message: "The new time changes the price, and this booking is already paid or being paid. Ask the staff to move it for you." });
}

/** A slot conflict is a typed 409; it tells the member to pick another time, not to retry the same one. */
function overlapText(error: unknown) {
  return error instanceof StructuredApiError && error.status === 409 && error.code === "booking_conflict"
    ? t`That time overlaps another booking. Choose a different time.` : undefined;
}

export function BookingReschedule({ booking, slug, onClose }: { booking: MemberBooking; slug: string; onClose: () => void }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  // The price preview a 409 carried; its digest goes back with the next save of the same times.
  const [confirmation, setConfirmation] = useState<StaffBookingQuote | null>(null);
  useUnsavedWork([start, end].some(Boolean)); // Also while a new price waits to be confirmed: nothing is saved yet.
  const client = useQueryClient();
  const zone = booking.timezone || undefined;
  const save = useMutation({ mutationFn: () => memberRequest<MemberBooking>(`/public/${encodeURIComponent(slug)}/my-bookings/${booking.public_token}/reschedule/`, {
    // UIUX-AUDIT-1.0.0 (UX-A, decision 627): the new time is read on the space's clock, as My bookings lists it.
    method: "POST", body: JSON.stringify({ starts_at: wallTimeToIso(start, zone), ends_at: wallTimeToIso(end, zone),
      ...(confirmation ? { price_confirmation: confirmation.price_confirmation } : {}) }),
  }), onError: (error) => setConfirmation(changedConfirmation(error)), onSuccess: async () => {
    await Promise.all([client.invalidateQueries({ queryKey: ["member", slug] }), client.invalidateQueries({ queryKey: ["public-space-availability"] })]);
    onClose();
  } });
  return <Modal open title={t`Reschedule booking`} onClose={onClose}><form className="mt-3 grid gap-2 rounded-lg border border-line p-3" aria-label={t`Reschedule booking`} onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
    <p className="text-sm">{t({ id: "bookings.reschedule.intro", message: `Move ${ph({ spaceName: booking.space_name })}. If the new time changes the price, you confirm it first. The approval status stays the same.` })}</p>
    {booking.starts_at ? <p className="text-sm font-semibold">{t`Booked now: ${ph({ start: formatDateTime(booking.starts_at, { dateStyle: "medium", timeStyle: "short", timeZone: zone }) })} – ${ph({ end: formatDateTime(booking.ends_at, { dateStyle: "medium", timeStyle: "short", timeZone: zone }) })}`}</p> : null}
    <label className="grid gap-1 text-sm">{zone ? t`New start (${zone})` : t`New start (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required value={start} onChange={(event) => { setStart(event.target.value); setConfirmation(null); }} /></label>
    <label className="grid gap-1 text-sm">{zone ? t`New end (${zone})` : t`New end (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required min={start} value={end} onChange={(event) => { setEnd(event.target.value); setConfirmation(null); }} /></label>
    {booking.space_token ? <AvailabilityCalendar makerspaceSlug={slug} publicToken={booking.space_token} /> : null}
    {confirmation ? <StaffPriceConfirmation confirmation={confirmation} approval={booking.status === "pending"} machine={booking.machine_time} /> : null}
    {save.error ? <p role="alert" className="text-danger">{priceText(save.error, confirmation !== null) ?? eligibilityMessage(save.error) ?? bookingRefusalText(save.error) ?? overlapText(save.error) ?? t`Couldn't reschedule this booking. Try again.`}</p> : null}
    <div className="flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none"><button className="desk-button-primary" disabled={save.isPending}>{confirmation ? t({ id: "bookings.reschedule.confirmPrice", message: "Confirm price and save new time" }) : t`Save new time`}</button><button className="desk-button-ghost" type="button" disabled={save.isPending} onClick={onClose}>{t`Keep current time`}</button></div>
  </form></Modal>;
}
