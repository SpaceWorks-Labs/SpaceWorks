import { t } from "@lingui/core/macro";
import { defaultQueueOrdering } from "./requestQueueApi";
export const REQUEST_TABS = ["pending", "accepted", "active", "overdue", "history"] as const;
export type RequestTab = typeof REQUEST_TABS[number];
/** "all" stacks every queue the actor may see; the per-queue tabs stay the default. */
export type RequestView = RequestTab | "all";
export const requestTabLabels: Record<RequestView, string> = {
  pending: t`Pending review`, accepted: t`Ready for handover`, active: t`Active loans`, overdue: t`Overdue`, history: t`History`, all: t`All queues`,
};
/** DEEP-UX-1: what to do in each queue, shown under the page title. */
export const requestTabGuidance: Record<RequestView, string> = {
  pending: t`Review each request: accept what you can lend, or reject it with a reason.`,
  accepted: t`Fetch the items from the shelf, then hand them over with a box scan and an issue photo.`,
  active: t`Loans that are out. Record each return with a photo and a remark as items come back.`,
  overdue: t`Past their return date. Contact the borrower, extend the due date or record the return.`,
  history: t`Returned, closed, rejected, cancelled and expired requests, kept for the record.`,
  all: t`Every queue you can work in, newest first. Open a queue to page through it.`,
};
// Mirrors the list endpoints' own authority (hardware_requests/queue_views.py): pending-requests is
// scoped by ACCEPT_REQUEST, and accepted-requests, active-loans and request-history all by
// ISSUE_REQUEST. A tab the server would 404 is never shown, so a reviewer is not probed into errors.
const TAB_ACTIONS: Record<RequestTab, readonly string[]> = {
  pending: ["accept_request"],
  accepted: ["issue_request"],
  active: ["issue_request"],
  overdue: ["issue_request"],
  history: ["issue_request"],
};
/** Sort choices per queue; each value is in that endpoint's `ordering_fields`. */
export const requestTabSorts: Record<RequestView, readonly (readonly [string, string])[]> = {
  pending: [["-created_at", t`Newest`], ["created_at", t`Oldest`]],
  accepted: [["-created_at", t`Newest`], ["created_at", t`Oldest`]],
  active: [["return_due_at", t`Due first`], ["-return_due_at", t`Due last`], ["-created_at", t`Newest`]],
  overdue: [["return_due_at", t`Most overdue`], ["-return_due_at", t`Least overdue`]],
  history: [["-updated_at", t`Recently closed`], ["-created_at", t`Newest`], ["created_at", t`Oldest`]],
  all: [["-created_at", t`Newest`], ["created_at", t`Oldest`]],
};
/** The ordering a queue is actually sent: the chosen one when that queue offers it, else its own default. */
export function effectiveOrdering(tab: RequestTab, ordering: string) {
  return requestTabSorts[tab].some(([value]) => value === ordering) ? ordering : defaultQueueOrdering(tab);
}
export function visibleRequestTabs(guestOnly: boolean, actions: readonly string[] = [], isSuperadmin = false): RequestTab[] {
  return REQUEST_TABS.filter(tab => (tab !== "pending" || !guestOnly)
    && (isSuperadmin || TAB_ACTIONS[tab].some(action => actions.includes(action))));
}
/** Overdue is a narrowing of Active loans, so it is never probed for an id nor stacked in "all". */
export const distinctQueues = (tabs: RequestTab[]) => tabs.filter(tab => tab !== "overdue");
/** Read legacy links without rewriting them; only an explicit tab click canonicalises the URL. */
export function resolveRequestTab(values: Record<string, string>, visible: RequestTab[]): RequestView | "resolve-id" | undefined {
  if (values.queue === "all" && distinctQueues(visible).length > 1) return "all";
  if (values.queue) return visible.includes(values.queue as RequestTab) ? values.queue as RequestTab : visible[0];
  if (values.id) return "resolve-id";
  if (values.history === "true" && visible.includes("history")) return "history";
  const paged = REQUEST_TABS.filter(tab => Number(values[`${tab}Page`]) > 1);
  if (paged.length === 1 && visible.includes(paged[0])) return paged[0];
  return visible[0];
}
/** A tab click keeps search, item and date filters; it drops queue-only filters and a sort the target lacks. */
export function requestTabHref(pathname: string, search: string, tab: RequestView) {
  const params = new URLSearchParams(search);
  params.set("queue", tab); params.delete("history"); params.delete("request"); params.delete("requestView");
  params.delete("status"); params.delete("due");
  const ordering = params.get("ordering");
  if (ordering && !requestTabSorts[tab].some(([value]) => value === ordering)) params.delete("ordering");
  REQUEST_TABS.forEach(key => params.delete(`${key}Page`));
  return `${pathname}?${params}`;
}
