import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { memberRequest, staffRequest } from "../../lib/api";
import type { Paginated } from "../../lib/usePaginatedQuery";

/** Hand-typed from the Phase 2 events contract; both history routes share this shape. */
export type HistoryEvent = { id: number; title: string; starts_at: string; ends_at: string; location: string; status: string;
  /** The event's zone (line-web-02-r3 F4); older servers omit it. */
  timezone_name?: string };
export type HistoryRegistration = { registration_id: number; status: string; event: HistoryEvent };
export type HistoryTalk = { speaker_id: number; role: "speaker"; occurred_at: string; event: HistoryEvent };
export type EventHistory = {
  counts: { registered: number; attended: number; cancelled: number; speaking: number };
  /** Newest first, at most 50. */
  registrations: HistoryRegistration[];
  /** Newest first, at most 50. */
  speaking: HistoryTalk[];
};
/** `?paged=1` (line-web-02-r3 F3): each list a standard page of 24; `list` names the one `page` applies to. */
export type HistoryList = "registrations" | "speaking";
export type EventHistoryPage = { counts: EventHistory["counts"]; registrations: Paginated<HistoryRegistration>; speaking: Paginated<HistoryTalk> };
export type HistoryCursor = { list: HistoryList; page: number };

export const eventHistoryKeys = {
  member: (makerspaceId: number, accountId: number | undefined) => ["member", "event-history", makerspaceId, accountId ?? "me"] as const,
  staff: (makerspaceId: number, userId: number) => ["members", makerspaceId, "member-events", userId] as const,
  memberPage: (makerspaceId: number, accountId: number | undefined, cursor: HistoryCursor) =>
    ["member", "event-history", makerspaceId, accountId ?? "me", "paged", cursor.list, cursor.page] as const,
};

/**
 * The signed-in account's own history here. Works for an account-only attendee (no membership,
 * no membership module); the server answers 403 when the account has nothing here to show.
 */
export function useMemberEventHistory(makerspaceId: number | undefined, accountId?: number, enabled = true) {
  return useQuery({ queryKey: eventHistoryKeys.member(makerspaceId ?? -1, accountId), retry: false,
    enabled: enabled && makerspaceId !== undefined && makerspaceId >= 0,
    queryFn: () => memberRequest<EventHistory>(`/member/makerspaces/${makerspaceId}/event-history/`) });
}

/** The member's own history, one page of one list at a time (the other list stays on page 1). */
export function useMemberEventHistoryPage(makerspaceId: number | undefined, accountId: number | undefined, enabled: boolean, cursor: HistoryCursor) {
  return useQuery({ queryKey: eventHistoryKeys.memberPage(makerspaceId ?? -1, accountId, cursor), retry: false,
    enabled: enabled && makerspaceId !== undefined && makerspaceId >= 0, placeholderData: keepPreviousData,
    queryFn: () => memberRequest<EventHistoryPage>(
      `/member/makerspaces/${makerspaceId}/event-history/?paged=1&list=${cursor.list}&page=${cursor.page}`) });
}

/** One member's events, for the staff member drawer. Needs manage_events or manage_members here. */
export function useStaffMemberEventHistory(makerspaceId: number, userId: number) {
  return useQuery({ queryKey: eventHistoryKeys.staff(makerspaceId, userId), retry: false,
    queryFn: () => staffRequest<EventHistory>(`/admin/makerspaces/${makerspaceId}/members/${userId}/events/`) });
}
