import { usePaginatedQuery } from "../../../lib/usePaginatedQuery";
import type { HardwareRequest } from "./RequestQueues";

/**
 * DEEP-UX-1: one reusable, filterable query per request queue. The Requests page and any hub
 * that lists requests (DEEP-UX-5) call `useRequestQueue` with filters as plain props; the key
 * always starts `[prefix, makerspaceId]`, so every accept / issue / return / renew invalidation
 * (QueuesInvalidation.ts) refreshes filtered views too. "overdue" is the active-loans endpoint
 * with `overdue=true`, under the same "active" prefix, so a return clears it from both lists.
 */
export type RequestQueue = "pending" | "accepted" | "active" | "overdue" | "history";
export type RequestQueueFilters = {
  /** One status inside the queue (QUEUE_STATUSES); the server refuses any other. */
  status?: string;
  /** Inventory product id: only requests that include this item. */
  product?: string;
  /** Requested on/after and on/before, as YYYY-MM-DD local dates. */
  createdAfter?: string;
  createdBefore?: string;
  /** Open loans only: due back "today" or "soon" (the dashboard's windows). */
  due?: "" | "today" | "soon";
};

const QUEUES: Record<RequestQueue, { prefix: string; endpoint: string; fixed?: Record<string, string>; ordering: string }> = {
  pending: { prefix: "pending", endpoint: "pending-requests", ordering: "-created_at" },
  accepted: { prefix: "accepted", endpoint: "accepted-requests", ordering: "-created_at" },
  active: { prefix: "active", endpoint: "active-loans", ordering: "return_due_at" },
  overdue: { prefix: "active", endpoint: "active-loans", fixed: { overdue: "true" }, ordering: "return_due_at" },
  history: { prefix: "request-history", endpoint: "request-history", ordering: "-updated_at" },
};

/** The statuses each queue may be narrowed to (mirrors `queue_statuses` in queue_views.py). */
export const QUEUE_STATUSES: Record<RequestQueue, readonly string[]> = {
  pending: [], accepted: [],
  active: ["issued", "partially_returned"], overdue: ["issued", "partially_returned"],
  history: ["returned", "closed_with_issue", "rejected", "cancelled", "expired"],
};

/** Only open loans carry a return deadline worth filtering on. */
export const queueHasDueDates = (queue: RequestQueue) => queue === "active" || queue === "overdue";
export const defaultQueueOrdering = (queue: RequestQueue) => QUEUES[queue].ordering;

/** The query string a queue sends for these filters; filters a queue cannot take are dropped. */
export function requestQueueQuery(queue: RequestQueue, filters: RequestQueueFilters = {}) {
  const params = new URLSearchParams(QUEUES[queue].fixed);
  if (filters.status && QUEUE_STATUSES[queue].includes(filters.status)) params.set("status", filters.status);
  if (filters.product && /^[1-9]\d*$/.test(filters.product)) params.set("product", filters.product);
  if (filters.createdAfter) params.set("created_after", filters.createdAfter);
  if (filters.createdBefore) params.set("created_before", filters.createdBefore);
  if (filters.due && queueHasDueDates(queue)) params.set("due", filters.due);
  return params.toString();
}

export function useRequestQueue(makerspaceId: number, queue: RequestQueue, filters: RequestQueueFilters = {}, options: {
  page?: number; onPageChange?: (page: number) => void; search?: string; ordering?: string; id?: string; enabled?: boolean;
} = {}) {
  const config = QUEUES[queue];
  const query = requestQueueQuery(queue, filters);
  const path = `/admin/makerspace/${makerspaceId}/${config.endpoint}${query ? `?${query}` : ""}`;
  return usePaginatedQuery<HardwareRequest>({
    key: [config.prefix, makerspaceId, query], path, page: options.page, onPageChange: options.onPageChange,
    search: options.search, ordering: options.ordering, id: options.id, enabled: options.enabled,
    resetKey: `${makerspaceId}:${query}`,
  });
}

/**
 * The stable deep link to one request: the console's Requests tab with `?id=`, which finds the
 * request in whichever queue holds it and opens its detail. Pass `useCrossLink()` (or
 * `useStaffHref()`) so the link stays in the viewer's own console and space.
 */
export function requestDetailHref(link: (tab: string, query?: Record<string, string | number>) => string | undefined, id: number) {
  return link("requests", { id });
}
