import { t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { staffTabPath } from "../staff/staffTabs";
import type { ActiveLoan } from "../staff/panels/ScannerPanelTypes";

export type ScannedLabel = { target: Record<string, string | number>; allowed_actions: string[]; active_loan?: ActiveLoan | null };

/**
 * Where the staff console does what this label allows (screens-09 F20): the scanned thing itself when the console has
 * a link to it, else the console's scanner. `checkout` is the borrower's own step on their phone, so it has no link.
 */
export function scannerConsoleLinks({ target, allowed_actions, active_loan }: ScannedLabel) {
  const path = (tab: string, query = "") => consoleSessionHref(`${staffTabPath(tab, false)}${query}`);
  const itemId = target.type === "asset" ? target.product_id : target.id;
  const page = target.type === "box" ? path("containers", `?container=${target.id}`) : path("inventory", `?item=${itemId}`);
  const back = active_loan?.loan_id && active_loan.source !== "reviewed" ? path("direct", `?loan=${active_loan.loan_id}`)
    : active_loan ? path("requests", `?request=${active_loan.request_id}`) : path("direct");
  const links: Record<string, { label: string; href: string }> = {
    view: { label: target.type === "box" ? t`Open this container` : t`Open this item`, href: page },
    return: { label: t`Record return`, href: back },
    direct_handout: { label: t`Hand it out`, href: path("direct") },
    move_container: { label: t`Move container`, href: page },
    contents: { label: t`Container contents`, href: `${page}&containerTab=contents` },
    record_scan: { label: t`Record or revoke in the console scanner`, href: path("scanner") },
    revoke: { label: t`Record or revoke in the console scanner`, href: path("scanner") },
  };
  const allowed = new Set([...allowed_actions, ...(active_loan ? ["return"] : [])]);
  const seen = new Set<string>();
  return Object.entries(links).filter(([action, { href }]) => allowed.has(action) && !seen.has(href) && Boolean(seen.add(href)))
    .map(([action, link]) => ({ action, ...link }));
}
