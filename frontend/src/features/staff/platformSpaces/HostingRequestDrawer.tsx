import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ConfirmDialog, DetailDrawer, ErrorText, KeyValueCard, RelativeTime, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "./ActionDialog";
import { ApproveRequestDialog } from "./ApproveRequestDialog";
import { CONSOLE_APPROVES_ORGANIZATIONS, controlRequestHref, hostingStatusLabels, requestedKind, useHostingDecision, useHostingRequest, useResendApplicantLink, type HostingRequestRow } from "./onboardingApi";
import { spaceNounTitle } from "../../../lib/spaceNoun";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

/** A history entry's kind (backend HostingRequestRevision.Kind); an unknown one shows its words. */
const revisionLabel = (kind: string) => kind === "changes_requested" ? t`Changes requested`
  : kind === "resubmitted" ? t`Resubmitted` : kind.replace(/_/g, " ");

/** The applicant's organization choice (backend HostingRequest.OrganizationChoice); an unknown one shows as sent. */
const organizationChoiceLabel = (choice: string) => choice === "own" ? t`Create my own organization`
  : choice === "join" ? t`Join the inviting organization` : choice;

function changedFieldLabel(field: string) {
  switch (field) {
    case "space_name": return t`Space name`;
    case "location": return t`Location`;
    case "space_website_url": return t`Website`;
    case "description": return t`Description`;
    case "proposed_slug": return t`Suggested address`;
    case "new_organization_name": return t`New organization name`;
    default: return t`Other field`;
  }
}

/** How the newest mail with the applicant's link went (backend EmailLog.Status); an unknown one shows as sent. */
function linkDeliveryLabel(status: string) {
  switch (status) {
    case "pending": case "sending": return t`On its way`;
    case "sent": return t`Sent`;
    case "failed": return t`Could not be sent`;
    case "skipped": return t`Not sent: email is off`;
    default: return status;
  }
}

function NoteDialog({ request, kind, onClose }: { request: HostingRequestRow; kind: "request-changes" | "reject"; onClose: () => void }) {
  const decision = useHostingDecision<HostingRequestRow>(request.id, kind);
  const changes = kind === "request-changes";
  return <ActionDialog title={changes ? t`Request changes` : t`Reject this request`} confirmLabel={changes ? t`Send request` : t`Reject`}
    tone={changes ? "default" : "danger"} pending={decision.isPending} error={decision.error} onCancel={onClose}
    reason={{ label: changes ? t`What should the applicant change?` : t`Reason`, min: 10, max: 2000 }}
    message={changes ? t`${ph({ applicantName: request.applicant_name })} gets an email with your note and a link to update the request.`
      : t`${ph({ applicantName: request.applicant_name })} is told the request was declined, with your reason.`}
    onSubmit={text => decision.mutate(changes ? { note: text } : { reason: text }, {
      onSuccess: () => { toast(changes ? t`Changes requested.` : t`Request rejected.`); onClose(); } })} />;
}

/** An applicant who lost the mail to confirm the address, or to change the request, gets a new link. */
function ResendLinkDialog({ request, onClose }: { request: HostingRequestRow; onClose: () => void }) {
  const resend = useResendApplicantLink(request.id);
  return <ConfirmDialog open title={t`Send the applicant a new link?`} confirmLabel={t`Send link`}
    message={t`${ph({ applicantEmail: request.applicant_email })} gets an email with a new link. The earlier link stops working.`}
    pending={resend.isPending} error={resend.error} onCancel={onClose}
    onConfirm={() => resend.mutate(undefined, { onSuccess: () => { toast(t`New link is on its way.`); onClose(); } })} />;
}

/** One hosting request with its revision history and the three decisions. */
export function HostingRequestDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const detail = useHostingRequest(id);
  const [dialog, setDialog] = useState<"approve" | "request-changes" | "reject" | "resend" | null>(null);
  const data = detail.data;
  const open = data?.status === "submitted";
  const canApprove = open || (data?.status === "accepted" && !data.created_makerspace);
  const organization = data ? requestedKind(data) === "organization" : false;
  // Until the console route creates organization workspaces, those are approved in /control/.
  const approveHere = !organization || CONSOLE_APPROVES_ORGANIZATIONS;
  return <DetailDrawer open title={data?.space_name ?? t`Hosting request`} onClose={onClose}>
    {detail.isLoading ? <LogoLoader size={48} className="min-h-40 py-3" /> : detail.isError ? <ErrorText resource={t`this request`} onRetry={isRetryable(detail.error) ? () => { void detail.refetch(); } : undefined} /> : data ? <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill label={hostingStatusLabels()[data.status] ?? data.status} tone={data.status === "rejected" ? "danger" : data.status === "accepted" ? "success" : "warn"} />
        {canApprove && approveHere ? <button type="button" className="desk-button-primary" onClick={() => setDialog("approve")}>{t`Approve…`}</button> : null}
        {canApprove && !approveHere ? <a className="desk-button-primary" href={controlRequestHref(data.id)} target="_blank" rel="noopener noreferrer">
          {t`Approve in /control/`}<span className="sr-only">{t`(opens in a new tab)`}</span></a> : null}
        {open ? <button type="button" className="desk-button" onClick={() => setDialog("request-changes")}>{t`Request changes…`}</button> : null}
        {data.status === "pending_verification" || data.status === "changes_requested" ? <button type="button" className="desk-button" onClick={() => setDialog("resend")}>{t`Resend link…`}</button> : null}
        {canApprove || data.status === "changes_requested" ? <button type="button" className="desk-button-danger-outline" onClick={() => setDialog("reject")}>{t`Reject…`}</button> : null}
      </div>
      <KeyValueCard title={t`Request`} items={[
        { label: t`Kind`, value: spaceNounTitle(requestedKind(data)) },
        { label: t`Applicant`, value: `${data.applicant_name} · ${data.applicant_email}` },
        ...(data.applicant_phone ? [{ label: t`Phone`, value: data.applicant_phone }] : []),
        { label: t`Location`, value: data.location || t`Not given` },
        { label: t`Expected members`, value: data.expected_members ?? t`Not given` },
        { label: t`Suggested address`, value: data.proposed_slug || t`None` },
        { label: t`Organization`, value: data.new_organization_name || (data.organization_choice ? organizationChoiceLabel(data.organization_choice) : t`None`) },
        ...(data.space_website_url ? [{ label: t`Website`, value: data.space_website_url }] : []),
        ...(data.inviter_summary ? [{ label: t`Invited by`, value: data.inviter_summary }] : []),
        ...(data.latest_link_delivery ? [{ label: t`Latest link email`, value: linkDeliveryLabel(data.latest_link_delivery) }] : []),
        { label: t`Submitted`, value: <RelativeTime date={data.created_at} exact /> },
        ...(data.created_makerspace ? [{ label: t`Created space`, value: `${data.created_makerspace.name} (/m/${data.created_makerspace.slug})` }] : []),
      ]} />
      <section aria-labelledby="request-about" className="grid gap-2">
        <h3 id="request-about" className="title-panel">{organization ? t`About the organization` : t`About the space`}</h3>
        <p className="whitespace-pre-wrap text-sm text-ink">{data.description}</p>
      </section>
      <section aria-labelledby="request-history" className="grid gap-2">
        <h3 id="request-history" className="title-panel">{t`History`}</h3>
        {data.revisions.length ? <ol className="grid gap-3">{data.revisions.map((row, index) => <li key={index} className="rounded-xl border border-line p-3 text-sm">
          <p className="font-semibold text-ink">{revisionLabel(row.kind)} · <RelativeTime date={row.created_at} /></p>
          {row.note ? <p className="mt-1 whitespace-pre-wrap text-ink">{row.note}</p> : null}
          {row.changed_fields.length ? <p className="mt-1 text-muted">{t`Changed: ${ph({ changedFields: row.changed_fields.map(changedFieldLabel).join(", ") })}`}</p> : null}
        </li>)}</ol> : <p className="text-sm text-muted">{t`No revisions yet.`}</p>}
      </section>
    </div> : null}
    {data && dialog === "approve" ? <ApproveRequestDialog request={data} onClose={() => setDialog(null)} /> : null}
    {data && (dialog === "request-changes" || dialog === "reject") ? <NoteDialog request={data} kind={dialog} onClose={() => setDialog(null)} /> : null}
    {data && dialog === "resend" ? <ResendLinkDialog request={data} onClose={() => setDialog(null)} /> : null}
  </DetailDrawer>;
}
