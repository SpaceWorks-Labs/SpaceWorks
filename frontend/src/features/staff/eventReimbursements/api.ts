import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { eventOptions } from "../eventTicketingApi";
import { privateKey, usePrivateCommand, usePrivateQuery, type EventScope } from "../../events/stagedForms/privateQueries";
import type { Page } from "../../events/stagedForms/types";
import { toClaimReview, toClaimRow, toProgramme, toRequestRow } from "./adapters";
import type { AllocationCommand, AttendanceCommand, AwardCommand, ClaimQueueRow, ClaimReviewDetail, CorrectDecisionCommand,
  DeadlineCommand, DecisionCommand, ProgrammeCommand, ProgrammeDetail, RecommendationCommand, RequestReviewRow } from "./types";
export const reimbursementAdminKey = (scope: EventScope) => privateKey("event-reimbursements", scope, true);
export const reimbursementAdminPath = (scope: EventScope) => `/admin/events/${scope.eventId}/reimbursements/`;

/** Read the server shape and hand components the adapted view model (see `adapters.ts`). */
function useAdapted<Raw, View>(key: readonly unknown[], path: string, adapt: (raw: Raw) => View) {
  const query = usePrivateQuery<Raw>(key, path, true);
  const data = useMemo(() => (query.data === undefined ? undefined : adapt(query.data)), [query.data, adapt]);
  return { ...query, data };
}
const pageOf = <Raw, View>(adapt: (raw: Raw) => View) => (raw: Page<Raw>): Page<View> => ({ ...raw, results: raw.results.map(adapt) });
const requestPage = pageOf(toRequestRow);
const claimPage = pageOf(toClaimRow);

/** Lists answer `state_counts` (rows per state before the `?state=` filter) for the queue tabs. */
type Counted<T> = Page<T> & { state_counts?: Record<string, number> };
const listQuery = (page: number, states: readonly string[]) => `?page=${page}${states.length ? `&state=${states.join(",")}` : ""}`;

export function useRequestQueue(scope: EventScope, page: number, states: readonly string[] = []) {
  return useAdapted<Counted<Parameters<typeof toRequestRow>[0]>, Counted<RequestReviewRow>>([...reimbursementAdminKey(scope), "requests", page, states.join(",")],
    `${reimbursementAdminPath(scope)}requests/${listQuery(page, states)}`, requestPage);
}
export function useClaimQueue(scope: EventScope, page: number, states: readonly string[] = []) {
  return useAdapted<Counted<Parameters<typeof toClaimRow>[0]>, Counted<ClaimQueueRow>>([...reimbursementAdminKey(scope), "claims", page, states.join(",")],
    `${reimbursementAdminPath(scope)}claims/${listQuery(page, states)}`, claimPage);
}
/** Every claim of the event, for choosing one by its person. */
export function useClaimChoices(scope: EventScope) {
  return useQuery({ queryKey: [...reimbursementAdminKey(scope), "claim-choices"], gcTime: 0, retry: false,
    queryFn: async () => (await eventOptions<Parameters<typeof toClaimRow>[0]>(`${reimbursementAdminPath(scope)}claims/`)).map(toClaimRow) });
}
export function useClaimReview(scope: EventScope, id: number) {
  return useAdapted<Parameters<typeof toClaimReview>[0], ClaimReviewDetail>([...reimbursementAdminKey(scope), "claim", id],
    `${reimbursementAdminPath(scope)}claims/${id}/`, toClaimReview);
}
export function useProgramme(scope: EventScope) {
  return useAdapted<Parameters<typeof toProgramme>[0], ProgrammeDetail>([...reimbursementAdminKey(scope), "programme"],
    `${reimbursementAdminPath(scope)}programme/`, toProgramme);
}
/** What the staff claim form needs, without any amount; everyone who may file a claim can read it. */
export function useClaimSettings(scope: EventScope) {
  return usePrivateQuery<{ initialized: boolean; currency?: string; allowed_categories?: string[] }>(
    [...reimbursementAdminKey(scope), "claim-settings"], `${reimbursementAdminPath(scope)}staff-claims/`, true);
}
export const useAwardCommand = (scope: EventScope) => usePrivateCommand<AwardCommand>(reimbursementAdminKey(scope), true);
export const useClaimReviewCommand = (scope: EventScope) => usePrivateCommand<RecommendationCommand | DecisionCommand | CorrectDecisionCommand | DeadlineCommand | AttendanceCommand | AllocationCommand>(reimbursementAdminKey(scope), true);
export const useProgrammeCommand = (scope: EventScope) => usePrivateCommand<ProgrammeCommand>(reimbursementAdminKey(scope), true);
