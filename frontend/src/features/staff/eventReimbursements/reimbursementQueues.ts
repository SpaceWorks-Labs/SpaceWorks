import { t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../../lib/api/sessionContext";

/**
 * Travel-support queues. Each queue is a server-side `?state=` filter on the request or claim list,
 * which answers `state_counts` (rows per state before the filter) so each tab shows its size.
 * Reusable outside the event drawer (the cross-domain Requests hub reads `useRequestQueue` /
 * `useClaimQueue` from `./api` with these state lists).
 */
export const REQUEST_QUEUES = [
  { key: "to_decide", states: ["requested"] },
  { key: "waitlisted", states: ["waitlisted"] },
  { key: "awarded", states: ["awarded"] },
  { key: "closed", states: ["declined", "withdrawn", "expired"] },
  { key: "all", states: [] },
] as const;
export const CLAIM_QUEUES = [
  { key: "to_review", states: ["submitted", "under_review"] },
  { key: "needs_info", states: ["returned_for_info"] },
  { key: "decided", states: ["approved", "partially_approved", "rejected"] },
  { key: "closed", states: ["withdrawn", "expired"] },
  { key: "all", states: [] },
] as const;
export type RequestQueue = typeof REQUEST_QUEUES[number]["key"];
export type ClaimQueue = typeof CLAIM_QUEUES[number]["key"];
type QueueList = readonly { key: string; states: readonly string[] }[];

export const statesOf = (queues: QueueList, key: string): readonly string[] => queues.find(queue => queue.key === key)?.states ?? [];
export const isQueue = <K extends string>(queues: readonly { key: K }[], value: string | null): value is K => queues.some(queue => queue.key === value);

export function queueCount(queues: QueueList, counts: Record<string, number> | undefined, key: string) {
  if (!counts) return undefined;
  const states = statesOf(queues, key);
  return (states.length ? states : Object.keys(counts)).reduce((sum, state) => sum + (counts[state] ?? 0), 0);
}

export function requestQueueLabel(key: RequestQueue): string {
  switch (key) {
    case "to_decide": return t`To decide`;
    case "waitlisted": return t`Waitlisted`;
    case "awarded": return t`Awarded`;
    case "closed": return t`Declined or closed`;
    case "all": return t`All`;
  }
}
export function requestQueueEmpty(key: RequestQueue): string {
  switch (key) {
    case "to_decide": return t`No support requests are waiting for a decision.`;
    case "waitlisted": return t`No support requests are on the waitlist.`;
    case "awarded": return t`No awards have been offered yet.`;
    case "closed": return t`No requests were declined, withdrawn or expired.`;
    case "all": return t`No support requests yet.`;
  }
}
export function claimQueueLabel(key: ClaimQueue): string {
  switch (key) {
    case "to_review": return t`To review`;
    case "needs_info": return t`Waiting on claimant`;
    case "decided": return t`Decided`;
    case "closed": return t`Withdrawn or expired`;
    case "all": return t`All`;
  }
}
export function claimQueueEmpty(key: ClaimQueue): string {
  switch (key) {
    case "to_review": return t`No claims are waiting for review.`;
    case "needs_info": return t`No claimant owes more information.`;
    case "decided": return t`No claims have been decided yet.`;
    case "closed": return t`No claims were withdrawn or expired.`;
    case "all": return t`No claims yet.`;
  }
}

/** Stable deep links into the event drawer's Travel support section. */
export function supportHref(eventId: number, view: "requests" | "claims", queue?: string, claimId?: number) {
  const params = new URLSearchParams({ event: String(eventId), eventTab: "reimbursements", support: claimId ? "claim" : view });
  if (queue) params.set(view === "claims" ? "claimQueue" : "requestQueue", queue);
  if (claimId) params.set("claim", String(claimId));
  return consoleSessionHref(`/admin/events?${params}`);
}
