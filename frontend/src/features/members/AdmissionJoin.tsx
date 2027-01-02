import { cadence } from "../publicPages/PublicPlanCards";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApplicationFormFields } from "./ApplicationFormFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import { StructuredApiError } from "../../lib/api";
import { formatMoney, formatPrice } from "../../lib/money";
import type { PublicAdmission } from "./membershipAdmissionApi";
import type { InviteCheck, JoinExtras, PublicPlan } from "./joinPlansApi";
import { JoinFormExtras } from "./joinFields/JoinFormExtras";
import { EMPTY_EXTRAS, NO_EXTRAS, serverExtrasErrors, validateExtras, type JoinExtrasErrors } from "./joinFields/joinFieldsModel";
import { joinFieldsInput } from "./joinFields/uploadJoinPhoto";
import { ErrorText } from "../../components/ui";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { filledOnly, useUnsavedForm } from "../../lib/unsavedWork";

export function AdmissionJoin({ settings, signedIn, pending, error, onRetry, onJoin, onSignIn, plans = [], invite = null, inviteCode = "", showPrice = true, unitSlot = null, checkSlot, makerspaceId, preview }: {
  settings: PublicAdmission;
  signedIn: boolean;
  pending: boolean;
  error?: unknown;
  /** Sends the same request again; given only when the failure was an outage. */
  onRetry?: () => void;
  onJoin: (answers: CustomAnswers, join: JoinExtras) => void;
  onSignIn: () => void;
  /** X8: listed plans the applicant may choose (empty when `membership.public_plans` is off). */
  plans?: PublicPlan[];
  /** X11: a checked invite link from the page URL. */
  invite?: InviteCheck | null;
  inviteCode?: string;
  /** #184: false while membership charges are off -- no plan price, joining fee or payment copy. */
  showPrice?: boolean;
  /** Parity O-B1: the unit picker, shown above the plan choice while joining is open. */
  unitSlot?: ReactNode;
  /** Checks the slot's own questions and shows their errors; false stops the join before anything uploads. */
  checkSlot?: () => boolean;
  /** Parity O-B2: needed to upload a join-form photo; without it a plan's photo is not asked for. */
  makerspaceId?: number;
  /** The price preview of the plan being joined: it follows the choice made here. */
  preview?: (planId: number | undefined) => ReactNode;
}) {
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [planId, setPlanId] = useState<number | null>(null);
  const [extras, setExtras] = useState(EMPTY_EXTRAS);
  useUnsavedForm([filledOnly(answers), extras]);
  const [extrasErrors, setExtrasErrors] = useState<JoinExtrasErrors>({});
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  // A refused submit moves to the first field with a problem, which may be above the window (screens-05-r2 F11).
  const section = useRef<HTMLElement>(null);
  const [refusals, setRefusals] = useState(0);
  useEffect(() => { if (refusals) section.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(); }, [refusals]);
  const chosen = invite?.plan_id ? null : plans.find((plan) => plan.id === planId) ?? null;
  // The named plan's rule (chosen or the invite's), else the default plan's; a closed space closes every plan.
  const named = chosen ?? invite?.plan ?? plans.find((item) => item.id === invite?.plan_id);
  const mode = settings.join_mode === "closed" ? "closed" : named?.join_mode ?? settings.default_plan?.join_mode ?? settings.join_mode;
  const schema = named?.application_schema ?? settings.application_schema;
  // Decision 975: request-first asks only for a short request now; the form comes after staff accept it.
  const order = named?.join_order ?? settings.join_order ?? "form_first";
  const requestFirst = order === "request_first" && Boolean(Array.isArray(schema) ? schema.length : schema && (schema as { questions?: unknown[] }).questions?.length);
  const direct = order === "direct";
  const invited = Boolean(invite?.valid);
  const inviteEnded = Boolean(inviteCode) && invite?.valid === false;
  const blocked = mode === "closed" || (mode === "invite_only" && !invited);
  // A shut plan is not a shut space: say which it is, and whether a listed plan can still be joined.
  const otherOpen = plans.some((item) => !["closed", "invite_only"].includes(item.join_mode ?? settings.join_mode));
  const planShut = blocked && !invited && settings.join_mode !== "closed" && chosen !== null;
  const pickAnother = blocked && !invited && settings.join_mode !== "closed" && !chosen && settings.join_mode !== "invite_only" && otherOpen;
  const shutText = !planShut ? "" : mode === "closed" ? t`This plan is not taking new members.` : t`This plan is invite-only.`;
  // Name, price, period and fee all come from this one plan. The server already worked out each fee: a listed plan
  // with null has none, and the settings carry the default plan's.
  const plan = named ?? settings.default_plan;
  const joiningFee = named ? named.joining_fee ?? "0" : settings.joining_fee;
  const feeCurrency = named?.currency ?? settings.joining_fee_currency ?? settings.default_plan?.currency ?? "";
  const { plan_type, interval, custom_days = null, fixed_end_date = null } = plan ?? {};
  const period = plan_type && interval !== undefined && Number(plan?.amount) > 0 ? ` ${cadence({ plan_type, interval, custom_days, fixed_end_date })}` : "";
  const paid = showPrice && (Number(plan?.amount ?? 0) > 0 || Number(joiningFee) > 0);
  const payFirst = paid && settings.payment_timing === "before_activation";
  const label = requestFirst ? t`Send request` : direct ? t`Join now` : mode === "open" ? payFirst ? t`Apply to join` : t`Join instantly` : t`Request to join`;
  const join: JoinExtras = { ...(chosen ? { plan_id: chosen.id } : {}), ...(invited ? { invite_code: inviteCode } : {}) };
  // Parity O-B2: the chosen plan's photo / phone / state (an invite's plan, else the space's default plan).
  const asked = named?.join_fields ?? settings.join_fields ?? NO_EXTRAS;
  const modes = makerspaceId === undefined ? { ...asked, photo: "off" as const } : asked;
  const busy = pending || uploading;
  const submit = async () => {
    const next = requestFirst ? {} : validateCustomAnswers(schema, answers);
    const nextExtras = validateExtras(modes, extras);
    setErrors(next);
    setExtrasErrors(nextExtras);
    const slotReady = checkSlot?.() ?? true;
    if (!slotReady || Object.keys(next).length || Object.keys(nextExtras).length) { setRefusals(count => count + 1); return; }
    setUploading(true);
    setUploadError("");
    try {
      const planFor = chosen?.id ?? invite?.plan_id ?? settings.default_plan?.id;
      const fields = makerspaceId === undefined ? undefined : await joinFieldsInput(makerspaceId, modes, extras, planFor);
      onJoin(answers, { ...join, ...(fields ? { join_fields: fields } : {}) });
    } catch (failure) {
      setUploadError(failure instanceof Error ? failure.message : t`The photo did not upload. Try again.`);
    } finally {
      setUploading(false);
    }
  };
  return <section id="join-form" ref={section} className="desk-panel p-5">
    <h2 className="title-panel">{pickAnother || (planShut && otherOpen) ? t`Choose another plan` : planShut ? t`This plan is closed` : mode === "closed" ? t`Membership applications are closed` : blocked ? t`Invite-only makerspace` : t`Join this makerspace`}</h2>
    <p className="mt-1 text-sm text-muted">{planShut ? `${shutText}${otherOpen ? ` ${t`Choose another plan.`}` : ""}` : pickAnother ? t`The default plan is not taking new members. Choose another plan.` : mode === "closed" ? t`This makerspace is not accepting new members.` : blocked ? inviteEnded ? t`This invite link has expired or was already used. Ask for a new one.` : t`Ask a space manager for an invitation.` : mode === "vouch" ? t`You need ${ph({ vouchesRequired: settings.vouches_required })} member vouch(es) before your application can proceed.` : requestFirst ? t`Send a short request first. If it is accepted, you will be asked to complete your membership form.` : direct ? (payFirst || paid ? t`Complete the form and pay; you become a member as soon as the payment is received.` : t`Complete the form and you become a member straight away.`) : mode === "approval" ? t`Staff will review your application.` : payFirst ? t`Your membership activates after the admission charge is settled.` : t`You will become a member immediately.`}</p>
    {invited ? <LiveStatus className="mt-2 text-sm text-ink">{t`You are joining with an invite link`}{invite?.plan_name ? t` for the ${ph({ planName: invite.plan_name })} plan` : ""}.</LiveStatus> : null}
    {inviteEnded && !blocked ? <p className="mt-2 text-sm text-ink">{t`This invite link has expired or was already used. You can still join without it.`}</p> : null}
    {!blocked ? unitSlot : null}
    {!invited && plans.length ? <fieldset className="mt-3 grid gap-2">
      <legend className="text-sm font-semibold text-ink">{t`Choose a plan`}</legend>
      {plans.map((option) => <label key={option.id} className="flex min-h-11 items-start gap-2 text-sm">
        <input type="radio" name="join-plan" className="mt-1" checked={planId === option.id} onChange={() => setPlanId(option.id)} />
        <span><span className="font-semibold text-ink">{option.name}</span>{showPrice ? ` · ${formatPrice(option.amount, option.currency)}` : ""}
          {option.description ? <span className="block text-muted">{option.description}</span> : null}</span>
      </label>)}
    </fieldset> : null}
    {!blocked && plan ? <p className="mt-2 text-sm text-ink">{t`Plan: ${ph({ name: plan.name })}${ph({ price: showPrice ? ` · ${formatPrice(plan.amount, plan.currency)}${period}` : "" })}`}</p> : null}
    {!blocked && showPrice && Number(joiningFee) > 0 ? <p className="mt-2 text-sm text-ink">{t`Joining fee: ${ph({ joiningFee: formatMoney(joiningFee, feeCurrency) })}`}</p> : null}
    {!blocked ? preview?.(chosen?.id ?? invite?.plan_id ?? settings.default_plan?.id) : null}
    {!blocked && paid ? <p className="mt-2 text-sm text-muted">{payFirst ? t`Payment is required before activation. You can pay online when available, or at the space.` : t`Charges are recorded when your membership activates. Pay online from Payments in your member area when it is offered, or at the space.`}</p> : null}
    {!blocked && signedIn ? <form className="mt-4 grid gap-4" onSubmit={(event) => {
      event.preventDefault();
      void submit();
    }}>
      {requestFirst ? null : <ApplicationFormFields makerspaceId={makerspaceId} scope={{ planId: chosen?.id ?? invite?.plan_id ?? settings.default_plan?.id }} schema={schema} answers={answers} onChange={setAnswers} disabled={busy} errors={{ ...errors, ...customAnswerErrors(error instanceof StructuredApiError ? error.body.application_answers : null) }} />}
      <JoinFormExtras modes={modes} value={extras} onChange={(next) => { setExtras(next); setExtrasErrors({}); }} disabled={busy}
        errors={{ ...serverExtrasErrors(error instanceof StructuredApiError ? error.body : null), ...extrasErrors }} />
      {uploadError ? <p role="alert" className="text-sm text-danger">{uploadError}</p> : null}
      <button className="desk-button-brand w-full sm:w-fit" disabled={busy} type="submit">{uploading ? <><BoxArt size={16} mono />{t`Uploading your photo…`}</> : pending ? t`Sending…` : label}</button>
    </form> : !blocked ? <button className="desk-button-brand mt-4 w-full sm:w-fit" onClick={onSignIn} type="button">{t`Sign in to join`}</button> : null}
    {error ? <div className="mt-3"><ErrorText onRetry={onRetry} message={error instanceof StructuredApiError && error.body.grouping_values ? t`Check the marked answers above.` : error instanceof Error ? error.message : t`Unable to submit your application.`} /></div> : null}
  </section>;
}
