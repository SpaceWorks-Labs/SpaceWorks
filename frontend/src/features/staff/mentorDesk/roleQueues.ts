import { t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../../lib/api/sessionContext";

/**
 * Contributor (volunteer, mentor, judge, …) application queues. Each is a server-side `?state=`
 * filter on the staff `/roles/` list, which answers `state_counts` so each queue shows its size.
 * Reusable outside the event drawer: the Requests hub calls `useProgrammeList(scope, 'admin',
 * '/roles/', page, false, true, { state: ROLE_QUEUES[0].states.join(',') })`.
 */
export const ROLE_QUEUES = [
  { key: "to_approve", states: ["applied", "proposed"] },
  { key: "approved", states: ["approved"] },
  { key: "closed", states: ["declined", "withdrawn", "revoked", "completed"] },
  // "All" leaves out unsubmitted drafts, which are the member's own work in progress.
  { key: "all", states: ["proposed", "applied", "approved", "declined", "withdrawn", "revoked", "completed"] },
] as const;
export type RoleQueue = typeof ROLE_QUEUES[number]["key"];

export const isRoleQueue = (value: string | null): value is RoleQueue => ROLE_QUEUES.some(queue => queue.key === value);

export function roleQueueCount(counts: Record<string, number> | undefined, key: RoleQueue) {
  if (!counts) return undefined;
  const states: readonly string[] = ROLE_QUEUES.find(queue => queue.key === key)!.states;
  return states.reduce((sum, state) => sum + (counts[state] ?? 0), 0);
}

export function roleQueueLabel(key: RoleQueue): string {
  switch (key) {
    case "to_approve": return t`To approve`;
    case "approved": return t`Approved`;
    case "closed": return t`Declined or ended`;
    case "all": return t`All`;
  }
}

export function roleQueueEmpty(key: RoleQueue): string {
  switch (key) {
    case "to_approve": return t`No contributor applications are waiting for approval.`;
    case "approved": return t`Nobody has been approved yet.`;
    case "closed": return t`No applications were declined, withdrawn or ended.`;
    case "all": return t`No contributor records yet.`;
  }
}

/** Stable link to an event's Volunteers section on a queue. */
export const roleQueueHref = (eventId: number, queue: RoleQueue = "to_approve") =>
  consoleSessionHref(`/admin/events?event=${eventId}&eventTab=volunteers&roleQueue=${queue}`);
