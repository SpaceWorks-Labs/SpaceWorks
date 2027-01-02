import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { toast } from "../../components/ui/toastStore";
import { readEditableAnswers } from "../events/registrationAnswers";
import { eligibleMemberKey, eventKeys, type EventRegistration, type StaffEvent } from "./eventsApiTypes";
import { organizedEventKeys } from "./organizedEventsApi";

function useInvalidateTools(makerspaceId: number, eventId: number) {
  const client = useQueryClient();
  return async () => Promise.all([
    client.invalidateQueries({ queryKey: eventKeys.list(makerspaceId) }),
    client.invalidateQueries({ queryKey: eventKeys.detail(eventId) }),
    client.invalidateQueries({ queryKey: eventKeys.registrations(eventId) }),
    client.invalidateQueries({ queryKey: eligibleMemberKey(eventId) }),
    client.invalidateQueries({ queryKey: ["events", "accessible"] }),
    client.invalidateQueries({ queryKey: organizedEventKeys.all }),
    client.invalidateQueries({ queryKey: ["public-events"] }),
    client.invalidateQueries({ queryKey: ["public-event"] }),
    client.invalidateQueries({ queryKey: ["member"] }),
    client.invalidateQueries({ queryKey: ["event-ticket"] }),
  ]);
}

export function useDuplicateEvent(makerspaceId: number, eventId: number) {
  const invalidate = useInvalidateTools(makerspaceId, eventId);
  return useMutation({
    mutationFn: (attachSeries: boolean) => staffRequest<StaffEvent>(`/admin/events/${eventId}/duplicate/`, {
      method: "POST", body: JSON.stringify({ attach_series: attachSeries }),
    }),
    onSuccess: async (created) => { await invalidate(); toast(t`Created draft: ${ph({ createdTitle: created.title })}`); },
  });
}

/** The questions and the stored answers, read each time the form is opened. */
export function useRegistrationAnswers(registrationId: number, enabled: boolean) {
  return useQuery({
    queryKey: ["event-registration-answers", "staff", registrationId],
    queryFn: async () => readEditableAnswers(await staffRequest<unknown>(`/admin/event-registrations/${registrationId}/answers/`)),
    enabled, retry: false, gcTime: 0, staleTime: 0,
  });
}

export function useEditRegistrationAnswers(makerspaceId: number, eventId: number) {
  const invalidate = useInvalidateTools(makerspaceId, eventId);
  return useMutation({
    mutationFn: ({ registrationId, request }: { registrationId: number; request: Record<string, unknown> }) =>
      staffRequest<EventRegistration>(`/admin/event-registrations/${registrationId}/answers/`, {
        method: "PATCH", body: JSON.stringify(request),
      }),
    onSuccess: invalidate,
  });
}

export function useRestoreRegistration(makerspaceId: number, eventId: number) {
  const invalidate = useInvalidateTools(makerspaceId, eventId);
  return useMutation({
    mutationFn: (registrationId: number) => staffRequest<EventRegistration>(
      `/admin/event-registrations/${registrationId}/restore/`, { method: "POST", body: "{}" },
    ),
    onSuccess: invalidate,
  });
}

export function offerCancellationUndo(row: EventRegistration, restore: (id: number) => Promise<unknown>) {
  const duration = Math.min(300_000, Date.parse(row.restore_until ?? "") - Date.now());
  if (duration > 0) {
    toast(t`Registration cancelled. Undo is available for five minutes if admission still allows it.`, {
      duration, undoKey: `event-registration:${row.id}`, undo: () => restore(row.id),
    });
  } else toast(t`Registration cancelled.`);
}
