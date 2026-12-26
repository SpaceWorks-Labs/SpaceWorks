import { formatZonedDateTime, knownZone } from "../../lib/format";
import { formInstant, formTime, formWall } from "../events/clockChange";
import { StaffListContext } from "./StaffListContext";
import { EventTimeZone } from "../events/EventTimeInput";
import { ph, t } from "@lingui/core/macro";
import { useContext, useRef, useState, type FormEvent } from "react";

import { StructuredApiError } from "../../lib/api";
import { CustomFormFields } from "../forms/CustomFormFields";
import { customAnswerErrors, hasQuestions, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import type { BookableSpace } from "./bookingsApi";
import { previewStaffBookingPrice, useBookingEligibleMembers, useStaffCreateBooking, type BookingEligibleMember, type StaffBookingQuote } from "./staffBookingApi";
import { changedConfirmation, StaffPriceConfirmation } from "./StaffPriceConfirmation";
import { StaffBookingReadiness } from "./BookingReadiness";
import { StaffBookingAvailability } from "./StaffBookingAvailability";
import { NumberInput } from "../../components/ui/NumberInput";
import { ActionControl } from "../../components/ui";
import { AsyncSearchPicker } from "./AsyncSearchPicker";
import { bookingStatusLabel } from "../bookings/bookingStatusLabel";
import { StaffBookingEventPicker } from "../machine-event-use/StaffBookingEventPicker";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { anyFilled, useUnsavedWork } from "../../lib/unsavedWork";

export function StaffBookingForm({ makerspaceId, space, recurringEnabled = false, onSingleCreated, initialWindow }: {
  makerspaceId: number; space: BookableSpace; recurringEnabled?: boolean;
  onSingleCreated?: (bookingId: number) => void;
  /** Prefill (e.g. an event's start/end); staff may still change it. */
  initialWindow?: { starts_at: string; ends_at: string } | null;
}) {
  const [repeat, setRepeat] = useState(false);
  const [count, setCount] = useState(8);
  const [intervalWeeks, setIntervalWeeks] = useState(1);
  const [member, setMember] = useState<BookingEligibleMember | null>(null);
  const memberId = member ? String(member.member_id) : "";
  const [term, setTerm] = useState("");
  const [created, setCreated] = useState(0);
  // Decision 223 (h): a house booking has no member booker, is never priced and is confirmed at once.
  const [house, setHouse] = useState(false);
  // Opened from an event, the window is typed on the event's clock; from Bookings, on the space's (decision 2306).
  const eventZone = useContext(EventTimeZone);
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const zone = eventZone ?? spaceZone;
  // An event's second 02:30 on the autumn night stays the second until someone types over it (space-clock-r3 F5).
  const [start, setStart] = useState(() => formTime(initialWindow?.starts_at, zone));
  const [end, setEnd] = useState(() => formTime(initialWindow?.ends_at, zone));
  const [prefill] = useState({ start, end });
  const startsAt = formInstant(start, zone) ?? "";
  const endsAt = formInstant(end, zone) ?? "";
  const [note, setNote] = useState("");
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [eventId, setEventId] = useState("");
  // Decision 216: a single booking charges only a price staff reviewed. The server
  // re-verifies the digest under the booking lock; any input change needs a fresh review.
  const [confirmation, setConfirmation] = useState<StaffBookingQuote | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const ticket = useRef(0);
  // The times come filled in from an event; an emptied box is what a finished booking leaves behind.
  useUnsavedWork(Boolean(memberId || note || eventId || (start && start !== prefill.start) || (end && end !== prefill.end)) || anyFilled(answers));
  const single = house || !(repeat && recurringEnabled);
  const unconfirm = () => { ticket.current += 1; setConfirmation(null); setPreviewing(false); setPreviewError(""); };
  const members = useBookingEligibleMembers(space.id, term);
  const found = members.data?.results ?? [];
  const create = useStaffCreateBooking(makerspaceId, space.id);
  const slot = () => ({ member_id: Number(memberId), starts_at: startsAt, ends_at: endsAt });
  const review = async () => {
    const mine = ++ticket.current;
    setPreviewing(true); setPreviewError("");
    try {
      const result = await previewStaffBookingPrice(space.id, slot());
      if (mine === ticket.current) setConfirmation(result);
    } catch (error) {
      if (mine === ticket.current) setPreviewError(error instanceof Error ? error.message : t`The room price is unavailable.`);
    } finally {
      if (mine === ticket.current) setPreviewing(false);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const nextErrors = validateCustomAnswers(space.custom_form, answers);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    if (single && !house && !confirmation) { void review(); return; }
    const { member_id, ...window } = slot();
    create.mutate({
      ...(single ? {} : { count, interval_weeks: intervalWeeks }),
      ...window, note, ...(house ? { house: true } : { member_id }),
      ...(single && eventId ? { event_id: Number(eventId) } : {}),
      ...(single && !house && confirmation ? { price_confirmation: confirmation.price_confirmation } : {}),
      ...(hasQuestions(space.custom_form) ? { custom_answers: answers } : {}),
    }, { onError: error => setConfirmation(changedConfirmation(error)), onSuccess: result => {
      setCreated(value => value + 1); setMember(null); setHouse(false); setAnswers({}); setNote(""); setConfirmation(null);
      // The room now holds this booking: the same times would be reported as a clash with itself (screens-01b-r2 F5).
      setStart(""); setEnd(""); setEventId("");
      if ("id" in result && Number.isSafeInteger(result.id) && result.id > 0 && result.space_id === space.id) {
        onSingleCreated?.(result.id);
      }
    } });
  };
  return (
    <form className="mb-4 grid gap-3 rounded-lg border border-line p-3" onSubmit={submit}>
      <h4 className="title-section">{house ? t`House booking` : t`Book for a member`}</h4>
      <p className="text-xs text-muted">{house ? t`For the space's own use, such as an event it runs. No member, no charge and no plan hours; confirmed straight away.` : t`Active membership and current waiver are required. Members can book ahead.`}</p>
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={create.isPending}>
        <label className="flex min-h-11 items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={house} onChange={(event) => { setHouse(event.target.checked); setMember(null); unconfirm(); }} />{t`House booking (no member, no charge)`}</label>
        {house ? null : <div className="sm:col-span-2"><AsyncSearchPicker label={t`Member`} placeholder={t`Type a name, email or member number`}
          helper={(members.data?.count ?? 0) > found.length ? t`Showing the first ${ph({ rowsCount: found.length })}. Type to narrow the list.` : undefined}
          selected={member ? [{ id: member.member_id, label: member.display_name }] : []}
          options={found.map(row => ({ id: row.member_id, label: row.display_name }))}
          loading={members.isLoading} emptyText={t`No active member matches.`} disabled={create.isPending} onSearch={setTerm}
          onChange={next => {
            const id = next.at(-1)?.id;
            setMember(id === undefined ? null : found.find(row => row.member_id === id) ?? null);
            setAnswers({}); setErrors({}); unconfirm();
          }} /></div>}
        <label className="grid gap-1 text-sm">{eventZone ? t`Starts (event time, ${ph({ eventZone })})` : spaceZone ? t`Starts (space time, ${ph({ spaceZone })})` : t`Starts (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required value={formWall(start, zone)} onChange={(event) => { setStart(event.target.value); unconfirm(); }} /></label>
        <label className="grid gap-1 text-sm">{eventZone ? t`Ends (event time, ${ph({ eventZone })})` : spaceZone ? t`Ends (space time, ${ph({ spaceZone })})` : t`Ends (your local time)`}<input className="desk-input w-full min-w-0" type="datetime-local" required value={formWall(end, zone)} onChange={(event) => { setEnd(event.target.value); unconfirm(); }} /></label>
        {recurringEnabled && !house ? <div className="grid gap-2 sm:col-span-2"><label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={repeat} onChange={(event) => { setRepeat(event.target.checked); unconfirm(); }} />{t`Repeat weekly in makerspace local time`}</label>{repeat ? <><label className="grid gap-1 text-sm">{t`Occurrences`}<NumberInput min={2} max={52} value={count} onChange={setCount} /></label><label className="grid gap-1 text-sm">{t`Weeks between bookings`}<NumberInput min={1} max={12} value={intervalWeeks} onChange={setIntervalWeeks} /></label><p className="text-xs text-muted">{t`Each occurrence is booked and charged separately. The result lists every conflict.`}</p></> : null}</div> : null}
        {single && space.kind === "machine" ? <StaffBookingEventPicker makerspaceId={makerspaceId} value={eventId} onChange={setEventId} disabled={create.isPending} /> : null}
        <label className="grid gap-1 text-sm sm:col-span-2">{t`Staff note`}<textarea className="desk-input" maxLength={5000} value={note} onChange={(event) => setNote(event.target.value)} /></label>
      </fieldset>
      <CustomFormFields schema={space.custom_form} answers={answers} onChange={setAnswers} disabled={create.isPending} errors={{ ...errors, ...customAnswerErrors(create.error instanceof StructuredApiError ? create.error.body.custom_answers : undefined) }} />
      <StaffBookingAvailability spaceId={space.id} start={startsAt} end={endsAt} refresh={created} />
      <StaffBookingReadiness spaceId={space.id} memberId={house ? "" : memberId} start={startsAt} end={endsAt} />
      {single && confirmation ? <StaffPriceConfirmation confirmation={confirmation} approval={space.approval_mode === "approve"} /> : null}
      {members.error || create.error || previewError ? <p className="text-sm text-danger" role="alert">{previewError || (create.error ?? members.error)?.message}</p> : null}
      {/* The form scrolls inside its dialog; keep the submit pinned to the dialog's bottom edge. */}
      <div className="sticky bottom-0 z-10 bg-panel py-2"><ActionControl submit primary className="w-full sm:w-fit" action={{
        label: house ? t`Create house booking` : single && !confirmation ? t`Review price` : single ? t`Confirm price and create booking` : t`Create booking`,
        disabled: !memberId && !house, disabledReason: t`Choose a member first.`,
        pending: create.isPending || previewing, pendingLabel: create.isPending ? t`Booking…` : t`Checking price…` }} /></div>
      {create.data && "occurrences" in create.data ? <ul className="grid gap-2 text-sm" aria-label={t`Recurring booking results`}>{create.data.occurrences.map((row) => <li key={row.occurrence}>{row.occurrence}: {formatZonedDateTime(row.starts_at, zone)} — {row.booking_id ? bookingStatusLabel(row.status) : t`Conflict: ${ph({ detail: row.detail })}`}</li>)}</ul> : create.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Booking created.`}</LiveStatus> : null}
    </form>
  );
}
