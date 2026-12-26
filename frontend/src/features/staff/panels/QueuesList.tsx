import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { ActionControl, EmptyState, ListRow, OverflowMenu, RelativeTime, StatusBadge, StatusPill, type Action } from "../../../components/ui";
import { requestStatusLabel } from "../../../components/ui/StatusStepper";
import { formatNumber } from "../../../lib/format";
import { remaining } from "../handover/HandoverItems";
import { issueBlockText } from "../handover/issueBlockText";
import type { HardwareRequest, RequestItem } from "./Queues";
import { RequestDetail } from "./RequestDetail";
import { LoanContextPanel } from "../loanContext/LoanContextPanel";
import type { Makerspace } from "./shared";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Whole days past due (persona-fx-lending F9); 0 while less than a day late. */
const overdueDays = (due: string) => Math.floor((Date.now() - new Date(due).getTime()) / 86_400_000);

// Only a request still holding hardware has a return deadline worth showing; a returned or closed one does not.
const OPEN_LOAN = new Set(["issued", "partially_returned"]);

function itemQuantityText(item: RequestItem, status: string) {
  const requested = formatNumber(item.requested_quantity);
  if (status === "accepted") {
    const accepted = formatNumber(item.accepted_quantity);
    return item.accepted_quantity === item.requested_quantity ? `×${accepted}` : t`×${accepted} of ${requested} requested`;
  }
  if (OPEN_LOAN.has(status)) {
    const out = Math.max(0, remaining(item));
    const quantity = formatNumber(out);
    const issued = formatNumber(item.issued_quantity);
    return out === item.issued_quantity ? t`×${quantity} out` : t`×${quantity} of ${issued} still out`;
  }
  if (status === "returned" || status === "closed_with_issue") {
    return t`×${ph({ returnedQuantity: formatNumber(item.returned_quantity) })} returned`;
  }
  return `×${requested}`;
}

/** "2 damaged · 1 missing" across the request, so problem loans stand out without opening each one. */
function itemFlags(row: HardwareRequest) {
  const sum = (key: "damaged_quantity" | "missing_quantity" | "needs_fix_quantity") => row.items.reduce((total, item) => total + (item[key] ?? 0), 0);
  const [damaged, missing, fix] = [sum("damaged_quantity"), sum("missing_quantity"), sum("needs_fix_quantity")];
  return [damaged ? t`${ph({ damaged })} damaged` : "", missing ? t`${ph({ missing })} missing` : "", fix ? t`${ph({ fix })} to fix` : ""].filter(Boolean).join(" · ");
}
/** Ready rows list where to fetch each item before the handover. */
function shelves(row: HardwareRequest) {
  return row.status === "accepted" ? [...new Set(row.items.map(item => item.storage_location).filter(Boolean))] : [];
}

export function RequestList({ makerspace, rows, canViewAudit = false, actions, primary, menu, reject, extra }: {
  makerspace?: Makerspace;
  rows: HardwareRequest[]; canViewAudit?: boolean; actions?: (row: HardwareRequest) => ReactNode;
  primary?: (row: HardwareRequest) => Action | undefined; menu?: (row: HardwareRequest) => Action[];
  reject?: (row: HardwareRequest) => Action; extra?: (row: HardwareRequest) => ReactNode;
}) {
  const [copyMessage, setCopyMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [params, setParams] = useSearchParams();
  const selected = params.get("request") || params.get("id");
  const detail = rows.find(row => String(row.id) === selected);
  const update = (patch: Record<string, string>) => setParams(current => {
    const next = new URLSearchParams(current);
    Object.entries(patch).forEach(([key, value]) => value ? next.set(key, value) : next.delete(key));
    return next;
  });
  const open = (row: HardwareRequest, requestView = "overview") => update({ request: String(row.id), requestView });
  const copyLink = async (row: HardwareRequest) => {
    try {
      if (!navigator.clipboard) throw new Error(t`Clipboard unavailable`);
      const url = new URL(window.location.href); url.searchParams.set("id", String(row.id));
      url.searchParams.delete("queue"); url.searchParams.delete("request"); url.searchParams.delete("requestView");
      await navigator.clipboard.writeText(url.toString());
      setCopyMessage({ text: t`Request link copied.`, error: false });
    } catch { setCopyMessage({ text: t`Couldn't copy the link. Try again from the request menu.`, error: true }); }
  };
  if (!rows.length) return <EmptyState message={t`No requests here yet. Choose another queue to keep going.`} />;
  return <div className="grid gap-3">{copyMessage ? copyMessage.error ? <p role="alert" className="text-sm text-danger">{copyMessage.text}</p>
    : <LiveStatus className="text-sm text-muted">{copyMessage.text}</LiveStatus> : null}{rows.map(row => {
    const next = primary?.(row);
    const pending = row.status === "pending_approval";
    const flags = itemFlags(row);
    const shelf = shelves(row);
    const identity = !pending && row.return_due_at ? { kind: "date" as const, date: row.return_due_at }
      : { kind: "avatar" as const, name: row.requester_display || row.requester_username, seed: row.requester_username };
    const overflow: Action[] = [
      { label: pending ? t`Review details` : t`View details`, onClick: () => open(row) }, ...(pending && reject ? [reject(row)] : []), ...(menu?.(row) ?? []),
      ...(canViewAudit ? [{ label: t`View timeline`, onClick: () => open(row, "timeline") }] : []),
      ...(row.issue_evidence_id || row.return_evidence_ids?.length ? [{ label: t`View photos`, onClick: () => open(row, "evidence") }] : []),
      { label: t`Copy link`, onClick: () => { void copyLink(row); } },
    ];
    return <article key={row.id} aria-label={t`Request #${ph({ id: row.id })}`}>
      <ListRow title={row.requester_display || row.requester_username} identity={identity} onClick={() => open(row)}
        meta={<><span>#{row.id} · {plural(ph({ itemsCount: row.items.length }), { one: "# item", other: "# items" })} · {row.items.slice(0, 2).map(item => `${item.product_name} ${itemQuantityText(item, row.status)}`).join(", ")}{row.items.length > 2 ? t` · +${ph({ itemsCount: row.items.length - 2 })} more` : ""}</span>
          {row.requested_for ? <span className="mt-1 block break-words">{row.requested_for}</span> : null}
          {row.issue_blocked_reason ? <span className="mt-1 block break-words text-danger">{issueBlockText(row.issue_blocked_reason)}</span> : null}
          {shelf.length ? <span className="mt-1 block break-words">{t`Shelf: ${ph({ shelf: shelf.join(", ") })}`}</span> : null}
          {row.rejection_reason ? <span className="mt-1 block break-words">{t`Rejected: ${ph({ rejectionReason: row.rejection_reason })}`}</span> : null}
          {row.status === "accepted" && row.pickup_until ? <span className="mt-1 block"><Trans>Collect by <RelativeTime inline date={row.pickup_until} /></Trans></span> : null}
          {row.return_due_at && OPEN_LOAN.has(row.status) ? <span className="mt-1 block">{overdueDays(row.return_due_at) > 0
            ? plural(ph({ overdueDays: overdueDays(row.return_due_at) }), { one: "# day overdue", other: "# days overdue" })
            : (new Date(row.return_due_at).getTime() < Date.now() ? <Trans>Overdue · <RelativeTime inline date={row.return_due_at} /></Trans>
              : <Trans>Due <RelativeTime inline date={row.return_due_at} /></Trans>)}
            {row.requester_contact_phone && !row.requester_contact_phone.includes("•") && overdueDays(row.return_due_at) > 0 ? <> · <a className="underline" href={`tel:${row.requester_contact_phone}`}>{row.requester_contact_phone}</a></> : null}</span> : null}</>}
        right={<div className="flex flex-wrap items-center gap-2"><StatusBadge status={row.status} label={requestStatusLabel(row.status)} />
          {flags ? <StatusPill tone="danger" label={flags} /> : null}
          {next ? <ActionControl primary action={{ ...next, label: row.status === "issued" || row.status === "partially_returned" ? t`Return` : next.label }} />
            : pending ? <ActionControl action={{ label: t`Review`, onClick: () => open(row) }} /> : null}
          {extra?.(row)}{actions?.(row)}<OverflowMenu label={t`More actions for request #${ph({ id: row.id })}`} actions={overflow} /></div>} />
    </article>;
  })}
    {detail ? <RequestDetail row={detail} timeZone={makerspace?.timezone} canViewAudit={canViewAudit} primary={primary?.(detail)} secondary={reject?.(detail)}
      menu={menu?.(detail)} extra={<>{extra?.(detail)}{makerspace ? <LoanContextPanel tenant={makerspace.id} request={detail.id} modules={makerspace.enabled_modules} unavailable={makerspace.unavailable_apps} /> : null}</>} view={params.get("requestView") ?? "overview"}
      onView={view => update({ requestView: view })} onClose={() => update({ request: "", id: "", requestView: "", queue: params.get("queue") || (detail.status === "pending_approval" ? "pending" : detail.status === "accepted" ? "accepted" : ["issued", "partially_returned"].includes(detail.status) ? "active" : "history") })} /> : null}
  </div>;
}
