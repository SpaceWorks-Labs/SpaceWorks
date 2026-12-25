import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { staffRequest } from "../../lib/api";
import type { AttentionLink } from "../staff/panels/dashboardAreas/attention";
import { actionInvalidationScope, invalidateRequestQueues } from "../staff/panels/QueuesInvalidation";
import { toast } from "../../components/ui/toastStore";
import { decisionLabel, typeLabel } from "./requestsHubLabels";

/** Hand-typed until the integrator regenerates the OpenAPI client (operations/serializers_requests_hub.py). */
export type HubPerson = { id: number | null; name: string }; // no id: staff of another unit
export type HubRow = {
  type: string; area: string; /** Text: an integer, or a UUID for event payouts. */ id: string; title: string; subtitle: string; status: string; created_at: string;
  due_at: string | null; overdue: boolean; requester: HubPerson | null; assignee: HubPerson | null; link: AttentionLink;
  quick_actions: string[];
  /** Event registrations only: approving sends it, so nobody approves an entry that changed unread (decision 2359). */
  version?: number | null;
  /** The person filled in a form; `link` opens the page that shows it. */
  has_answers?: boolean;
};
export type HubType = { key: string; area: string; pending: number; matching: number; statuses: string[];
  has_assignee: boolean; has_due: boolean };
export type RequestsHub = { count: number; next: string | null; previous: string | null; page: number; page_size: number;
  results: HubRow[]; types: HubType[]; total: number; errors: string[] };

/** URL list state of the page; every key is also an API query parameter. */
export type HubFilters = { type: string; status: string; q: string; requester: string; assigned: string; overdue: string;
  created_after: string; created_before: string; ordering: string; page: string };
export const NO_HUB_FILTERS: HubFilters = { type: "", status: "", q: "", requester: "", assigned: "", overdue: "",
  created_after: "", created_before: "", ordering: "", page: "1" };

// Every hub read sits under one prefix that carries the space id, so a decision anywhere invalidates them all.
export const requestsHubKeys = {
  all: (makerspaceId: number) => ["requests-hub", makerspaceId] as const,
  list: (makerspaceId: number, filters: HubFilters) => ["requests-hub", makerspaceId, "list", filters] as const,
  total: (makerspaceId: number) => ["requests-hub", makerspaceId, "total"] as const,
};

const base = (makerspaceId: number) => `/admin/makerspace/${makerspaceId}/requests-hub`;

function queryString(filters: HubFilters) {
  return new URLSearchParams(Object.entries(filters).filter(([key, value]) => value && !(key === "page" && value === "1"))).toString();
}

export function useRequestsHub(makerspaceId: number, filters: HubFilters) {
  return useQuery({
    queryKey: requestsHubKeys.list(makerspaceId, filters),
    queryFn: ({ signal }) => {
      const query = queryString(filters);
      return staffRequest<RequestsHub>(query ? `${base(makerspaceId)}?${query}` : base(makerspaceId), { signal });
    },
    placeholderData: previous => previous,
  });
}

/** The nav badge: counts only, no rows. `enabled` lets the shell skip it for roles with no hub. */
export function useRequestsHubTotal(makerspaceId: number | null | undefined, enabled = true) {
  return useQuery({
    queryKey: requestsHubKeys.total(makerspaceId ?? 0),
    queryFn: ({ signal }) => staffRequest<RequestsHub>(`${base(makerspaceId ?? 0)}?view=counts`, { signal }),
    enabled: enabled && Boolean(makerspaceId),
    select: data => data.total,
    staleTime: 30_000,
  });
}

/**
 * Inline decisions reuse the types' existing all-or-nothing bulk routes (decision 242 / U5) with one id, so the
 * hub adds no decision endpoint and every decision keeps its route's authority, audit row and refusal copy.
 */
export const QUICK_ROUTES: Record<string, (makerspaceId: number, decision: string) => string> = {
  loan_request: (_space, decision) => `/admin/bulk/requests/${decision}`,
  booking: (_space, decision) => `/admin/bulk/bookings/${decision}`,
  event_registration: (_space, decision) => `/admin/bulk/event-registrations/${decision}`,
  refund_case: (space, decision) => `/admin/makerspaces/${space}/refund-cases/bulk/${decision}`,
};
/** Decisions whose bulk route refuses an empty `reason`. */
export const NEEDS_REASON = new Set(["reject", "decline"]);

export function useQuickDecision(makerspaceId: number) {
  const client = useQueryClient();
  const deciding = useRef(false);
  const mutation = useMutation({
    mutationFn: ({ row, decision, reason }: { row: HubRow; decision: string; reason: string }) => {
      const route = QUICK_ROUTES[row.type];
      if (!route) throw new Error(t`No inline decision for this type.`);
      return staffRequest<{ decided: number; ids: number[] }>(route(makerspaceId, decision),
        { method: "POST", body: JSON.stringify({ ids: [Number(row.id)], reason,
          ...(decision === "approve" && row.version ? { versions: { [row.id]: row.version } } : {}) }) });
    },
    // Hook-level, not per call: the decided row leaves the list and unmounts during the refetch, and
    // TanStack Query never runs a call's own callbacks once its component is gone.
    onSuccess: (_data, { row, decision }) => {
      toast(t`${ph({ decisionLabel: decisionLabel(decision) })}: ${ph({ title: row.title || typeLabel(row.type) })}. Done.`, { tone: "success" });
    },
    onSettled: async (_data, _error, { row, decision }) => {
      try {
        if (row.type === "loan_request") {
          invalidateRequestQueues(client, makerspaceId, actionInvalidationScope(`/${decision}`));
        }
        await Promise.all([
          client.invalidateQueries({ queryKey: requestsHubKeys.all(makerspaceId) }),
          client.invalidateQueries({ queryKey: ["dashboard", makerspaceId] }),
          client.invalidateQueries({ queryKey: ["booking-queue", makerspaceId] }),
          client.invalidateQueries({ queryKey: ["event-registration-queue", makerspaceId] }),
          client.invalidateQueries({ queryKey: ["refund-cases", makerspaceId] }),
        ]);
      } finally {
        deciding.current = false;
      }
    },
  });
  const mutate: typeof mutation.mutate = (input, options) => {
    if (deciding.current) return;
    deciding.current = true;
    mutation.mutate(input, options);
  };
  return { ...mutation, mutate };
}
