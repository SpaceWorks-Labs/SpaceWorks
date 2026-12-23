import { ph, t } from "@lingui/core/macro";
import { EventStaffTicketPicker } from "./EventStaffTicketPicker";
import { useState } from "react";

import { CustomFormFields } from "../forms/CustomFormFields";
import {
  customAnswerErrors,
  validateCustomAnswers,
  type CustomAnswers,
} from "../forms/customFormTypes";
import { StructuredApiError } from "../../lib/api";
import { useEventEligibleMembers, useRegisterMemberForEvent, type EventEligibleMember, type StaffEvent } from "./eventsApi";
import { BoxArt } from "../../components/BoxSpinner";
import { AsyncSearchPicker } from "./AsyncSearchPicker";
import { LiveStatus } from "../../components/ui/LiveStatus";

/**
 * Register a member for an event from the roster — the desk counterpart to public
 * self-registration.
 *
 * Only members of this makerspace appear, and only ones not already registered: a
 * picker entry whose every use returns "already registered" is an error the interface
 * should not have offered. The roster is searched on the server (name, e-mail or member
 * number) and paged, so a large space never loads every member into the door's phone
 * (decision 2143); the account-ID box stays as the fallback for a walk-in made at the desk.
 *
 * The phone and email fields appear only after the server asks for one. A registration
 * needs both a contact number and an address, and a staff-created walk-in may carry
 * neither, so rather than demanding them every time, the form asks exactly when one
 * turns out to be missing. Without these the backend's fallbacks would be unreachable
 * from the console, which is the same as not having them: the members this program made
 * registrable are precisely the ones whose accounts are empty.
 */
export function EventRegisterMember({
  makerspaceId,
  eventId,
  visible = true,
  customForm,
  disabled,
  audience = "members", ticketsEnabled = false, promosEnabled = false, currency,
}: {
  makerspaceId: number;
  eventId: number;
  visible?: boolean;
  customForm: StaffEvent["custom_form"];
  disabled: boolean;
  audience?: "members" | "accounts" | "invite" | "participating_organizations"; ticketsEnabled?: boolean; promosEnabled?: boolean;
  /** The event's currency, so the ticket picker shows formatted prices. */
  currency?: string;
}) {
  const [promoCode, setPromoCode] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [ticketId, setTicketId] = useState("");
  const [memberId, setMemberId] = useState("");
  const [phone, setPhone] = useState("");
  const [needsPhone, setNeedsPhone] = useState(false);
  const [email, setEmail] = useState("");
  const [needsEmail, setNeedsEmail] = useState(false);
  // Without this the console could never register anyone for an event whose form has a
  // required question: the backend validates answers on this path exactly as it does for
  // public self-registration, so a form with no way to answer it is a permanent 400.
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [answerErrors, setAnswerErrors] = useState<Record<string, string>>({});
  const [term, setTerm] = useState("");
  const [picked, setPicked] = useState<EventEligibleMember | null>(null);
  const members = useEventEligibleMembers(eventId, term, !disabled && audience === "members");
  const rows = members.data?.results ?? [];
  const register = useRegisterMemberForEvent(makerspaceId, eventId);
  const [registered, setRegistered] = useState("");
  const selectAccount = (value: string) => {
    setMemberId(value);
    setPhone(""); setNeedsPhone(false);
    setEmail(""); setNeedsEmail(false);
    setTicketId(""); setInviteCode(""); setPromoCode("");
    // screens-01a F8: answers can be about someone's health or access needs, so they never pass to another person.
    setAnswers({}); setAnswerErrors({});
    setRegistered(""); register.reset();
  };

  if (disabled || !visible) return null;

  const serverAnswerErrors = customAnswerErrors(
    register.error instanceof StructuredApiError
      ? register.error.body.custom_answers
      : undefined,
  );
  const submit = () => {
    // Validated here as well as on the server, so a missing required answer is shown
    // beside the question rather than returned as a whole-form 400.
    const nextErrors = validateCustomAnswers(customForm ?? [], answers);
    setAnswerErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    register.mutate(
      {
        member_id: Number(memberId),
        ...(inviteCode ? { invite_code: inviteCode } : {}),
        ...(promoCode ? { promo_code: promoCode } : {}),
        ...(ticketId ? { ticket_type_id: Number(ticketId) } : {}),
        ...(phone.trim() ? { phone: phone.trim() } : {}),
        ...(email.trim() ? { email: email.trim() } : {}),
        ...(customForm?.length ? { custom_answers: answers } : {}),
      },
      {
        onSuccess: () => {
          setRegistered(picked?.display_name || t`Account #${ph({ memberId })}`);
          setMemberId(""); setPicked(null); setTicketId(""); setInviteCode(""); setPromoCode("");
          setPhone("");
          setNeedsPhone(false);
          setEmail("");
          setNeedsEmail(false);
          setAnswers({});
          setAnswerErrors({});
        },
        onError: (error) => {
          // Read the FIELD-KEYED body, never the message. `StructuredApiError` builds
          // its message from `Object.values(body)` alone, so a DRF field error arrives
          // as the bare string "This field cannot be blank." — it contains neither
          // "phone" nor "email", and matching on it never fires. That is why the phone
          // prompt this mirrors had never once appeared.
          //
          // A record missing both fields is refused on one of them at a time, so these
          // accumulate rather than replace each other — clearing the phone prompt when
          // the next attempt fails on email would hide the answer just given.
          if (!(error instanceof StructuredApiError)) return;
          if (error.body.phone) setNeedsPhone(true);
          if (error.body.email) setNeedsEmail(true);
        },
      },
    );
  };

  return (
    <div className="mt-3 rounded-lg border border-line bg-surface p-3">
      {audience === "members" ? null : <label className="block text-sm font-semibold text-ink" htmlFor="event-register-member">
        {t`Register an account`}
      </label>}
      <div className={audience === "members" ? "grid min-w-0 gap-3" : "mt-1 flex flex-col gap-2 sm:flex-row"}>
        {audience === "members" ? <>
          <AsyncSearchPicker label={t`Register a member`} placeholder={t`Type a name, email or member number`}
            helper={(members.data?.count ?? 0) > rows.length ? t`Showing the first ${ph({ rowsCount: rows.length })}. Type to narrow the list.` : undefined}
            selected={picked ? [{ id: picked.member_id, label: picked.display_name }] : []}
            options={rows.map((row) => ({ id: row.member_id, label: row.display_name }))}
            loading={members.isLoading} error={members.error instanceof Error ? members.error.message : null}
            emptyText={t`No unregistered member matches.`} disabled={register.isPending} onSearch={setTerm}
            onChange={(next) => {
              const id = next.length ? next[next.length - 1].id : null;
              const row = id === null ? null : rows.find((entry) => entry.member_id === id) ?? null;
              setPicked(row);
              selectAccount(row ? String(row.member_id) : "");
            }} />
          <label className="grid gap-1 text-sm text-muted" htmlFor="event-register-member">
            {t`Or account ID (a walk-in created at the desk)`}
            <input id="event-register-member" className="desk-input" type="number" min="1" inputMode="numeric"
              value={picked ? "" : memberId} disabled={register.isPending}
              onChange={(e) => { setPicked(null); selectAccount(e.target.value); }} />
          </label>
        </> : <input id="event-register-member" className="desk-input" aria-label={t`Account ID (including a staff-created walk-in)`} type="number" min="1" value={memberId} disabled={register.isPending} onChange={(e) => selectAccount(e.target.value)} />}
        <button
          className="desk-button-primary shrink-0 justify-self-start"
          type="button"
          disabled={!memberId || register.isPending}
          onClick={submit}
        >
          {register.isPending ? <><BoxArt size={16} mono />{t`Registering…`}</> : t`Register`}
        </button>
      </div>
      {audience === "invite" ? <label className="grid gap-1 text-sm">{t`Invitation code`}<input className="desk-input" maxLength={128} value={inviteCode} onChange={(e) => setInviteCode(e.target.value)} /></label> : null}
      {promosEnabled ? <label className="grid gap-1 text-sm">{t`Promo code (optional)`}<input className="desk-input" maxLength={128} value={promoCode} onChange={(e) => setPromoCode(e.target.value)} /></label> : null}
      {ticketsEnabled ? <EventStaffTicketPicker eventId={eventId} value={ticketId} onChange={setTicketId} currency={currency} /> : null}
      {customForm?.length ? (
        <div className="mt-3">
          <CustomFormFields
            schema={customForm}
            answers={answers}
            onChange={setAnswers}
            errors={{ ...answerErrors, ...serverAnswerErrors }}
            disabled={register.isPending}
          />
        </div>
      ) : null}
      {needsPhone ? (
        <div className="mt-2">
          <label className="block text-sm font-semibold text-ink" htmlFor="event-register-phone">
            {t`Contact number`}</label>
          <input
            id="event-register-phone"
            type="tel"
            autoComplete="tel"
            className="desk-input mt-1 w-full"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
          />
          <p className="mt-1 text-xs text-muted">
            {t`This member's account has no number on file.`}</p>
        </div>
      ) : null}
      {needsEmail ? (
        <div className="mt-2">
          <label className="block text-sm font-semibold text-ink" htmlFor="event-register-email">
            {t`Contact email`}</label>
          <input
            id="event-register-email"
            type="email"
            className="desk-input mt-1 w-full"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <p className="mt-1 text-xs text-muted">
            {t`This member's account has no address on file.`}</p>
        </div>
      ) : null}
      {registered ? <LiveStatus className="mt-2 text-sm text-success-ink">{t`${ph({ name: registered })} is registered.`}</LiveStatus> : null}
      {register.error ? (
        <p className="mt-2 text-sm text-danger" role="alert">
          {register.error instanceof Error ? register.error.message : t`Could not register.`}
        </p>
      ) : null}
      {audience === "members" && members.data && !members.data.count && !term ? (
        <p className="mt-2 text-sm text-muted">{t`Every member is already registered.`}</p>
      ) : null}
    </div>
  );
}
