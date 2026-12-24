import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { healthKey, post, type Page } from "./spacesApi";
import type { SpaceKind } from "../../../lib/spaceNoun";

export type HostingRequestState = "submitted" | "changes_requested" | "accepted" | "rejected" | "pending_verification" | "invited" | "withdrawn";
export type HostingRequestRow = {
  id: number; status: HostingRequestState; source: string; space_name: string; proposed_slug: string; location: string;
  expected_members: number | null; applicant_name: string; applicant_email: string; applicant_phone: string;
  space_website_url: string; description: string; organization_choice: string; new_organization_name: string;
  inviter_summary: string; created_at: string; verified_at: string | null; decided_at: string | null; changes_note: string;
  created_makerspace: { id: number; name: string; slug: string } | null;
  /** Decision 295; absent until the console row serializer sends it, which means makerspace. */
  requested_kind?: SpaceKind;
};
export type HostingRequestDetail = HostingRequestRow & {
  revisions: { kind: string; note: string; changed_fields: string[]; created_at: string }[];
  /** The newest mail with the applicant's link; null when none was sent. */
  latest_link_delivery?: string | null;
};
export type ApproveBody = { name?: string; slug?: string; organization_id?: number; new_organization_name?: string; invite_manager: boolean; kind?: SpaceKind };
export type ApproveResult = { request: HostingRequestRow; makerspace: { id: number; name: string; slug: string };
  invitation: "sent" | "skipped" | "unavailable" };

export const hostingStatusLabels = (): Record<HostingRequestState, string> => ({
  submitted: t`Submitted`, changes_requested: t`Changes requested`, accepted: t`Accepted`, rejected: t`Rejected`,
  pending_verification: t`Awaiting email check`, invited: t`Invited`, withdrawn: t`Withdrawn`,
});

const BASE = "/admin/platform/hosting-requests";
const listKey = ["platform-hosting-requests"] as const;

/** 404 means a self-hosted deployment: the onboarding queue does not exist there. */
export function isSelfHost(error: unknown) {
  return error instanceof StructuredApiError && error.status === 404;
}

/**
 * Decision 295: the console approve route creates the space as `requested_kind` and applies the
 * organization workspace defaults, so organization requests are approved here too.
 */
export const CONSOLE_APPROVES_ORGANIZATIONS = true;
export const requestedKind = (row: Pick<HostingRequestRow, "requested_kind">): SpaceKind => row.requested_kind === "organization" ? "organization" : "makerspace";
export const controlRequestHref = (id: number) => `/control/hosting_requests/hostingrequest/${id}/change/`;

export function useHostingRequests(status: string, page: number, kind: SpaceKind | "" = "", q = "") {
  const params = new URLSearchParams({ ...(status ? { status } : {}), ...(kind ? { requested_kind: kind } : {}),
    ...(q ? { q } : {}), page: String(page) });
  return useQuery({
    queryKey: [...listKey, status, kind, page, q],
    queryFn: () => staffRequest<Page<HostingRequestRow>>(`${BASE}?${params}`, {}, "platform"),
    retry: false,
  });
}

export function useHostingRequest(id: number | null) {
  return useQuery({
    queryKey: [...listKey, "detail", id],
    queryFn: () => staffRequest<HostingRequestDetail>(`${BASE}/${id}`, {}, "platform"),
    enabled: id !== null,
  });
}

export function useHostingDecision<T>(id: number, action: "approve" | "request-changes" | "reject") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: unknown) => post<T>(`${BASE}/${id}/${action}`, body),
    // An approval creates a space: the Spaces health list must show it at once (UX-D).
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: listKey }),
      ...(action === "approve" ? [client.invalidateQueries({ queryKey: healthKey }), client.invalidateQueries({ queryKey: ["staff", "makerspaces"] })] : [])]),
  });
}

/**
 * Mails the applicant a new link (the old one stops working); the server answers 204. A refusal often means the
 * applicant acted meanwhile, so the request is read again then too.
 */
export function useResendApplicantLink(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => post<void>(`${BASE}/${id}/resend-link`),
    onSettled: () => client.invalidateQueries({ queryKey: listKey }),
  });
}
