import { QueryErrors } from "../../components/ui/QueryErrors";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { ErrorText, Field, ListRow, Modal, StatusBadge } from "../../components/ui";
import { useEffect, useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EventConsentRepairForm } from "../events/EventConsentRepairForm";
import { EventTicketPicker } from "../events/EventTicketPicker";
import { EventPrice } from "../events/EventPrice";
import type { EventTicket } from "../events/eventTicketTypes";
import type { CollaborativeEvent } from "../../generated/api";
import { hasQuestions, type VersionedCustomFormSchema } from "../forms/customFormTypes";
import { useEventForm } from "../forms/useEventForm";
import { staffRequest } from "../../lib/api";
import { registrationStatusLabel } from "./registrationLabels";
import { alreadyRegisteredText } from "../inventory/registrationRefusal";
import { LiveStatus } from "../../components/ui/LiveStatus";

const EVENT_TONES = ["border-accent", "border-brand", "border-success", "border-warn"] as const;
type CollaborativeEventWithPolicy = CollaborativeEvent & {
  registration_audience?: "members" | "accounts" | "invite" | "participating_organizations";
  ticket_types?: EventTicket[]; ticket_selection_required?: boolean; promo_codes_enabled?: boolean;
  payment_amount?: string; currency?: string;
  registration_requires_approval: boolean;
  effective_registration_cutoff_at: string | null;
  registration_open: boolean;
  my_registration_status?: string | null;
  series: { public_token: string; title: string } | null;
  /** The host event's own zone (hand-typed until the client is regenerated). */
  timezone_name?: string;
};

/** When registration closes or closed, on the event's own clock. Silent when that time does not explain the state: seats
 *  still being filled after it, or an event closed for another reason (screens-01a-r5 L1). */
function closingLine(event: CollaborativeEventWithPolicy) {
  const cutoff = event.effective_registration_cutoff_at;
  if (!cutoff || (new Date(cutoff).getTime() > Date.now()) !== event.registration_open) return null;
  const effectiveRegistrationCutoffAt = formatEventDateTime(cutoff, event.timezone_name || undefined);
  return event.registration_open ? t`Registration closes at ${effectiveRegistrationCutoffAt}` : t`Closed at ${effectiveRegistrationCutoffAt}`;
}

/** Events hosted by makerspaces that have accepted a collaboration with this one.
 *
 * Discovery has its own member-scoped endpoint rather than widening the public event list:
 * that list is `AllowAny` and shared with public registration, so relaxing its `is_public`
 * filter would publish a members-only event to the world. Renders nothing when there is
 * nothing to show, so a space with no partners sees no new section.
 */
export function PartnerEvents({
  makerspaceId,
  slug, onAvailable, visible = true,
}: {
  makerspaceId: number;
  slug: string; onAvailable?: (available: boolean) => void; visible?: boolean;
}) {
  const queryClient = useQueryClient();
  const ticketErrorId = useId();
  const events = useQuery({
    queryKey: ["member", slug, "partner-events"],
    queryFn: () => staffRequest<CollaborativeEventWithPolicy[]>(
      `/member/makerspaces/${makerspaceId}/collaborative-events/`,
    ),
    enabled: makerspaceId >= 0,
    retry: false,
  });
  const [openId, setOpenId] = useState<number | null>(null);
  useEffect(() => { if (!visible) setOpenId(null); }, [visible]);
  const [repairedConsent, setRepairedConsent] = useState<string[]>([]);
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [needsPhone, setNeedsPhone] = useState(false);
  const [needsEmail, setNeedsEmail] = useState(false);
  const [ticketId, setTicketId] = useState<number | null>(null);
  const [inviteCode, setInviteCode] = useState("");
  const [promoCode, setPromoCode] = useState("");
  // The accepted waiver's identity, not a bare boolean. A refetch can replace
  // `event.host_waiver` while this form is open, and a lingering `true` would submit
  // acceptance of terms the member never read.
  const [acceptedWaiver, setAcceptedWaiver] = useState<{ id: number; version: string } | null>(null);
  const register = useMutation({
    // `body` is built once per press, so Try again resends the same request under the same operation id.
    mutationFn: ({ eventId, body }: { eventId: number; body: Record<string, unknown> }) =>
      staffRequest<{ status: string; already_registered?: boolean }>(
        `/member/makerspaces/${makerspaceId}/collaborative-events/${eventId}/register/`,
        {
          method: "POST",
          body: JSON.stringify(body),
        },
      ),
    onSuccess: async () => { await Promise.all([
      // The activity payload carries the new registration and its check-in QR token, so it
      // has to be refetched or the member sees no code for the event they just joined.
      queryClient.invalidateQueries({ queryKey: ["member", slug, "activity"] }),
      queryClient.invalidateQueries({ queryKey: ["member", slug, "partner-events"] }),
      queryClient.invalidateQueries({ queryKey: ["member", slug, "payments"] }),
    ]); setOpenId(null); form.reset(); setAcceptedWaiver(null); },
    onError: (error, variables) => {
      if (error instanceof StructuredApiError) {
        if (error.body.phone) setNeedsPhone(true);
        if (error.body.email) setNeedsEmail(true);
        if (error.body.phone || error.body.email) setOpenId(variables.eventId);
      }
      // A rejection is usually the host having published new terms since this list loaded.
      // Without refetching, the component would keep showing and resubmitting the
      // superseded version on every retry until the user reloaded the page.
      queryClient.invalidateQueries({ queryKey: ["member", slug, "partner-events"] });
      if (!isRetryable(error)) setAcceptedWaiver(null);
    },
  });

  const registrationBody = register.error instanceof StructuredApiError ? register.error.body : null;
  // An open sheet's questions, in whichever form version the host uses.
  const openForm = (events.data?.find(event => event.id === openId)?.custom_form ?? null) as VersionedCustomFormSchema;
  const form = useEventForm(openForm, { error: register.error });
  const answersRefused = Boolean(registrationBody?.custom_answers || (form.versioned && registrationBody?.fields));
  const registrationFields = placeFieldErrors(register.error, [
    "phone", "email", "invite_code", "promo_code", "ticket_type_id", ...(answersRefused ? ["custom_answers", "fields"] : []),
  ], eligibilityMessage(register.error) ?? "");
  const retryRegistration = register.error && isRetryable(register.error)
    && !(register.error instanceof StructuredApiError && register.error.status === 429);
  const rows = events.error ? [] : events.data ?? [];
  const available = rows.length > 0;
  useEffect(() => { onAvailable?.(available); }, [available, onAvailable]);
  const groups = rows.reduce<Array<{
    key: string; title: string | null; events: CollaborativeEventWithPolicy[];
  }>>((result, event) => {
    const key = event.series?.public_token ?? `event-${event.id}`;
    const group = result.find((candidate) => candidate.key === key);
    if (group) group.events.push(event);
    else result.push({ key, title: event.series?.title ?? null, events: [event] });
    return result;
  }, []);
  if (events.error && isRetryable(events.error)) return <QueryErrors queries={[events]} />;
  if (!visible || !rows.length) return null;

  return (
    <section className="desk-panel p-5" aria-labelledby="partner-events-title">
      <h2 id="partner-events-title" className="title-panel">
        {t`Events at partner makerspaces`}</h2>
      <p className="mt-1 text-sm text-muted">
        {t`Your makerspace collaborates with these hosts, so you can register even when the event is not listed publicly.`}</p>
      <div className="mt-3 space-y-5 text-sm">
        {groups.map((group) => <section key={group.key} aria-label={group.title ?? undefined}>
          {group.title ? <div className="mb-2"><p className="eyebrow text-brand-ink">{t`Recurring series`}</p><h3 className="title-section">{group.title}</h3></div> : null}
          <ul className="space-y-3">{group.events.map((event) => {
          // A host may attach a custom form, and the backend validates required answers.
          // Without rendering those fields the button would post `{}` and such an event
          // would simply be unregisterable through this surface.
          const needsAnswers = hasQuestions(event.custom_form as VersionedCustomFormSchema);
          // The HOST's waiver, not this member's own space's. They are walking into
          // somebody else's premises, and there is no membership at the host to carry the
          // acceptance, so it is recorded on the registration instead.
          // Host-owned rows carry a waiver too, but the caller's own membership already
          // holds that acceptance and the POST path deliberately exempts them -- asking
          // again would be a second, meaningless agreement.
          const waiver = event.host_slug === slug ? null : event.host_waiver;
          const consentKey = `${event.id}:${event.host_waiver?.id}:${event.host_waiver?.version}`;
          const registrationStatus = event.my_registration_status === "cancelled" ? null : event.my_registration_status;
          const open = !registrationStatus && openId === event.id;
          const tickets = event.ticket_types ?? [];
          const mustExpand = needsAnswers || Boolean(waiver) || Boolean(event.ticket_selection_required) || tickets.length > 0 || event.registration_audience === "invite" || Boolean(event.promo_codes_enabled);
          const blocked = Boolean(waiver) && !(
            acceptedWaiver
            && acceptedWaiver.id === waiver?.id
            && acceptedWaiver.version === waiver?.version
          );
          const registrationButton = (
                <button
                  type="button"
                  className="desk-button-brand"
                  disabled={!event.registration_open || register.isPending || (open && (blocked || (tickets.length > 0 && ticketId === null) || (event.ticket_selection_required && !tickets.length)))}
                  onClick={() => {
                    register.reset();
                    if (mustExpand && !open) {
                      setPhone(""); setEmail(""); setNeedsPhone(false); setNeedsEmail(false);
                      setTicketId(null); setInviteCode(""); setPromoCode("");
                      form.reset();
                      setAcceptedWaiver(null);
                      setOpenId(event.id);
                      return;
                    }
                    if (open && !form.check()) return;
                    register.mutate({ eventId: event.id, body: form.body({
                      host_waiver_id: waiver?.id,
                      host_waiver_version: waiver?.version,
                      host_waiver_accepted: Boolean(waiver) && !blocked,
                      ticket_type_id: open && ticketId !== null ? ticketId : undefined,
                      invite_code: open && inviteCode ? inviteCode : undefined,
                      promo_code: open && promoCode ? promoCode : undefined,
                      phone: phone.trim() || undefined, email: email.trim() || undefined,
                    }) });
                  }}
                >
                  {!event.registration_open ? t`Registration closed` : mustExpand && !open ? (event.registration_requires_approval ? t`Apply…` : t`Register…`) : event.registration_requires_approval ? t`Apply` : t`Register`}
                </button>
          );
          const closing = closingLine(event);
          return (
            <li key={event.id} className={`border-l-2 ${EVENT_TONES[event.id % EVENT_TONES.length]} py-2 pl-3`}>
              <ListRow title={event.title} identity={{ kind: "date", date: event.starts_at, timeZone: event.timezone_name || undefined }} meta={<>{t`Hosted by ${ph({ hostName: event.host_name })}`}{closing ? <span className="mt-1 block">{closing}</span> : null}</>}
                right={registrationStatus ? <StatusBadge status={registrationStatus} label={registrationStatusLabel(registrationStatus)} /> : open ? undefined : registrationButton} />
              {open ? <Modal open title={t`Register for ${ph({ title: event.title })}`} onClose={() => { setOpenId(null); setAcceptedWaiver(null); }} footer={registrationButton}>
              <EventPrice amount={event.payment_amount ?? "0"} currency={event.currency ?? ""} tickets={tickets} ticketRequired={event.ticket_selection_required} />
              {open ? <div className="mt-3 grid gap-2">
                {needsPhone ? <Field label={t`Contact phone`} hint={t`The event needs a contact number because your account has none.`} error={registrationFields.on("phone")}>
                  <input className="desk-input" type="tel" required maxLength={64} autoComplete="tel" value={phone} disabled={register.isPending} onChange={e => setPhone(e.target.value)} />
                </Field> : null}
                {needsEmail ? <Field label={t`Contact email`} hint={t`The event needs a contact address because your account has none.`} error={registrationFields.on("email")}>
                  <input className="desk-input" type="email" required maxLength={254} autoComplete="email" value={email} disabled={register.isPending} onChange={e => setEmail(e.target.value)} />
                </Field> : null}
                <div role="group" aria-label={t`Tickets`} aria-describedby={registrationFields.on("ticket_type_id") ? ticketErrorId : undefined}>
                  <EventTicketPicker tickets={tickets} value={ticketId} onChange={setTicketId} currency={event.currency ?? ""} disabled={register.isPending} />
                  {registrationFields.on("ticket_type_id") ? <p id={ticketErrorId} className="text-sm text-danger">{registrationFields.on("ticket_type_id")}</p> : null}
                </div>
                {event.registration_audience === "invite" ? <Field label={t`Invitation code`} hint={t`Leave blank if your verified account email was invited.`} error={registrationFields.on("invite_code")}>
                  <input className="desk-input" autoCapitalize="characters" spellCheck={false} value={inviteCode} onChange={e => setInviteCode(e.target.value)} />
                </Field> : null}
                {event.promo_codes_enabled ? <Field label={t`Promo code (optional)`} error={registrationFields.on("promo_code")}>
                  <input className="desk-input" autoCapitalize="characters" spellCheck={false} value={promoCode} onChange={e => setPromoCode(e.target.value)} />
                </Field> : null}
              </div> : null}
              {!event.registration_open && closing ? <p className="mt-2 text-xs text-muted">{closing}</p> : null}
              {/* Unmounted when closed rather than hidden, so keyboard users cannot tab
                  into fields for an event they are not registering for. */}
              {open && waiver ? (
                <div className="mt-3">
                  <h4 className="title-section">
                    {t`${ph({ hostName: event.host_name })}'s waiver (version ${ph({ waiverVersion: waiver.version })})`}</h4>
                  <div className="mt-1 max-h-40 overflow-y-auto whitespace-pre-wrap rounded-md border border-line bg-bg p-2 text-sm text-muted">
                    {waiver.body}
                  </div>
                  <label className="mt-2 flex min-h-11 items-center gap-3 text-sm text-ink">
                    <input
                      type="checkbox"
                      className="h-5 w-5 shrink-0"
                      checked={!blocked}
                      onChange={(e) => setAcceptedWaiver(
                        e.target.checked && waiver
                          ? { id: waiver.id, version: waiver.version }
                          : null,
                      )}
                    />
                    {t`I accept ${ph({ hostName: event.host_name })}'s waiver`}</label>
                </div>
              ) : null}
              {needsAnswers ? <div className="mt-3">{form.fields(register.isPending)}</div> : null}
              <ErrorText message={registrationFields.general} onRetry={retryRegistration && event.registration_open && !blocked
                && register.variables?.eventId === event.id ? () => { if (register.variables) register.mutate(register.variables); } : undefined} />
              </Modal> : <EventPrice amount={event.payment_amount ?? "0"} currency={event.currency ?? ""} tickets={tickets} ticketRequired={event.ticket_selection_required} />}
              {/* Consent repair belongs to an existing registration, so it stays outside the register sheet. */}
              {repairedConsent.includes(consentKey) ? <LiveStatus className="mt-2 text-sm text-success-ink">{t`Your registration consent has been updated.`}</LiveStatus> :
                event.consent_repair_required && event.host_waiver ? <div className="mt-3"><EventConsentRepairForm
                  key={consentKey} makerspaceSlug={event.host_slug} publicToken=""
                  waiver={event.host_waiver} partner={{ makerspaceId, eventId: event.id, slug }}
                  onRepaired={() => setRepairedConsent(current => [...current, consentKey])} /></div> : null}
            </li>
          );
        })}</ul></section>)}
      </div>
      {register.data?.already_registered && openId === null ? <LiveStatus className="mt-2 text-sm text-ink">{alreadyRegisteredText(hasQuestions(rows.find(event => event.id === register.variables?.eventId)?.custom_form as VersionedCustomFormSchema))}</LiveStatus> : null}
      {register.error && openId === null ? <ErrorText message={registrationFields.general}
        onRetry={retryRegistration && rows.some(event => event.id === register.variables?.eventId && event.registration_open && !event.my_registration_status
          && !event.host_waiver) ? () => { if (register.variables) register.mutate(register.variables); } : undefined} /> : null}
    </section>
  );
}
