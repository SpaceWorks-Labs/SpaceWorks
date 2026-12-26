import { t } from "@lingui/core/macro";
import { useState } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { Field } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";
import { useResolveHostingInvitation, useSubmitHostingInvitation, type HostingInvitationPreview } from "./hostingApi";
import { EMPTY_HOSTING_FORM, hostingErrorText, hostingFieldErrors, hostingRequestBody, type HostingFormKey } from "./hostingForm";
import { HostingRequestFields } from "./HostingRequestFields";
import { useFragmentToken, useTokenCall } from "./useFragmentToken";
import { isRetryable } from "../../lib/api/errors";
import { formatDate } from "../../lib/format";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedForm } from "../../lib/unsavedWork";

const expired = () => t`This invitation link has expired or was already used.`;
const FORM_ID = "hosting-invite-form";
const home = () => ({ label: t`Go to home`, href: "/" });

export function HostingInvitePage() {
  const token = useFragmentToken();
  const resolve = useTokenCall(token, useResolveHostingInvitation().mutateAsync);
  if (!token || (resolve.error instanceof StructuredApiError && resolve.error.status === 404)) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "warn" }} title={t`Invitation unavailable`}
      body={<p role="alert">{expired()}</p>} primary={home()} />;
  }
  if (!resolve.data) {
    return <CenteredCardLayout width={480} title={t`Opening your invitation`} body="" primary={home()}
      state={resolve.error ? { status: "error", error: isRetryable(resolve.error) ? t`Couldn't open this invitation. Try again.` : t`This content is no longer available for your access.`, onRetry: isRetryable(resolve.error) ? resolve.retry : undefined } : { status: "loading" }} />;
  }
  return <HostingInviteForm token={token} invite={resolve.data} />;
}

function HostingInviteForm({ token, invite }: { token: string; invite: HostingInvitationPreview }) {
  const submit = useSubmitHostingInvitation();
  const [form, setForm] = useState(() => ({ ...EMPTY_HOSTING_FORM, space_name: invite.space_name, applicant_email: invite.applicant_email }));
  // Joining the inviting organization is the default whenever it is offered.
  const [choice, setChoice] = useState<"own" | "join">(invite.join_organization_name ? "join" : "own");
  const sent = useUnsavedForm([form, choice]);
  if (submit.isSuccess) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "success" }} title={t`Almost there`}
      body={<LiveStatus>{t`Check your email to confirm your request.`}</LiveStatus>} primary={home()} />;
  }

  const org = invite.join_organization_name;
  const inviter = invite.inviter_name;
  const expires = formatDate(invite.expires_at);
  const errors = hostingFieldErrors(submit.error);
  const choiceError = errors.organization_choice ? "hosting-organization-error" : undefined;
  const set = (key: HostingFormKey, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const organizationName = <Field label={t`Organization name (optional)`} hint={t`The group that runs the space, if it has one.`} error={errors.new_organization_name}>
    <input className="desk-input" maxLength={200} value={form.new_organization_name} onChange={(event) => set("new_organization_name", event.target.value)} />
  </Field>;
  return <CenteredCardLayout width="wide" state={{ status: "ready" }} media={{ icon: "Building2", tone: "accent" }}
    title={t`Host your makerspace`}
    body={<div className="grid gap-3">
      <p className="font-semibold text-ink">{t`${inviter} invited you to host your makerspace on Space Works`}</p>
      {invite.invite_note ? <blockquote className="border-l-2 border-accent pl-3 text-ink">{invite.invite_note}</blockquote> : null}
      <p>{t`This invitation expires on ${expires}.`}</p>
      <p>{t`Check your details below. After you send them we email you a link to confirm. Details from declined requests are deleted after 90 days.`}</p>
    </div>}
    primary={{ label: t`Send request`, pending: submit.isPending, pendingLabel: t`Sending…`,
      onClick: () => (document.getElementById(FORM_ID) as HTMLFormElement | null)?.requestSubmit() }}
    content={<form id={FORM_ID} className="grid gap-5" onSubmit={(event) => {
      event.preventDefault();
      if (submit.isPending) return;
      const join = Boolean(org) && choice === "join";
      submit.mutate({ ...hostingRequestBody(form, { includeOrganization: !join }), token, organization_choice: join ? "join" : "own" }, { onSuccess: sent });
    }}>
      <HostingRequestFields value={form} onChange={set} errors={errors} showOrganizationName={false} />
      {org ? <fieldset className="grid gap-3" aria-invalid={Boolean(choiceError)}>
        <legend className="mb-2 text-sm font-semibold text-ink">{t`Who owns the space`}</legend>
        <label className="flex min-h-11 items-start gap-3 rounded-xl border border-line p-4 text-sm has-checked:border-accent has-checked:bg-accent-soft">
          <input type="radio" name="organization_choice" value="join" checked={choice === "join"} onChange={() => setChoice("join")} aria-describedby={choiceError ? `hosting-join-help ${choiceError}` : "hosting-join-help"} />
          <span><span className="font-semibold text-ink">{t`Join ${org}`}</span>
            <span id="hosting-join-help" className="mt-1 block text-muted">{t`Your space would be owned by ${org}, and its managers could help run it. The platform team confirms the final setup.`}</span></span>
        </label>
        <label className="flex min-h-11 items-center gap-3 rounded-xl border border-line p-4 text-sm font-semibold text-ink has-checked:border-accent has-checked:bg-accent-soft">
          <input type="radio" name="organization_choice" value="own" checked={choice === "own"} onChange={() => setChoice("own")} aria-describedby={choiceError} />
          {t`Create my own organization`}</label>
        {errors.organization_choice ? <p id={choiceError} role="alert" className="text-xs text-danger">{errors.organization_choice}</p> : null}
        {choice === "own" ? organizationName : null}
      </fieldset> : organizationName}
      {submit.error ? <p role="alert" className="text-sm text-danger">{hostingErrorText(submit.error, expired())}</p> : null}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
    </form>} />;
}
