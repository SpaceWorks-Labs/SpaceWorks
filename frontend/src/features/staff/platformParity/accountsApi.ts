import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { post } from "./parityRequest";

/** No email, phone or name by design: the lookup is by exact user name and the answer is masked. */
export type PlatformAccount = {
  id: number; username: string; account_kind: string; is_active: boolean;
  access_status: "active" | "restricted" | "suspended"; mfa_enabled: boolean; staff_role_count: number;
};
export type AccountAction = "disable" | "enable" | "reset-two-step" | "restrict" | "suspend" | "restore-access";

/** Community access (restrict/suspend/restore) uses the people API and applies only to an account with no staff role. */
const actionRequest = (id: number, action: AccountAction, reason: string) => {
  if (action === "restrict" || action === "suspend") return post<unknown>(`/admin/users/${id}/restrict`, { status: action === "suspend" ? "suspended" : "restricted", reason });
  if (action === "restore-access") return post<unknown>(`/admin/users/${id}/restore-access`, {});
  return post<unknown>(`${BASE}/${id}/${action}`, action === "enable" ? {} : { reason });
};

const BASE = "/admin/platform/accounts";
const key = ["platform-accounts"] as const;

export function useAccountLookup(username: string) {
  return useQuery({
    queryKey: [...key, username],
    queryFn: () => staffRequest<PlatformAccount[]>(`${BASE}?${new URLSearchParams({ username })}`, {}, "platform"),
    enabled: Boolean(username),
  });
}

export function useAccountAction(id: number, action: AccountAction) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) => actionRequest(id, action, reason),
    // Disabling an account also revokes its staff roles, and access changes show on member screens: refresh both.
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: key }), client.invalidateQueries({ queryKey: ["staff-roles"] }),
      client.invalidateQueries({ queryKey: ["member-activity"] })]),
  });
}
