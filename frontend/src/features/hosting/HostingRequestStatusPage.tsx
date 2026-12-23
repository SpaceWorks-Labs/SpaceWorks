import { t } from "@lingui/core/macro";
import { CenteredCardLayout } from "../../components/layouts";
import { ErrorBlock, RelativeTime, StatusPill } from "../../components/ui";
import type { Tone } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";
import { useOpenHostingRequest, useResendHostingConfirmation, type HostingRequestStatus } from "./hostingApi";
import { useState } from "react";
import { HostingResubmitFlow } from "./HostingResubmitFlow";
import { useFragmentToken, useTokenCall } from "./useFragmentToken";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

// A function, not a constant: `t` must run once the locale is active (UX-D: this page is the applicant's).
const STATUS = (): Record<HostingRequestStatus, { label: string; tone: Tone; copy: string }> => ({
  submitted: { label: t`Waiting for review`, tone: "info", copy: t`Your email is confirmed and your request is waiting for review.` },
  changes_requested: { label: t`Changes requested`, tone: "warn", copy: t`The platform team asked for some changes before deciding.` },
  pending_verification: { label: t`Email not confirmed`, tone: "warn", copy: t`We're still waiting for you to confirm your email.` },
  accepted: { label: t`Accepted`, tone: "success", copy: t`Accepted — the platform team will set up your space and be in touch.` },
  rejected: { label: t`Not accepted`, tone: "danger", copy: t`Not accepted.` },
  withdrawn: { label: t`Withdrawn`, tone: "neutral", copy: t`This invitation was withdrawn.` },
  invited: { label: t`Invited`, tone: "neutral", copy: t`This request hasn't been sent yet. Use the invitation link from your email to send it.` },
});
const home = () => ({ label: t`Go to home`, href: "/" });

/** The applicant sees where the request stands; only "changes requested" lets them edit (X31). */
export function HostingRequestStatusPage() {
  const token = useFragmentToken();
  const [editing, setEditing] = useState(false);
  // The first open of a fresh link confirms the email, so it runs once even under StrictMode.
  const open = useTokenCall(token, useOpenHostingRequest().mutateAsync);
  const resend = useResendHostingConfirmation();
  if (!token || (open.error instanceof StructuredApiError && open.error.status === 404)) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Compass", tone: "warn" }} title={t`Request unavailable`}
      body={<div className="grid gap-3">
        <p role="alert">{token ? t`This link has expired or is no longer available.` : t`Open the link from your email again.`}</p>
        {resend.isSuccess ? <LiveStatus>{resend.data.detail}</LiveStatus> : token ? <button type="button"
          className="desk-button justify-self-center" disabled={resend.isPending} onClick={() => resend.mutate(token)}>
          {resend.isPending ? t`Sending…` : t`Resend confirmation email`}
        </button> : null}
        {resend.error ? <ErrorBlock error={resend.error} /> : null}
      </div>} primary={home()} />;
  }
  const request = open.data;
  if (!request) {
    return <CenteredCardLayout width={480} title={t`Opening your request`} body="" primary={home()}
      state={open.error ? { status: "error", error: isRetryable(open.error) ? t`Couldn't open this request. Try again.` : t`This content is no longer available for your access.`, onRetry: isRetryable(open.error) ? open.retry : undefined } : { status: "loading" }} />;
  }
  const statuses = STATUS();
  const status = statuses[request.status] ?? statuses.invited;
  const { rejection_reason: reason, changes_note: changes } = request;
  if (editing && token && request.editable) return <HostingResubmitFlow token={token} request={request} onDone={() => { setEditing(false); open.retry(); }} />;
  return <CenteredCardLayout width={480} state={{ status: "ready" }} media={{ icon: "Building2", tone: status.tone }}
    eyebrow={t`Hosting request`} title={request.space_name}
    body={<div role="status" className="grid gap-3">
      <span><StatusPill label={status.label} tone={status.tone} /></span>
      <p className="text-ink">{status.copy}</p>
      {request.status === "rejected" && reason ? <p>{t`Reason: ${reason}`}</p> : null}
      {request.status === "changes_requested" && changes ? <p className="whitespace-pre-wrap">{t`What to change: ${changes}`}</p> : null}
      {request.editable ? <button type="button" className="desk-button-primary justify-self-start" onClick={() => setEditing(true)}>{t`Update and resubmit`}</button> : null}
    </div>}
    content={<dl className="grid gap-2 text-sm">
      <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Sent`}</dt><dd><RelativeTime date={request.created_at} exact /></dd></div>
      {request.verified_at ? <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Email confirmed`}</dt><dd><RelativeTime date={request.verified_at} exact /></dd></div> : null}
      {request.decided_at ? <div className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{t`Decided`}</dt><dd><RelativeTime date={request.decided_at} exact /></dd></div> : null}
      {(request.revisions ?? []).map((revision, index) => <div key={index} className="flex flex-wrap justify-between gap-2"><dt className="text-muted">{revision.kind === "resubmitted" ? t`You resubmitted` : t`Changes requested`}</dt><dd><RelativeTime date={revision.created_at} exact /></dd></div>)}
    </dl>}
    primary={home()} />;
}
