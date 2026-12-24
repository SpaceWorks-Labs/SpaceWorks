import { useQuery } from "@tanstack/react-query";
import { getPiiAccess, piiAccessKey } from "../../lib/api/piiAccess";

/** A move archive holds everyone's data, so its export needs an open personal-data window (decision 2235).
 *  Shares the banner's cache: opening the window there unlocks the export at once. While the state is
 *  unknown this stays false and the server decides. */
export function useMoveWindowClosed(makerspaceId: number, enabled = true) {
  const access = useQuery({ queryKey: piiAccessKey(makerspaceId), queryFn: () => getPiiAccess(makerspaceId),
    refetchInterval: 60_000, enabled });
  return enabled && access.data?.pii_visible === false;
}
