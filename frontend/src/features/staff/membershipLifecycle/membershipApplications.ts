import { t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import type { ReviewMembershipRequest } from "../MembershipAdmissionReview";

/**
 * DEEP-UX-3: the membership application queue as reusable pieces -- the state vocabulary, the
 * list path, the query key and hook -- so the Members > Requests tab and the Requests hub read the
 * same rows. Every key starts `["members", spaceId, "requests"]`, the prefix MembersPanel invalidates.
 */
export type ApplicationFilters = { state?: string; q?: string; page?: number; ordering?: string; id?: string };
export type ApplicationPage = { results: ReviewMembershipRequest[]; count: number; next: string | null; previous: string | null };

/** The queue tabs, in the order staff work them: what needs a decision first, settled outcomes last. */
export const applicationStates = (): { value: string; label: string }[] => [
  { value: "requested", label: t`New` },
  { value: "awaiting_vouches", label: t`Waiting for vouches` },
  { value: "awaiting_payment", label: t`Waiting for payment` },
  { value: "changes_requested", label: t`Changes asked` },
  { value: "invited", label: t`Invited` },
  { value: "active", label: t`Approved` },
  { value: "revoked", label: t`Declined` },
  { value: "expired", label: t`Expired` },
  { value: "canceled", label: t`Cancelled` },
  { value: "", label: t`All` },
];

export const applicationStateLabel = (state: string) => applicationStates().find(option => option.value === state)?.label ?? state;

export function applicationsPath(makerspaceId: number, filters: ApplicationFilters = {}) {
  const query = new URLSearchParams({ makerspace_id: String(makerspaceId), page: String(filters.page ?? 1) });
  for (const key of ["state", "q", "ordering", "id"] as const) if (filters[key]) query.set(key, String(filters[key]));
  return `/admin/membership-requests?${query}`;
}

export const applicationKeys = {
  all: (makerspaceId: number) => ["members", makerspaceId, "requests"] as const,
  list: (makerspaceId: number, filters: ApplicationFilters) => ["members", makerspaceId, "requests", filters] as const,
};

export function useMembershipApplications(makerspaceId: number, filters: ApplicationFilters = {}, enabled = true) {
  return useQuery({
    queryKey: applicationKeys.list(makerspaceId, filters),
    queryFn: () => staffRequest<ApplicationPage>(applicationsPath(makerspaceId, filters)),
    enabled,
    placeholderData: keepPreviousData,
  });
}

/** The console query string that opens one application on the Members > Requests tab (stable detail link). */
export const applicationLinkQuery = (id: number) => ({ section: "requests", requestId: id });
