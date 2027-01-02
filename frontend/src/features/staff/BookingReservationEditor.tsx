import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { knownZone, wallTimeToIso } from "../../lib/format";
import { StaffListContext } from "./StaffListContext";
import type { BookableSpace, Booking } from "./bookingsApi";
import { useEditBooking } from "./bookingToolsApi";
import { CustomFormFields } from "../forms/CustomFormFields";
import { customAnswerErrors, formQuestions, isWithheld, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import { StructuredApiError } from "../../lib/api";
import { placeFieldErrors } from "../../lib/api/errors";
import { bookingEditBlockedReason, bookingEditRefusalText } from "./bookingEditCopy";
import { ErrorText } from "../../components/ui";
import { changedConfirmation, StaffPriceConfirmation } from "./StaffPriceConfirmation";
import type { StaffBookingQuote } from "./staffBookingApi";
import { useUnsavedWork } from "../../lib/unsavedWork";

const isBlank = (value: unknown): boolean => value === undefined || value === null || value === ""
  || typeof value === "object" && Object.values(value).every(isBlank);

export function canMoveBooking(booking: Booking, cutoffHours = 0, now = Date.now()) {
  return canEditBooking(booking)
    && new Date(booking.starts_at).getTime() - cutoffHours * 3600000 > now;
}

function canEditBooking(booking: Booking) {
  return ["pending", "confirmed"].includes(booking.status) && !booking.arrived_at;
}

export function BookingReservationEditor({ space, booking }: { space: BookableSpace; booking: Booking }) {
  const [open, setOpen] = useState<"details" | "time" | null>(null);
  const [note, setNote] = useState(booking.note);
  const questionIds = new Set(formQuestions(space.custom_form).map((question) => question.id));
  const rows = (booking.custom_answers?.answers ?? []).filter((answer) => questionIds.has(answer.id));
  const initialAnswers = Object.fromEntries(
    rows.filter((answer) => !isWithheld(answer)).map((answer) => [answer.id, answer.value]),
  ) as CustomAnswers;
  const [draftAnswers, setAnswers] = useState<CustomAnswers>(initialAnswers);
  // Compare and submit only current questions, retaining drafts for questions still shown.
  // A private answer is stored but not sent to this screen: it stays unless a new one is entered (decision 2329).
  const stored = rows.filter((answer) => isWithheld(answer) && isBlank(draftAnswers[answer.id])).map((answer) => answer.id);
  const answers: CustomAnswers = Object.fromEntries(Object.entries(draftAnswers).filter(([id]) => questionIds.has(id) && !stored.includes(id)));
  const answersChanged = JSON.stringify(answers) !== JSON.stringify(initialAnswers);
  const noteChanged = note !== booking.note;
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  useUnsavedWork(open === "details" ? noteChanged || answersChanged : open === "time" && Boolean(start || end));
  // The new time is typed on the space's clock, whatever the browser's zone (decision 2306).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [errors, setErrors] = useState<Record<string, string>>({});
  // 221(d)/226(d): a move that changes the plan term or needs more included hours answers 409 `price_changed`;
  // the fresh preview is shown and the digest goes back as `price_confirmation` on the next save.
  const [confirmation, setConfirmation] = useState<StaffBookingQuote | null>(null);
  const edit = useEditBooking(space.makerspace_id, space.id, booking.id);
  const changeMode = (mode: "details" | "time") => { setOpen(mode); setErrors({}); setConfirmation(null); edit.reset(); };
  const blocked = bookingEditBlockedReason(booking);
  // UI-EDIT-A: a booking that can no longer change says why instead of silently losing its edit buttons.
  if (!canEditBooking(booking)) return blocked ? <p className="text-sm text-muted">{blocked}</p> : null;
  const movable = canMoveBooking(booking, space.cancellation_cutoff_hours);
  const placed = placeFieldErrors(edit.error, open === "time" ? ["starts_at", "ends_at"] : ["custom_answers"]);
  return <div className="grid gap-3">
    <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" onClick={() => changeMode("details")}>{t`Edit note and answers`}</button>
      {movable ? <button className="desk-button" type="button" onClick={() => changeMode("time")}>{t`Edit booking time`}</button> : null}</div>
    {!movable ? <p className="text-xs text-muted">{t`The time can no longer be moved: it is within ${ph({ cancellationCutoffHours: space.cancellation_cutoff_hours ?? 0 })} hours of the start, or the booking has begun.`}</p> : null}
    {open ? <form noValidate={open === "details"} aria-label={open === "details" ? t`Edit reservation details` : t`Edit reservation time`} className="grid gap-4 rounded-xl border border-line bg-surface p-4" onSubmit={(event) => {
      event.preventDefault();
      if (open === "details") {
        const nextErrors = answersChanged ? validateCustomAnswers(space.custom_form, answers) : {};
        for (const id of stored) delete nextErrors[id];
        setErrors(nextErrors);
        if (Object.keys(nextErrors).length) return;
        if (!noteChanged && !answersChanged) return;
        edit.mutate({ kind: "details", ...(noteChanged ? { note } : {}), ...(answersChanged ? { custom_answers: answers } : {}) }, { onSuccess: () => setOpen(null) });
      } else {
        edit.mutate({
          kind: "time", starts_at: wallTimeToIso(start, spaceZone) ?? "", ends_at: wallTimeToIso(end, spaceZone) ?? "",
          ...(confirmation ? { price_confirmation: confirmation.price_confirmation } : {}),
        }, { onSuccess: () => { setConfirmation(null); setOpen(null); }, onError: (error) => setConfirmation(changedConfirmation(error)) });
      }
    }}>
      {open === "details" ? <><label className="grid gap-1 text-sm font-semibold text-ink">{t`Reservation note`}<textarea className="desk-input w-full min-w-0 font-normal" maxLength={5000} value={note} disabled={edit.isPending} onChange={(event) => setNote(event.target.value)} /></label>
        <CustomFormFields schema={space.custom_form} answers={answers} stored={stored} onChange={setAnswers} disabled={edit.isPending} errors={{ ...errors, ...customAnswerErrors(edit.error instanceof StructuredApiError ? edit.error.body.custom_answers : undefined) }} /></> : <>
        <p className="text-xs text-muted">{t({ id: "staff.bookings.moveRules", message: "Current rules and both cancellation cutoffs apply. Status stays the same. A changed price needs your confirmation. A paid charge is not changed: refund the difference in Money; to collect more, cancel this booking and book the new time." })}</p>
        <div className="grid gap-4 sm:grid-cols-2"><label className="grid gap-1 text-sm font-semibold text-ink">{spaceZone ? t`New start (space time, ${ph({ spaceZone })})` : t`New start (your local time)`}<input className="desk-input w-full min-w-0 font-normal" type="datetime-local" required disabled={edit.isPending} value={start} onChange={(event) => { setStart(event.target.value); setConfirmation(null); }} aria-invalid={placed.on("starts_at") ? true : undefined} />{placed.on("starts_at") ? <span className="text-xs font-normal text-danger">{placed.on("starts_at")}</span> : null}</label>
        <label className="grid gap-1 text-sm font-semibold text-ink">{spaceZone ? t`New end (space time, ${ph({ spaceZone })})` : t`New end (your local time)`}<input className="desk-input w-full min-w-0 font-normal" type="datetime-local" required min={start} disabled={edit.isPending} value={end} onChange={(event) => { setEnd(event.target.value); setConfirmation(null); }} aria-invalid={placed.on("ends_at") ? true : undefined} />{placed.on("ends_at") ? <span className="text-xs font-normal text-danger">{placed.on("ends_at")}</span> : null}</label></div>
      </>}
      {open === "time" && confirmation ? <StaffPriceConfirmation confirmation={confirmation} approval={false} machine={space.kind === "machine"} /> : null}
      {edit.error ? <ErrorText message={confirmation ? t`The price changed with this move. Review it, then confirm to save the new time.` : bookingEditRefusalText(edit.error, placed.general)} /> : null}
      <div className="flex flex-wrap justify-end gap-2"><button type="button" className="desk-button" disabled={edit.isPending} onClick={() => setOpen(null)}>{t`Keep current booking`}</button><button className="desk-button-primary" disabled={edit.isPending || (open === "details" && !noteChanged && !answersChanged)}>{edit.isPending ? t`Saving...`   : open === "details" ? t`Save reservation details` : confirmation ? t`Confirm price and save time` : t`Save booking time`}</button></div>
    </form> : null}
  </div>;
}
