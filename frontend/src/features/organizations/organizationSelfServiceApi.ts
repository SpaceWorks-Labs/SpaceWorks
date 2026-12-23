import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest, getAccessToken } from "../../lib/api";
import { browserSessionIdentity } from "../../lib/api/reauthentication";
import type { OrganizationDetail, OrganizationMember } from "../staff/organizationsApi";
import { refreshOrganizationAuthority } from "./refreshOrganizationAuthority";

export const organizationSelfServiceKey = ["organizations", "self-service"] as const;
export type OrganizationCreationPolicy = import("../../generated/api").OrganizationCreationPolicy;

/** `enabled` lets a caller share this cache entry without fetching where self-service cannot exist. */
export function useOrganizationCreationPolicy(enabled = true) {
  return useQuery({ queryKey: [...organizationSelfServiceKey, browserSessionIdentity(getAccessToken())],
    // The parent reveals its editor on error. Mounting that second observer must not restart the failed read.
    queryFn: () => staffRequest<OrganizationCreationPolicy>("/auth/organizations/self-service/"), enabled, retryOnMount: false });
}

export function useCreateOwnOrganization() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name: string; slug: string }) => staffRequest<OrganizationDetail>(
      "/auth/organizations/self-service/", { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: () => refreshOrganizationAuthority(client),
  });
}

/** `onDeleted` runs before the refresh, so the screen leaves the deleted organization and never asks for it again. */
export function useDeleteOrganization(id: number, onDeleted?: () => void) {
  const client = useQueryClient();
  return useMutation({ mutationFn: () => staffRequest<void>(`/admin/organizations/${id}/`, { method: "DELETE" }),
    onSuccess: () => {
      client.setQueriesData<{ count: number; results: { id: number }[] }>({ queryKey: ["organizations", "list"] }, page =>
        page?.results.some(row => row.id === id) ? { ...page, count: page.count - 1, results: page.results.filter(row => row.id !== id) } : page);
      onDeleted?.();
      return refreshOrganizationAuthority(client);
    } });
}

export function useUpdateOrganizationMember(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ memberId, ...payload }: { memberId: number; status?: "active" | "suspended"; governance_actions?: string[]; granted_actions?: string[] }) =>
      staffRequest<OrganizationMember>(`/admin/organizations/${id}/memberships/${memberId}/`, {
        method: "PATCH", body: JSON.stringify(payload),
      }),
    onSuccess: () => refreshOrganizationAuthority(client),
  });
}
