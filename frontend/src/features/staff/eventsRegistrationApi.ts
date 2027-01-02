import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { StructuredApiError, staffRequest } from "../../lib/api";
import { invalidateRefundViews } from "./refunds/refundsApi";
import { organizedEventKeys } from "./organizedEventsApi";
import {
  ELIGIBLE_MEMBERS_PATH,
  EVENT_REGISTRATIONS_PATH,
  MARK_ATTENDED_PATH,
  eligibleMemberKey,
  eventKeys,
  staffPath,
  type EventRegistration,
  type Paginated,
} from "./eventsApiTypes";

const APPROVE_PATH = "/api/v1/admin/event-registrations/{id}/approve/";
const REJECT_PATH = "/api/v1/admin/event-registrations/{id}/reject/";
const PROMOTE_PATH = "/api/v1/admin/event-registrations/{id}/promote/";
const CANCEL_PATH = "/api/v1/admin/event-registrations/{id}/cancel/";

/** Decision 242 (EB5): the roster's server-side filters; empty values are not sent. */
export type RegistrationFilters = { status?: string; ticket_type?: string; q?: string; group?: "ticket_type" | "" };

export function useEventRegistrations(eventId: number, page = 1, filters: RegistrationFilters = {}) {
  const query = new URLSearchParams({ page: String(page) });
  Object.entries(filters).forEach(([key, value]) => { if (value) query.set(key, value); });
  return useQuery({
    queryKey: [...eventKeys.registrations(eventId), page, filters.status ?? "", filters.ticket_type ?? "", filters.q ?? "", filters.group ?? ""],
    queryFn: () => staffRequest<Paginated<EventRegistration>>(
      `${staffPath(EVENT_REGISTRATIONS_PATH, { id: eventId })}?${query}`,
    ),
  });
}

export const registrationQueueKey = (makerspaceId: number) => ["event-registration-queue", makerspaceId] as const;

export function invalidateRegistrationViews(client: QueryClient, makerspaceId: number, eventId: number) {
  invalidateRefundViews(client, makerspaceId);
  return Promise.all([
    eventKeys.registrations(eventId), eligibleMemberKey(eventId), eventKeys.detail(eventId),
    eventKeys.list(makerspaceId), organizedEventKeys.all, ["events", "accessible"], registrationQueueKey(makerspaceId),
  ].map(queryKey => client.invalidateQueries({ queryKey })));
}

function useRegistrationAction<Input = number>(
  makerspaceId: number,
  eventId: number,
  path: string,
  request: (input: Input) => { id: number; body: object } = input => ({ id: Number(input), body: {} }),
) {
  const queryClient = useQueryClient();
  const reload = () => invalidateRegistrationViews(queryClient, makerspaceId, eventId);
  return useMutation({
    mutationFn: (input: Input) => {
      const { id, body } = request(input);
      return staffRequest<EventRegistration>(staffPath(path, { id }), { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: reload,
    // Changed by somebody else since it was read: show the current row beside the refusal.
    onError: error => { if (error instanceof StructuredApiError && error.body.code === "stale_version") void reload(); },
  });
}

export function useMarkEventAttended(
  makerspaceId: number,
  eventId: number,
  source: "online" | "qr" = "online",
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (registrationId: number) => staffRequest<EventRegistration | Pick<EventRegistration, "id" | "event_id" | "name" | "status">>(
      staffPath(MARK_ATTENDED_PATH, { id: registrationId }),
      { method: "POST", body: JSON.stringify({ source }) },
    ),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: eventKeys.registrations(eventId) }),
        queryClient.invalidateQueries({ queryKey: eventKeys.detail(eventId) }),
        queryClient.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
        queryClient.invalidateQueries({ queryKey: eventKeys.checkinHistory(eventId) }),
        queryClient.invalidateQueries({ queryKey: ["events", "accessible"] }),
        queryClient.invalidateQueries({ queryKey: organizedEventKeys.all }),
      ]);
    },
  });
}

/** The version of a registration as it is on screen. */
export const seenVersion = (row: object) => "version" in row && typeof row.version === "number" ? row.version : undefined;

/** Approving names the version that was read: answers changed since then are refused and shown again (decision 2331). */
export function useApproveEventRegistration(makerspaceId: number, eventId: number) {
  return useRegistrationAction(makerspaceId, eventId, APPROVE_PATH,
    (row: Pick<EventRegistration, "id">) => ({ id: row.id, body: { expected_version: seenVersion(row) } }));
}

export function useRejectEventRegistration(makerspaceId: number, eventId: number) {
  return useRegistrationAction(makerspaceId, eventId, REJECT_PATH);
}

export function usePromoteEventRegistration(makerspaceId: number, eventId: number) {
  return useRegistrationAction(makerspaceId, eventId, PROMOTE_PATH);
}

export function useCancelEventRegistration(makerspaceId: number, eventId: number) {
  return useRegistrationAction(makerspaceId, eventId, CANCEL_PATH);
}

export type EventEligibleMember = { member_id: number; display_name: string };
export type EventEligibleMemberPage = { count: number; next: string | null; previous: string | null; results: EventEligibleMember[] };
/** The server refuses a shorter search (decision 2143); a shorter term reads the first page unfiltered. */
export const ELIGIBLE_MEMBER_MIN_SEARCH = 2;

export function useEventEligibleMembers(eventId: number, term = "", enabled = true) {
  const q = term.trim().length >= ELIGIBLE_MEMBER_MIN_SEARCH ? term.trim() : "";
  return useQuery({
    // Under the shared prefix, so every registration change still refreshes the picker.
    queryKey: [...eligibleMemberKey(eventId), q],
    queryFn: () => staffRequest<EventEligibleMemberPage>(
      `${staffPath(ELIGIBLE_MEMBERS_PATH, { id: eventId })}${q ? `?q=${encodeURIComponent(q)}` : ""}`,
    ),
    enabled,
  });
}

export function useRegisterMemberForEvent(makerspaceId: number, eventId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      member_id: number;
      invite_code?: string; ticket_type_id?: number; promo_code?: string;
      phone?: string;
      email?: string;
      /** The answers: `custom_answers`, or the version 2 form fields and `operation_id` (`useEventForm`). */
      [answer: string]: unknown;
    }) => staffRequest<EventRegistration>(
      staffPath(EVENT_REGISTRATIONS_PATH, { id: eventId }),
      { method: "POST", body: JSON.stringify(payload) },
    ),
    onSuccess: () => invalidateRegistrationViews(queryClient, makerspaceId, eventId),
  });
}
