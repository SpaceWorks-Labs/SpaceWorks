import { useQuery } from "@tanstack/react-query";
import { getPiiAccess, piiAccessKey } from "../../lib/api/piiAccess";

/** A move archive holds everyone's data, so its export needs an open personal-data window (decision 2235).
 *  Shares the banner's cache: opening the window there unlocks the export at once. A check that is still
 *  running or has failed is `unknown`, never open: the caller keeps names and the action held back. */
export function useMoveWindowClosed(makerspaceId: number, enabled = true) {
  const access = useQuery({ queryKey: piiAccessKey(makerspaceId), queryFn: () => getPiiAccess(makerspaceId),
    refetchInterval: 60_000, enabled });
  const unknown = enabled && (!access.data || Boolean(access.error));
  return {
    closed: enabled && !unknown && access.data?.pii_visible === false,
    unknown,
    error: enabled ? access.error : null,
    retry: () => { void access.refetch(); },
  };
}

export type MoveWindow = ReturnType<typeof useMoveWindowClosed>;
