import { ph, t } from "@lingui/core/macro";
import { ErrorText, Icon, TicketCard } from "../../components/ui";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import type { ApiPath } from "../../generated/api";
import { EventContactFallback } from "../events/EventContactFallback";
import { EventTicketPicker } from "../events/EventTicketPicker";
import type { EventTicket } from "../events/eventTicketTypes";
import { StructuredApiError, tenantMemberRequest } from "../../lib/api";
import { sessionUnknownMessage } from "../../lib/api/errors";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { useChargesOn } from "../../lib/charges";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { WaiverLink } from "../members/WaiverLink";
import { useEventForm } from "../forms/useEventForm";
import { PayNextStep } from "../payments/PayNextStep";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { PricePreview } from "../payments/PricePreview";
import { isPriceChanged, PriceChangedNotice } from "../payments/PriceChangedNotice";
import { hasQuestions, type VersionedCustomFormSchema } from "../forms/customFormTypes";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useMemberSession } from "../shop/useShopSpace";
import { AccountNotice, AccountPanelSection } from "../members/AccountNotice";
import { alreadyRegisteredText, registrationRefusal } from "./registrationRefusal";

/** DEFECTS-UXA B5: `registration_id` names the new place, so success can open its ticket (absent on a decoy or older server). */
type RegistrationResult = { status: "pending_approval" | "registered" | "waitlisted"; registration_id?: number;
  /** The place was held before this request, so its answers were not taken (api-contract-r2 F6). */
  already_registered?: boolean };

const REGISTER_PATH: ApiPath = "/api/v1/public/{makerspace_slug}/events/{public_token}/register/";

function registerPath(slug: string, token: string) {
  return REGISTER_PATH.replace("/api/v1", "")
    .replace("{makerspace_slug}", encodeURIComponent(slug))
    .replace("{public_token}", encodeURIComponent(token));
}

function failureMessage(error: StructuredApiError | null, codeEntered = true) {
  if (!error) return t`The registration could not be submitted.`;
  if (error.status === 401) return t`Sign in to register for this event.`;
  const eligibility = eligibilityMessage(error);
  if (eligibility) return eligibility;
  if (error.status === 429) return t`Too many registration attempts. Please wait and try again.`;
  if (error.status === 409 && error.code === "registration_closed") return t`Registration for this event is closed.`;
  if (error.status === 409 && error.code === "registration_rejected") return t`Your application was not approved and cannot be resubmitted.`;
  // persona-fx-public r2 F8 / r3 F2: typed copy by code; an unknown refusal gets the generic sentence.
  return registrationRefusal(error, { codeEntered });
}

export function EventRegistrationForm({ makerspaceSlug, publicToken, waitlist, approvalRequired, customForm, audience = "members", tickets = [], promoEnabled = false, ticketRequired = false, currency = "", hostWaiver = null, organisation = "", paymentsHref = "" }: {
  makerspaceSlug: string; publicToken: string; waitlist: boolean; approvalRequired: boolean;
  customForm: VersionedCustomFormSchema; audience?: "members" | "accounts" | "invite" | "participating_organizations";
  hostWaiver?: { id: number; version: string; body: string } | null;
  tickets?: EventTicket[]; promoEnabled?: boolean; ticketRequired?: boolean; currency?: string;
  /** The hosting makerspace's name, printed on the confirmation ticket. */
  organisation?: string;
  /** Member-area Payments link, set only for a paid event: the fee is paid there, online
   * when the space has a rail, otherwise at the space against a staff receipt. */
  paymentsHref?: string;
}) {
  const queryClient = useQueryClient();
  const showPrice = useChargesOn("events", makerspaceSlug); // #184: free events show no money at all
  const [waiverAccepted, setWaiverAccepted] = useState(false);
  useEffect(() => { setWaiverAccepted(false); }, [hostWaiver?.id, hostWaiver?.version]);
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [needsPhone, setNeedsPhone] = useState(false);
  const [needsEmail, setNeedsEmail] = useState(false);
  const [inviteCode, setInviteCode] = useState("");
  const [promoCode, setPromoCode] = useState("");
  const [ticketId, setTicketId] = useState<number | null>(null);
  const [quoteDigest, setQuoteDigest] = useState("");
  // What the last quote said is owed; unknown (no quote) falls back to "the event is paid".
  const [owes, setOwes] = useState<boolean | undefined>(undefined);
  const [website, setWebsite] = useState("");
  const [clientErrors, setClientErrors] = useState<Record<string, string>>({});
  const successRef = useRef<HTMLDivElement>(null);
  // persona-fx-public F1/F2: a signed-out visitor learns about the account before pressing Register, and
  // after signing in lands on Register with a spoken cue (no automatic submit: they confirm their choice).
  const [session, setSession] = useMemberSession();
  const [authMode, setAuthMode] = useState<"login" | "signup" | null>(null);
  const [signedInHere, setSignedInHere] = useState(false);
  const submitRef = useRef<HTMLButtonElement>(null);
  const tenantMode = useOptionalTenant()?.mode ?? "central";
  const registration = useMutation({
    mutationFn: async () => {
      const rawTransportBody = { ...(hostWaiver ? { host_waiver_id: hostWaiver.id, host_waiver_version: hostWaiver.version, host_waiver_accepted: waiverAccepted } : {}), ...(phone.trim() ? { phone: phone.trim() } : {}), ...(email.trim() ? { email: email.trim() } : {}), website, ...(inviteCode ? { invite_code: inviteCode } : {}), ...(promoCode ? { promo_code: promoCode } : {}), ...(ticketId !== null ? { ticket_type_id: ticketId } : {}), ...(quoteDigest ? { quote_digest: quoteDigest } : {}) };
      return tenantMemberRequest<RegistrationResult>(makerspaceSlug, registerPath(makerspaceSlug, publicToken), {
        method: "POST", body: JSON.stringify(form.body(rawTransportBody)),
      });
    },
    onError: async (error) => {
      if (!(error instanceof StructuredApiError)) return;
      if (error.body.phone) setNeedsPhone(true);
      if (error.body.email) setNeedsEmail(true);
      if (error.code === "host_waiver_required") {
        setWaiverAccepted(false);
        await queryClient.invalidateQueries({ queryKey: ["event-organization-eligibility", makerspaceSlug, publicToken] });
      }
    },
    onSuccess: async () => { await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["event-organization-eligibility", makerspaceSlug, publicToken] }),
      queryClient.invalidateQueries({ queryKey: ["public-events", makerspaceSlug] }),
      queryClient.invalidateQueries({ queryKey: ["public-event", makerspaceSlug, publicToken] }),
      queryClient.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] }),
    ]); },
  });
  const form = useEventForm(customForm, { error: registration.error });
  useUnsavedWork(!registration.data && (form.dirty || [phone, email, inviteCode, promoCode].some(Boolean)));
  useEffect(() => { if (registration.data) successRef.current?.focus(); }, [registration.data]);
  useEffect(() => { if (signedInHere) submitRef.current?.focus(); }, [signedInHere]);

  if (registration.data) {
    const pending = registration.data.status === "pending_approval";
    const waitlisted = registration.data.status === "waitlisted";
    // persona-fx-public F5: a confirmed place that is still owed says so instead of "See you there".
    const payDue = Boolean(paymentsHref && showPrice && owes !== false && registration.data.status === "registered");
    // Focus moves to the card, which reads its name; an announcer copy would read it twice (aud-a11y-r2 F5).
    return <div role="group" aria-label={pending ? t`Application awaiting approval` : waitlisted ? t`You’re on the waitlist` : t`Registration received`} ref={successRef} tabIndex={-1} className="focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
      <TicketCard organisation={organisation} title={pending ? t`Application awaiting approval` : waitlisted ? t`You’re on the waitlist` : t`Registration received`}
        fields={[{ label: t`Status`, value: pending ? t`Pending review` : waitlisted ? t`Waitlisted` : t`Registered` }, { label: t`Next step`, value: pending ? t`Wait for confirmation` : waitlisted ? t`Wait for a place` : payDue ? t`Pay for your place` : t`See you there` }]}
        qr={<div className="grid h-full place-items-center rounded-xl bg-success-soft text-success-ink"><Icon name="CheckCircle" className="h-16 w-16" /></div>}
        caption={registration.data.already_registered ? alreadyRegisteredText(hasQuestions(customForm)) : pending ? t`You will only be charged if a place is confirmed.` : waitlisted ? t`The makerspace has recorded your waitlist request.` : t`The makerspace has recorded your registration.`} />
      {payDue ? <PayNextStep paymentsHref={paymentsHref} /> : null}
      {registration.data.registration_id ? <a className="desk-button mt-3 inline-flex min-h-11 items-center"
        href={tenantPath(tenantMode, makerspaceSlug, `member/events/${registration.data.registration_id}/ticket`)}>
        {registration.data.status === "registered" ? t`Open ticket` : t`See your registration`}</a> : null}
    </div>;
  }

  if (ticketRequired && !tickets.length) return <LiveStatus>{t`No tickets are available for this account. Sign in or contact the organizers.`}</LiveStatus>;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const answered = form.check();
    setClientErrors({});
    if (hostWaiver && !waiverAccepted) { setClientErrors({ waiver: t`Accept the current host waiver.` }); return; }
    if (tickets.length && ticketId === null) { setClientErrors({ ticket: t`Choose a ticket type.` }); return; }
    if (!answered) return;
    if (!registration.isPending) registration.mutate();
  };
  const apiError = registration.error instanceof StructuredApiError ? registration.error : null;
  // UIUX-AUDIT-1.0.0 (UX-A): a signed-out visitor gets the sign-in panel right here, outside the form so the
  // answers stay put; after signing in they press Register again. It used to be a dead-end sentence.
  const signIn = apiError?.status === 401 || authMode ? <AccountPanelSection focus={Boolean(authMode)}><MemberAuthPanel embedded makerspaceSlug={makerspaceSlug} key={authMode ?? "login"} initialMode={authMode ?? "login"}
    context={<p className="text-sm text-muted">{t`Sign in to register for this event. Your answers stay on this page.`}</p>}
    onAuthenticated={() => { registration.reset(); setAuthMode(null); setSession("authenticated"); setSignedInHere(true); }} /></AccountPanelSection> : null;
  const accountNotice = session === "anonymous" && !signIn ? <AccountNotice action="register" onOpen={setAuthMode} />
    : session === "unknown" && !signIn ? <ErrorText message={sessionUnknownMessage()} onRetry={() => setSession("restoring")} /> : null;

  return <><form className="grid gap-3 rounded-lg border border-line bg-bg p-4" onSubmit={submit} noValidate>
    <h3 className="title-section">{approvalRequired ? t`Apply` : waitlist ? t`Join the waitlist` : t`Register`}</h3>
    <label className="absolute left-[-10000px] top-auto h-px w-px overflow-hidden" aria-hidden="true">{t`Website`}<input name="website" tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
    </label>
    <EventContactFallback needsPhone={needsPhone} needsEmail={needsEmail} phone={phone} email={email} onPhone={setPhone} onEmail={setEmail} disabled={registration.isPending} />
    <EventTicketPicker tickets={tickets} value={ticketId} onChange={setTicketId} currency={currency} disabled={registration.isPending} showPrice={showPrice} />
    {audience === "invite" ? <><label className="grid gap-1 text-sm">{t`Invitation code`}<input className="desk-input" maxLength={128} autoComplete="off" value={inviteCode} onChange={(e) => setInviteCode(e.target.value)} /></label><p className="text-sm text-muted">{t`Leave blank if your verified account email was invited.`}</p></> : null}
    {hostWaiver ? <fieldset className="grid gap-2 rounded-xl border border-line bg-panel p-3"><legend className="px-1 text-sm font-semibold">{t`Host waiver`}</legend><p className="whitespace-pre-wrap text-sm leading-6">{hostWaiver.body}</p><label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={waiverAccepted} onChange={(e) => setWaiverAccepted(e.target.checked)} />{t`I accept this host waiver (version ${ph({ hostWaiverVersion: hostWaiver.version })}).`}</label>{clientErrors.waiver ? <p className="text-sm text-danger" role="alert">{clientErrors.waiver}</p> : null}</fieldset> : null}
    {promoEnabled ? <label className="grid gap-1 text-sm">{t`Promo code (optional)`}<input className="desk-input" maxLength={128} autoComplete="off" value={promoCode} onChange={(e) => setPromoCode(e.target.value)} /></label> : null}
    {clientErrors.ticket || clientErrors.invite ? <p className="text-sm text-danger" role="alert">{clientErrors.ticket || clientErrors.invite}</p> : null}
    {form.fields()}
    {!tickets.length || ticketId !== null ? <PricePreview makerspaceSlug={makerspaceSlug} request={{ domain: "events", event_token: publicToken, ticket_type_id: ticketId ?? undefined }} onDigest={setQuoteDigest} onOwes={setOwes} /> : null}
    {isPriceChanged(registration.error) ? <PriceChangedNotice makerspaceSlug={makerspaceSlug} error={registration.error} />
      : registration.error && !signIn ? <p className="text-sm text-danger" role="alert">{failureMessage(apiError, Boolean(inviteCode.trim()))}</p> : null}
    <WaiverLink error={registration.error} slug={makerspaceSlug} />
    {accountNotice}
    {signedInHere ? <LiveStatus className="text-sm text-success-ink">{approvalRequired ? t`Signed in. Press Apply to finish.` : waitlist ? t`Signed in. Press Join waitlist to finish.` : t`Signed in. Press Register to finish.`}</LiveStatus> : null}
    <button ref={submitRef} className="desk-button-brand" type="submit" disabled={registration.isPending}>
      {registration.isPending ? <><BoxArt size={16} mono />{t`Submitting...`}</> : approvalRequired ? t`Apply` : waitlist ? t`Join waitlist` : t`Register`}
    </button>
  </form>{signIn}</>;
}
