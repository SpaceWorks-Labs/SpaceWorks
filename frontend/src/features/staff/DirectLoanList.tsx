import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useContext, useState } from "react";

import { staffRequest } from "../../lib/api";
import { evidenceErrorText } from "./evidenceUi";
import { ListRow, OverflowMenu, RelativeTime, StatusPill } from "../../components/ui";
import { requestStatusLabel } from "../../components/ui/StatusStepper";
import { LoanChargesDisclosure } from "./loanCharges/LoanChargesPanel";
import { LoanContextPanel } from "./loanContext/LoanContextPanel";
import { LoanRepairsPanel } from "./loanRepairs/LoanRepairsPanel";
import { StaffListContext } from "./StaffListContext";
import { capabilityOn } from "../../lib/features";
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";

export type DirectLoan = {
  has_kit_checklist?: boolean;
  id: number;
  /** `admin_direct` or `public_self_checkout`: staff return both from this list (persona-fx-lending-r3 F3). */
  source?: string;
  request_id?: number;
  public_token: string;
  status: string;
  target_label: string;
  container_label?: string | null;
  due_at: string | null;
  issued_by: { username: string; role: string } | null;
  issue_evidence_id?: number | null;
  return_evidence_id?: number | null;
  return_notes?: string;
  return_scan_required?: boolean;
  items: { product_name: string; quantity: number }[];
  return_items?: DirectLoanReturnItem[];
};

export type DirectLoanReturnItem = {
  item_id: number;
  product_name: string;
  remaining_quantity: number;
  tracking_mode: string;
  assets: { asset_id: number; asset_tag: string }[];
};

function itemSummary(loan: DirectLoan) {
  const issued = new Map<string, number>();
  for (const item of loan.items) issued.set(item.product_name, (issued.get(item.product_name) ?? 0) + item.quantity);
  if (!loan.return_items || loan.status === "returned") {
    return Array.from(issued, ([name, quantity]) => t`${name} × ${quantity} issued`).join(", ");
  }
  const outstanding = new Map<string, number>();
  for (const item of loan.return_items) {
    outstanding.set(item.product_name, (outstanding.get(item.product_name) ?? 0) + item.remaining_quantity);
  }
  return Array.from(issued, ([name, quantity]) => {
    const remaining = outstanding.get(name) ?? 0;
    return t`${name} × ${remaining} out (${quantity} issued)`;
  }).join(", ");
}

export function DirectLoanList({
  loans,
  onReturn,
  makerspaceId, modules, unavailable,
}: {
  loans: DirectLoan[];
  onReturn: (loan: DirectLoan) => void;
  makerspaceId?: number; modules?: string[]; unavailable?: string[];
}) {
  const [contextLoanId, setContextLoanId] = useState<number | null>(null);
  // A damaged direct-handout return goes to repairs from here, as a reviewed loan does from its detail.
  const { makerspace } = useContext(StaffListContext);
  const repairsOn = Boolean(makerspace && makerspace.id === makerspaceId && capabilityOn(makerspace, "inventory.repairs"));
  const [repairsLoanId, setRepairsLoanId] = useState<number | null>(null);
  // Same domains LoanContextPanel renders; no toggle that can only open an empty panel.
  const contextOn = ["events", "bookings"].some(key => modules?.includes(key) && !unavailable?.includes(key));
  const [evidenceError, setEvidenceError] = useState<{ loanId: number; message: string } | null>(null);
  const openEvidence = async (loanId: number, evidenceId: number) => {
    setEvidenceError(null);
    // P5-F6: the tab is opened inside the click, before any await, or phone browsers block it silently.
    const tab = window.open("", "_blank");
    if (!tab) {
      setEvidenceError({ loanId, message: t`The photo could not open in a new tab. Allow pop-ups for this site and try again.` });
      return;
    }
    tab.opener = null;
    try {
      const res = await staffRequest<{ url: string }>(`/admin/evidence/${evidenceId}`);
      tab.location.href = requireUrl(safeStorageUrl(res.url), t`The download address is invalid.`);
    } catch (error) {
      tab.close();
      setEvidenceError({
        loanId,
        message: evidenceErrorText(error),
      });
    }
  };
  return <div className="grid gap-3">{loans.map(loan => <div key={loan.id}><ListRow title={loan.target_label}
    identity={loan.due_at ? { kind: "date", date: loan.due_at } : { kind: "avatar", name: loan.target_label, seed: String(loan.id) }}
    meta={<span className="grid gap-2">
      <span className="flex flex-wrap items-center gap-2"><StatusPill label={loan.status === "checked_out" ? t`Lent` : loan.status === "returned" ? t`Returned` : requestStatusLabel(loan.status)} tone={loan.status === "returned" ? "success" : loan.status === "checked_out" ? "accent" : "neutral"} />
        {loan.source === "public_self_checkout" ? <StatusPill label={t({ id: "direct_loans.source_self_checkout", message: "Self-checkout" })} tone="neutral" /> : null}
        {loan.due_at && loan.status === "checked_out" ? <span><Trans>Due <RelativeTime inline date={loan.due_at} /></Trans></span> : null}
      </span>
      <span>{t`Handout #${ph({ loanId: loan.id })} · ${ph({ itemSummary: itemSummary(loan) })}`}{loan.container_label ? t` · In ${ph({ containerLabel: loan.container_label })}` : ""}{loan.issued_by ? t` · by ${ph({ issuedByUsername: loan.issued_by.username })}` : ""}</span>
      {loan.status !== "checked_out" && loan.return_notes ? <span className="break-words">{loan.return_notes}</span> : null}
      {evidenceError?.loanId === loan.id ? <span className="text-danger" role="alert">{evidenceError.message}</span> : null}
      {makerspaceId && loan.request_id ? <LoanChargesDisclosure makerspaceId={makerspaceId} requestId={loan.request_id} /> : null}
    </span>}
    right={<div className="flex flex-wrap items-center gap-2">
      {contextOn && makerspaceId && loan.request_id ? <button type="button" className="desk-button" aria-expanded={contextLoanId === loan.id} aria-controls={`loan-context-${loan.id}`} onClick={() => setContextLoanId(contextLoanId === loan.id ? null : loan.id)}>{t`Context`}</button> : null}
      {loan.status === "checked_out" ? <button className="desk-button" onClick={() => onReturn(loan)}>{t`Return`}</button> : null}
      <OverflowMenu label={t`More actions for handout ${ph({ loanId: loan.id })}`} actions={[
        ...(loan.issue_evidence_id ? [{ label: t`View issue photo`, onClick: () => void openEvidence(loan.id, loan.issue_evidence_id as number) }] : []),
        ...(loan.status !== "checked_out" && loan.return_evidence_id ? [{ label: t`View return photo`, onClick: () => void openEvidence(loan.id, loan.return_evidence_id as number) }] : []),
        ...(repairsOn && loan.status === "returned" && loan.request_id ? [{ label: repairsLoanId === loan.id ? t`Hide repairs` : t`Repairs`, onClick: () => setRepairsLoanId(repairsLoanId === loan.id ? null : loan.id) }] : []),
      ]} />
    </div>} /><div id={`loan-context-${loan.id}`}>{contextOn && contextLoanId === loan.id && makerspaceId && loan.request_id ? <LoanContextPanel tenant={makerspaceId} request={loan.request_id} modules={modules} unavailable={unavailable} /> : null}</div>
    {repairsOn && repairsLoanId === loan.id && makerspaceId && loan.request_id ? <div className="mt-2"><LoanRepairsPanel loan={{ id: loan.request_id, status: loan.status, makerspace_id: makerspaceId }} showEmpty /></div> : null}</div>)}</div>;
}
