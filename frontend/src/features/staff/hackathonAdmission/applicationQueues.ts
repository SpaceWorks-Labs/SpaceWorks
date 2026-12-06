import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import type { Page } from "../../events/hackathonAdmission/types";
import { sessionScope } from "../eventProgramme/sessionScope";
import type { ReviewApplication } from "./types";

/**
 * Staff application queues. Each queue is a server-side `?state=` filter on the applications list,
 * and the list answers `state_counts` over everything the caller may see, so every tab shows its size.
 * Reusable outside the event drawer (the cross-domain Requests hub reads `useApplicationQueue`).
 */
export const APPLICATION_QUEUES = [
  { key: "new", states: ["submitted"] },
  { key: "offered", states: ["offered"] },
  { key: "waitlisted", states: ["waitlisted"] },
  { key: "confirmed", states: ["confirmed"] },
  { key: "rejected", states: ["rejected"] },
  { key: "closed", states: ["declined", "expired", "withdrawn"] },
  { key: "all", states: [] },
] as const;
export type ApplicationQueue = typeof APPLICATION_QUEUES[number]["key"];
export const DEFAULT_APPLICATION_QUEUE: ApplicationQueue = "new";

export function isApplicationQueue(value: string | null): value is ApplicationQueue {
  return APPLICATION_QUEUES.some(queue => queue.key === value);
}

export function applicationQueueLabel(queue: ApplicationQueue): string {
  switch (queue) {
    case "new": return t`New`;
    case "offered": return t`Offered`;
    case "waitlisted": return t`Waitlisted`;
    case "confirmed": return t`Confirmed`;
    case "rejected": return t`Not selected`;
    case "closed": return t`Declined or expired`;
    case "all": return t`All`;
  }
}

/** What an empty queue means, and what to do next. */
export function applicationQueueEmpty(queue: ApplicationQueue): string {
  switch (queue) {
    case "new": return t`No applications are waiting for a decision.`;
    case "offered": return t`No offers are waiting for an RSVP.`;
    case "waitlisted": return t`Nobody is on the waitlist.`;
    case "confirmed": return t`Nobody has confirmed a place yet.`;
    case "rejected": return t`Nobody has been turned down.`;
    case "closed": return t`No offers were declined, expired or withdrawn.`;
    case "all": return t`Applications will appear here after participants submit.`;
  }
}

export type ApplicationQueuePage = Page<ReviewApplication> & { state_counts?: Record<string, number> };

export function applicationQueueCount(counts: Record<string, number> | undefined, queue: ApplicationQueue) {
  if (!counts) return undefined;
  const states = APPLICATION_QUEUES.find(row => row.key === queue)!.states;
  return (states.length ? states : Object.keys(counts)).reduce((sum, state) => sum + (counts[state] ?? 0), 0);
}

export function applicationQueueKey(makerspaceId: number, eventId: number, queue: ApplicationQueue, page: number) {
  // Prefixed by the admission key so every admission command's invalidation refreshes the queues.
  return ["staff-event-admission", eventId, ...sessionScope(), "applications", makerspaceId, queue, page] as const;
}

export function useApplicationQueue({ makerspaceId, eventId, queue, page = 1, enabled = true }: {
  makerspaceId: number; eventId: number; queue: ApplicationQueue; page?: number; enabled?: boolean;
}) {
  const states = APPLICATION_QUEUES.find(row => row.key === queue)!.states;
  const params = new URLSearchParams({ page: String(page) });
  if (states.length) params.set("state", states.join(","));
  return useQuery({
    queryKey: applicationQueueKey(makerspaceId, eventId, queue, page), enabled,
    queryFn: () => staffRequest<ApplicationQueuePage>(`/admin/events/${eventId}/applications/?${params}`),
    staleTime: 0, gcTime: 0, retry: false,
  });
}

/** Stable deep link: the event drawer's Applications section, on a queue, optionally on one review. */
export function applicationQueueHref(eventId: number, queue: ApplicationQueue = DEFAULT_APPLICATION_QUEUE, reviewId?: number) {
  const params = new URLSearchParams({ event: String(eventId), eventTab: "applications", applicationQueue: queue });
  if (reviewId) params.set("applicationReview", String(reviewId));
  return consoleSessionHref(`/admin/events?${params}`);
}
