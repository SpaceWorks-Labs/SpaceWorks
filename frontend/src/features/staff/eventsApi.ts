import { invalidateRefundViews } from "./refunds/refundsApi";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";

import type { ApiPath } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { organizedEventKeys } from "./organizedEventsApi";
import {
  CHECK_IN_RESOLVE_PATH,
  EVENT_CANCEL_PATH,
  EVENT_COMPLETE_PATH,
  EVENT_DETAIL_PATH,
  EVENT_LIST_PATH,
  EVENT_ORGANIZERS_PATH,
  EVENT_PUBLISH_PATH,
  eventKeys,
  staffPath,
  type EventCreatePayload,
  type EventPatch,
  type Paginated,
  type StaffEvent,
} from "./eventsApiTypes";
import { venueKeys, type VenueOffer } from "./eventVenueApi";

export {
  eligibleMemberKey,
  eventKeys,
  type EventCreatePayload,
  type EventPatch,
  type EventPayload,
  type EventRegistration,
  type EventRegistrationCounts,
  type EventStatus,
  type Paginated,
  type StaffEvent,
} from "./eventsApiTypes";
export {
  useApproveEventRegistration,
  useCancelEventRegistration,
  useEventEligibleMembers,
  useEventRegistrations,
  useMarkEventAttended,
  usePromoteEventRegistration,
  useRegisterMemberForEvent,
  useRejectEventRegistration,
  type EventEligibleMember,
} from "./eventsRegistrationApi";

export function useEvents(makerspaceId: number, page = 1, query = "") {
  return useQuery({ queryKey: [...eventKeys.list(makerspaceId), page, query], queryFn: () =>
    staffRequest<Paginated<StaffEvent> & { default_registration_audience?: "members" | "accounts" | "invite" | "participating_organizations" }>(
      `${staffPath(EVENT_LIST_PATH, { makerspace_id: makerspaceId })}?${query || `page=${page}`}`,
    ) });
}

export function useEvent(eventId: number) {
  return useQuery({ queryKey: eventKeys.detail(eventId), queryFn: () =>
    staffRequest<StaffEvent>(staffPath(EVENT_DETAIL_PATH, { id: eventId })) });
}

export function useEventInvalidation(makerspaceId: number, eventId?: number) {
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["event-website", makerspaceId] }),
      queryClient.invalidateQueries({ queryKey: ["event-discover"] }),
      queryClient.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
      queryClient.invalidateQueries({ queryKey: organizedEventKeys.all }),
      queryClient.invalidateQueries({ queryKey: ["events", "accessible"] }),
      ...(eventId === undefined ? [] : [
        queryClient.invalidateQueries({ queryKey: eventKeys.detail(eventId) }),
        queryClient.invalidateQueries({ queryKey: venueKeys.panel(makerspaceId, eventId) }),
      queryClient.invalidateQueries({ queryKey: eventKeys.registrations(eventId) }),
      queryClient.invalidateQueries({ queryKey: ["event", eventId, "eligible-members"] }),
      queryClient.invalidateQueries({ queryKey: ["event-organization-eligibility"] }),
      queryClient.invalidateQueries({ queryKey: ["public-events"] }),
      queryClient.invalidateQueries({ queryKey: ["public-event"] }),
      ]),
    ]);
  };
}

export function useCreateEvent(makerspaceId: number) {
  const queryClient = useQueryClient();
  const pendingKeys = useRef(new Map<string, string>());
  return useMutation({
    mutationFn: async (payload: EventCreatePayload) => {
      const body = JSON.stringify(payload);
      const path = staffPath(EVENT_LIST_PATH, { makerspace_id: makerspaceId });
      const intent = JSON.stringify([path, body]);
      const key = pendingKeys.current.get(intent) ?? crypto.randomUUID();
      pendingKeys.current.set(intent, key);
      try {
        const draft = await staffRequest<StaffEvent>(path, { method: "POST", body, headers: { "Idempotency-Key": key } });
        pendingKeys.current.delete(intent);
        return draft;
      } catch (error) {
        if (!isRetryable(error)) pendingKeys.current.delete(intent);
        throw error;
      }
    }, onSuccess: async (created) => { await Promise.all([
      queryClient.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
      queryClient.invalidateQueries({ queryKey: eventKeys.detail(created.id) }),
      queryClient.invalidateQueries({ queryKey: organizedEventKeys.all }),
      queryClient.invalidateQueries({ queryKey: ["events", "accessible"] }),
    ]); },
  });
}

export function useUpdateEvent(makerspaceId: number, eventId: number) {
  const invalidate = useEventInvalidation(makerspaceId, eventId);
  return useMutation({
    mutationFn: (payload: EventPatch) => staffRequest<EventWithOffers>(
      staffPath(EVENT_DETAIL_PATH, { id: eventId }),
      { method: "PATCH", body: JSON.stringify(payload) },
    ), onSuccess: invalidate,
  });
}

export function useReplaceEventOrganizers(makerspaceId: number, eventId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (organizationIds: number[]) => staffRequest<{ organizers: StaffEvent["organizers"] }>(
      staffPath(EVENT_ORGANIZERS_PATH as ApiPath, { id: eventId }),
      { method: "PUT", body: JSON.stringify({ organization_ids: organizationIds }) },
    ),
    onSuccess: async () => Promise.all([
      queryClient.invalidateQueries({ queryKey: eventKeys.detail(eventId) }),
      queryClient.invalidateQueries({ queryKey: eventKeys.registrations(eventId) }),
      queryClient.invalidateQueries({ queryKey: ["event", eventId, "eligible-members"] }),
      queryClient.invalidateQueries({ queryKey: ["event-organization-eligibility"] }),
      queryClient.invalidateQueries({ queryKey: ["public-events"] }),
      queryClient.invalidateQueries({ queryKey: ["public-event"] }),
      queryClient.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
      queryClient.invalidateQueries({ queryKey: organizedEventKeys.all }),
      queryClient.invalidateQueries({ queryKey: ["events", "accessible"] }),
      queryClient.invalidateQueries({ queryKey: ["public-organization"] }),
    ]),
  });
}

function useLifecycle(makerspaceId: number, eventId: number, path: ApiPath) {
  const invalidate = useEventInvalidation(makerspaceId, eventId);
  return useMutation({ mutationFn: () => staffRequest<StaffEvent>(staffPath(path, { id: eventId }), {
    method: "POST", body: JSON.stringify({}),
  }), onSuccess: invalidate });
}

/** Decision 223 (g): `publish_without_room` overrides a rejected, cancelled or missing room booking (audited). */
export type PublishOptions = { publish_website?: boolean; website_revision?: number; publish_without_room?: boolean };
/** Decision 223 (m): a cancel or a schedule change answers with offers; nothing was changed on the room. */
export type EventWithOffers = StaffEvent & { venue_offers?: VenueOffer[] };

export function usePublishEvent(makerspaceId: number, eventId: number) {
  const invalidate = useEventInvalidation(makerspaceId, eventId);
  return useMutation({ mutationFn: (options: PublishOptions | undefined) => staffRequest<StaffEvent>(staffPath(EVENT_PUBLISH_PATH, { id: eventId }), { method: "POST", body: JSON.stringify(options ?? {}) }),
    onSuccess: invalidate });
}
export function useCancelEvent(makerspaceId: number, eventId: number) {
  const client = useQueryClient();
  const invalidate = useEventInvalidation(makerspaceId, eventId);
  return useMutation({ mutationFn: () => staffRequest<EventWithOffers>(staffPath(EVENT_CANCEL_PATH, { id: eventId }), {
    method: "POST", body: JSON.stringify({}),
  }), onSuccess: () => {
    invalidateRefundViews(client, makerspaceId);
    return Promise.all([invalidate(), client.invalidateQueries({ queryKey: ["event-id-cards", eventId] })]);
  } });
}
export function useCompleteEvent(makerspaceId: number, eventId: number) {
  return useLifecycle(makerspaceId, eventId, EVENT_COMPLETE_PATH);
}

export type EventCheckInResolution = import('../../generated/api').EventCheckInResolveResponse;
export function checkInInput(value: string): import('../../generated/api').EventCheckInResolveRequest {
  return /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(value)
    ? { checkin_token: value } : { credential: value };
}

export function useResolveEventCheckIn(eventId: number) {
  // No invalidation: resolving is read-only by design. It turns a scanned token into a
  // name so the staffer can see who is in front of them; `useMarkEventAttended` is the
  // separate, explicitly-confirmed mutation.
  return useMutation({
    mutationFn: (checkinToken: string) => staffRequest<EventCheckInResolution>(
      staffPath(CHECK_IN_RESOLVE_PATH, { id: eventId }),
      { method: "POST", body: JSON.stringify(checkInInput(checkinToken)) },
    ),
  });
}
