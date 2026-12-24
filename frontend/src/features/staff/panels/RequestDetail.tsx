import { Trans } from "@lingui/react/macro";
import { formatDateTime, formatNumber } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useContext, type ReactNode } from "react";
import { DetailLayout } from "../../../components/layouts";
import { KeyValueCard, ListRow, RelativeTime, StatusBadge, type Action } from "../../../components/ui";
import { requestStatusLabel } from "../../../components/ui/StatusStepper";
import { StatusStepper } from "../../../components/ui/StatusStepper";
import { RequestTimelineBlock } from "./LoanTimeline";
import type { HardwareRequest } from "./Queues";
import { RequestEvidence } from "./RequestEvidence";
import { LoanChargesPanel } from "../loanCharges/LoanChargesPanel";
import { LoanRepairsPanel } from "../loanRepairs/LoanRepairsPanel";
import { BorrowerHistoryToggle } from "../memberActivity/BorrowerHistory";
import { StaffListContext } from "../StaffListContext";
import { useCrossLink } from "../crossLinks/staffHref";

// A26: the member 360 refuses handover-only desks, so only offer it to inventory reviewers.
const HISTORY_ACTIONS = ["view_inventory", "accept_request", "manage_members"];

type Actor = { username: string; role: string };
export function RequestDetail({ row, timeZone, canViewAudit, primary, secondary, menu, extra, view, onView, onClose }: {
  /** The space's zone: the pickup times read as the member was told them. */
  timeZone?: string;
  row: HardwareRequest; canViewAudit: boolean; primary?: Action; secondary?: Action; menu?: Action[]; extra?: ReactNode;
  view: string; onView: (view: string) => void; onClose: () => void;
}) {
  const access = useContext(StaffListContext);
  const canSeeHistory = Boolean(access.isSuperadmin || access.actions?.some(action => HISTORY_ACTIONS.includes(action)));
  const active = ["overview", "evidence", ...(canViewAudit ? ["timeline"] : [])].includes(view) ? view : "overview";
  const actors = row as HardwareRequest & { accepted_by?: Actor; issued_by?: Actor };
  const link = useCrossLink();
  const labels: Record<string, string> = { overview: t`Overview`, evidence: t`Evidence`, timeline: t`Timeline` };
  const tabs = ["overview", "evidence", ...(canViewAudit ? ["timeline"] : [])].map(key => {
    const url = new URL(window.location.href); url.searchParams.set("requestView", key);
    return { key, label: labels[key], href: url.pathname + url.search };
  });
  const next = nextStep(row);
  const pickupTime = (at: string) => formatDateTime(at, { dateStyle: "medium", timeStyle: "short", timeZone });
  return <div onClickCapture={event => {
    const anchor = (event.target as HTMLElement).closest('nav[aria-label="Page sections"] a');
    if (!anchor || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const next = new URL((anchor as HTMLAnchorElement).href).searchParams.get("requestView");
    if (next) { event.preventDefault(); event.stopPropagation(); onView(next); }
  }}><DetailLayout presentation="drawer" open onClose={onClose} drawerWidth={640}
    title={t`Request #${ph({ id: row.id })}`} identity={{ kind: "avatar", name: row.requester_display || row.requester_username, seed: row.requester_username }}
    status={<StatusBadge status={row.status} label={requestStatusLabel(row.status)} />} meta={[row.requester_display || row.requester_username,
      row.return_due_at ? <span><Trans>Due <RelativeTime date={row.return_due_at} inline /></Trans></span> : t`No due date set`]}
    actions={{ overflow: menu }} tabs={tabs} activeTab={active} state={{ status: "ready" }}
    main={active === "evidence" ? <RequestEvidence row={row} /> : active === "timeline" ? <RequestTimelineBlock requestId={row.id} /> : <div className="grid gap-6">
      {row.status === "cancelled" || row.status === "expired" ? <p className="rounded-xl border border-line p-4 text-sm text-muted">{row.status === "expired"
        ? t`Expired: it was not collected before the pickup deadline, so its items went back on the shelf.` : t`Cancelled before it was handed over.`}</p> : <StatusStepper status={row.status} />}
      {next ? <p className="rounded-xl border border-line bg-surface p-4 text-sm text-ink"><span className="font-semibold">{t`Next step:`}</span> {next}</p> : null}
      <section aria-label={t`Items`}><h2 className="title-panel mb-3">{t`Items`}</h2><div className="grid gap-3">{row.items.map(item => <ListRow key={item.id} title={item.product_name} href={item.product_id ? link("inventory", { item: item.product_id }) : undefined}
        meta={<>{item.storage_location ? t`Shelf: ${ph({ storageLocation: item.storage_location })} · ` : ""}{item.requires_asset_qr ? t`QR-tracked` : t`Quantity-tracked`}</>}
        right={<span className="tabular-nums">{item.issued_quantity !== item.accepted_quantity && ["issued", "partially_returned", "returned", "closed_with_issue"].includes(row.status)
          ? t`Issued ${ph({ issuedQuantity: formatNumber(item.issued_quantity) })} of ${ph({ acceptedQuantity: formatNumber(item.accepted_quantity) })} accepted`
          : <>{row.status === "pending_approval" ? item.requested_quantity : row.status === "accepted" ? item.accepted_quantity : item.issued_quantity} / {item.requested_quantity}</>}</span>} />)}</div></section>
      {row.status === "rejected" && row.rejection_reason ? <p className="rounded-xl border border-danger-line p-4 text-danger">{t`Rejected: ${ph({ rejectionReason: row.rejection_reason })}`}</p> : null}
      {row.items.some(item => item.damaged_quantity || item.missing_quantity || item.needs_fix_quantity) ? <div className="rounded-xl border border-danger-line p-4 text-danger"><h2 className="title-section">{t`Items needing attention`}</h2>
        {row.items.filter(item => item.damaged_quantity || item.missing_quantity || item.needs_fix_quantity).map(item => <p key={item.id}>{t`${ph({ productName: item.product_name })}: ${ph({ damagedQuantity: item.damaged_quantity })} damaged · ${ph({ missingQuantity: item.missing_quantity })} missing · ${ph({ needsFixQuantity: item.needs_fix_quantity })} to-fix`}</p>)}</div> : null}
      {extra}
      <LoanChargesPanel loan={row} />
      <LoanRepairsPanel loan={row} />
      {canSeeHistory && row.requester_id && row.makerspace_id
        ? <BorrowerHistoryToggle key={row.requester_id} makerspaceId={row.makerspace_id} userId={row.requester_id} /> : null}
    </div>}
    aside={active === "overview" ? <KeyValueCard items={[
      { label: t`Purpose`, value: <span className="break-words">{row.requested_for || t`No note`}</span> },
      { label: t`Contact`, value: <span className="break-words">{[row.requester_contact_email, row.requester_contact_phone].filter(Boolean).join(" · ") || t`No contact details`}</span> },
      ...(row.created_at ? [{ label: t`Requested`, value: <RelativeTime date={row.created_at} exact /> }] : []),
      { label: t`Box`, value: row.assigned_box_label || t`Not assigned` },
      ...(actors.accepted_by ? [{ label: t`Accepted by`, value: formatActor(actors.accepted_by) }] : []),
      ...(actors.issued_by ? [{ label: t`Issued by`, value: formatActor(actors.issued_by) }] : []),
      ...(row.return_reminder_sent_at ? [{ label: t`Reminder sent`, value: <RelativeTime date={row.return_reminder_sent_at} /> }] : []),
      ...(row.pickup_from ? [{ label: t`Collect from`, value: pickupTime(row.pickup_from) }] : []),
      ...(row.pickup_until ? [{ label: t`Pickup deadline`, value: pickupTime(row.pickup_until) }] : []),
    ]} /> : undefined}
    footer={{ primary, secondary: secondary ? [secondary] : [] }} />
  </div>;
}
/** DEEP-UX-1: one plain sentence saying what this request is waiting for. */
function nextStep(row: HardwareRequest) {
  const overdue = row.return_due_at && new Date(row.return_due_at).getTime() < Date.now();
  switch (row.status) {
    case "pending_approval": return t`Accept what you can lend, or reject it with a reason the borrower will see.`;
    case "accepted": return t`Fetch the items, then start the handover: scan the box and take an issue photo.`;
    case "issued": case "partially_returned": return overdue
      ? t`This loan is overdue. Contact the borrower, extend the due date or record the return.`
      : t`Record the return when the items come back, with a photo and a remark.`;
    case "closed_with_issue": return t`Closed with damaged or missing items. Check the charges and repairs below.`;
    default: return "";
  }
}
function formatActor(actor: Actor) { return actor.role ? `${actor.username} (${actor.role})` : actor.username; }
