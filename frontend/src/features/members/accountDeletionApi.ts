import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { AccountDeletionBlocker, AccountDeletionPreview, AccountDeletionResult } from "../../generated/api";
import { clearAccessToken, getAccessToken, memberRequest } from "../../lib/api";
import { browserSessionIdentity } from "../../lib/api/reauthentication";
import { reauthenticationKey } from "../auth/reauthenticationApi";
import { forgetOfflineMemberData } from "./memberCard/offlineCard";

/** `makerspace_closed`: archived, moved away or never opened, so the space's own pages are gone and `detail` names the platform operator.
 *  `makerspace_paused`: the operator paused the space; it shows its members nothing, not even their charges. */
export type DeletionBlocker = Pick<AccountDeletionBlocker, "code" | "makerspace_id" | "makerspace_slug" | "organization_id" | "count" | "detail">
  & Partial<Omit<AccountDeletionBlocker, "code" | "makerspace_id" | "makerspace_slug" | "organization_id" | "count" | "detail">>;
/** `guest_records`: how many records of each kind they made without signing in, with the address this account confirmed (decision 2287). */
export type DeletionPreview = Omit<AccountDeletionPreview, "blockers" | "guest_records"> & {
  blockers: DeletionBlocker[]; guest_records?: Partial<AccountDeletionPreview["guest_records"]> };
export type DeletionResult = AccountDeletionResult;
export const deletionKey = () => ["member", "account", "deletion", browserSessionIdentity(getAccessToken("person"))] as const;
export const deletionPreview = () => memberRequest<DeletionPreview>("/auth/account/deletion");
export const deleteAccount = () => memberRequest<DeletionResult>("/auth/account/deletion", { method: "POST", body: JSON.stringify({ confirm: "DELETE" }) });
export const useDeletionPreview = () => useQuery({ queryKey: deletionKey(), queryFn: deletionPreview, retry: false, staleTime: 0 });

export function useDeleteAccount(onDeleted: (result: DeletionResult) => void) {
  const client = useQueryClient();
  return useMutation({ mutationFn: deleteAccount, onSuccess: async (result) => {
    await client.cancelQueries();
    clearAccessToken("person");
    forgetOfflineMemberData();
    onDeleted(result);
    client.clear();
  }, onError: () => {
    void client.invalidateQueries({ queryKey: deletionKey() });
    void client.invalidateQueries({ queryKey: reauthenticationKey });
  } });
}
