import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { ApiKeyApproveDialog } from "./ApiKeyApproveDialog";
import { QueueDecisionDialog } from "./QueueDecisionDialog";
import { QUEUE_TONES, QueueList } from "./QueueList";
import type { ApiKeyRequest, ArchiveRequest, SubdomainRequest } from "./requestsApi";

const archiveStatuses = () => ({ pending: t`Waiting`, approved: t`Approved`, declined: t`Declined`, withdrawn: t`Withdrawn` });
const decidedStatuses = () => ({ pending: t`Waiting`, approved: t`Approved`, rejected: t`Rejected` });
const label = (statuses: Record<string, string>, status: string) => statuses[status] ?? status;

type Acting =
  | { kind: "archive"; row: ArchiveRequest; decision: "approve" | "decline" }
  | { kind: "api-key"; row: ApiKeyRequest; decision: "approve" | "reject" }
  | { kind: "subdomain"; row: SubdomainRequest; decision: "approve" | "reject" };

/** "<space> · asked <when>" / " · decided <when>": each clause one message, the relative time kept as an element. */
function Asked({ at, space }: { at: string; space?: string }) {
  const when = <RelativeTime date={at} inline exact />;
  return space ? <Trans>{space} · asked {when}</Trans> : <Trans>asked {when}</Trans>;
}

function Decided({ at }: { at: string | null }) {
  if (!at) return null;
  const when = <RelativeTime date={at} inline exact />;
  return <Trans> · decided {when}</Trans>;
}

type DecideProps = { status: string; approveLabel: string; refuseLabel: string; onApprove: () => void; onRefuse: () => void; refuse?: string };

function Decide({ status, approveLabel, refuseLabel, onApprove, onRefuse, refuse = t`Reject…` }: DecideProps) {
  return <div className="flex flex-wrap items-center gap-2">
    <StatusPill label={label({ ...archiveStatuses(), ...decidedStatuses() }, status)} tone={QUEUE_TONES[status] ?? "neutral"} />
    {status === "pending" ? <>
      <button type="button" className="desk-button" aria-label={approveLabel} onClick={onApprove}>{t`Approve…`}</button>
      <button type="button" className="desk-button-danger-outline" aria-label={refuseLabel} onClick={onRefuse}>{refuse}</button>
    </> : null}
  </div>;
}

function ActingDialog({ acting, onClose }: { acting: Acting; onClose: () => void }) {
  if (acting.kind === "api-key" && acting.decision === "approve") return <ApiKeyApproveDialog row={acting.row} onClose={onClose} />;
  if (acting.kind === "archive") {
    return acting.decision === "approve"
      ? <QueueDecisionDialog kind="archive-requests" id={acting.row.id} decision="approve" title={t`Approve this archive request`} confirm={t`Archive space`}
        danger note="optional" done={t`Space archived.`} onClose={onClose}
        message={t`Approving archives ${ph({ makerspaceName: acting.row.makerspace_name })} now. Members and staff lose access; its data is kept.`} />
      : <QueueDecisionDialog kind="archive-requests" id={acting.row.id} decision="decline" title={t`Decline this archive request`} confirm={t`Decline request`}
        note="required" done={t`Archive request declined.`} onClose={onClose}
        message={t`${ph({ makerspaceName: acting.row.makerspace_name })} stays as it is. The note is recorded with the decision.`} />;
  }
  if (acting.kind === "api-key") {
    return <QueueDecisionDialog kind="api-key-requests" id={acting.row.id} decision="reject" title={t`Reject this API key request`} confirm={t`Reject request`}
      danger done={t`API key request rejected.`} onClose={onClose} message={t`No API client is issued to ${ph({ makerspaceName: acting.row.makerspace_name })} for "${ph({ label: acting.row.label })}".`} />;
  }
  return acting.decision === "approve"
    ? <QueueDecisionDialog kind="subdomain-requests" id={acting.row.id} decision="approve" title={t`Approve this web address`} confirm={t`Approve address`}
      done={t`Web address approved.`} onClose={onClose}
      message={t`Gives ${ph({ makerspaceName: acting.row.makerspace_name })} the address "${ph({ requestedLabel: acting.row.requested_label })}" now, with its certificate.`} />
    : <QueueDecisionDialog kind="subdomain-requests" id={acting.row.id} decision="reject" title={t`Reject this web address`} confirm={t`Reject address`}
      danger done={t`Web address rejected.`} onClose={onClose} message={t`${ph({ makerspaceName: acting.row.makerspace_name })} keeps its current address.`} />;
}

/** The three platform request queues that used to be decided only in /control/. */
export function RequestsSection() {
  const [acting, setActing] = useState<Acting | null>(null);
  return <div className="grid gap-6">
    <QueueList<ArchiveRequest> kind="archive-requests" title={t`Archive requests`} resource={t`archive requests`} statuses={archiveStatuses()}
      renderRow={row => <ListRow title={row.makerspace_name}
        meta={<><Asked at={row.requested_at} />{row.reason ? t` · "${ph({ reason: row.reason })}"` : ""}
          <Decided at={row.resolved_at} />
          {row.resolution_note ? t` · note: "${ph({ resolutionNote: row.resolution_note })}"` : ""}</>}
        right={<Decide status={row.status} approveLabel={t`Approve the archive request of ${ph({ makerspaceName: row.makerspace_name })}`}
          refuseLabel={t`Decline the archive request of ${ph({ makerspaceName: row.makerspace_name })}`} refuse={t`Decline…`}
          onApprove={() => setActing({ kind: "archive", row, decision: "approve" })} onRefuse={() => setActing({ kind: "archive", row, decision: "decline" })} />} />} />
    <QueueList<ApiKeyRequest> kind="api-key-requests" title={t`API key requests`} resource={t`API key requests`} statuses={decidedStatuses()}
      renderRow={row => <ListRow title={row.label}
        meta={<><Asked at={row.created_at} space={row.makerspace_name} />{row.reason ? t` · "${ph({ reason: row.reason })}"` : ""}
          {row.allowed_origins.length ? t` · origins: ${ph({ allowedOrigins: row.allowed_origins.join(", ") })}` : t` · no origins`}
          <Decided at={row.resolved_at} /></>}
        right={<Decide status={row.status} approveLabel={t`Approve the API key "${ph({ label: row.label })}" for ${ph({ makerspaceName: row.makerspace_name })}`}
          refuseLabel={t`Reject the API key "${ph({ label: row.label })}" for ${ph({ makerspaceName: row.makerspace_name })}`}
          onApprove={() => setActing({ kind: "api-key", row, decision: "approve" })} onRefuse={() => setActing({ kind: "api-key", row, decision: "reject" })} />} />} />
    <QueueList<SubdomainRequest> kind="subdomain-requests" title={t`Web address requests`} resource={t`web address requests`} statuses={decidedStatuses()}
      renderRow={row => <ListRow title={row.requested_label}
        meta={<><Asked at={row.created_at} space={row.makerspace_name} /><Decided at={row.decided_at} /></>}
        right={<Decide status={row.status} approveLabel={t`Approve the address ${ph({ requestedLabel: row.requested_label })} for ${ph({ makerspaceName: row.makerspace_name })}`}
          refuseLabel={t`Reject the address ${ph({ requestedLabel: row.requested_label })} for ${ph({ makerspaceName: row.makerspace_name })}`}
          onApprove={() => setActing({ kind: "subdomain", row, decision: "approve" })} onRefuse={() => setActing({ kind: "subdomain", row, decision: "reject" })} />} />} />
    {acting ? <ActingDialog acting={acting} onClose={() => setActing(null)} /> : null}
  </div>;
}
