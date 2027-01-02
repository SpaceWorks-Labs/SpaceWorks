import { ph, t } from "@lingui/core/macro";
import { Link, useLocation } from "react-router-dom";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import { useContext } from "react";
import { formatDate, knownZone, otherZone } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";
import { staffPathState, staffTabPath } from "../staffTabs";
import type { ActiveLoan } from "./ScannerPanelTypes";

/** persona-fx-lending F5: who holds the scanned box or unit, with the way to take it back. */
export function ScannerActiveLoan({ loan }: { loan: ActiveLoan }) {
  const { pathname } = useLocation();
  const guest = pathname.startsWith("/guest-admin");
  const slug = staffPathState(pathname, guest).makerspaceSlug || null;
  // The due day is the space's (decision 2306): near midnight the reader's calendar can show another day.
  const zone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  // Named when the reader is elsewhere, so the day reads as the space's (space-clock-r2 F5).
  const due = loan.due_at ? formatDate(loan.due_at, { year: "numeric", month: "short", day: "numeric", timeZone: zone,
    timeZoneName: otherZone(zone) ? "short" : undefined }) : "";
  // persona-fx-lending-r2 F5: each loan goes back through its own return surface. A direct handout and a self-checkout
  // loan are both returned by staff from the Direct handouts row (decision 2177, persona-fx-lending-r3 F3).
  const href = (loan.source === "direct" || loan.source === "self_checkout") && loan.loan_id
    ? `${staffTabPath("direct", guest, slug)}?loan=${loan.loan_id}`
    : `${staffTabPath("requests", guest, slug)}?request=${loan.request_id}`;
  return <div className="mt-3 rounded-md border border-line bg-bg p-3 text-sm">
    <p className="font-semibold text-ink [overflow-wrap:anywhere]">{t`On loan to ${ph({ borrowerDisplay: loan.borrower_display })}`}</p>
    <p className="text-muted">{due ? t`Request #${ph({ requestId: loan.request_id })} · due ${due}` : t`Request #${ph({ requestId: loan.request_id })}`}</p>
    <Link className="desk-button mt-2 w-fit" to={consoleSessionHref(href)}>{t`Record return`}</Link>
  </div>;
}
