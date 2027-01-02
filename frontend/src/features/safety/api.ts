import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { TagOutState as TagOutAnswer } from "../../generated/api";
import { staffRequest } from "../../lib/api";

/** Lockout/tag-out (`safety.tagout`). Keys carry the space id so a space switch never serves another space's state. */
export type TagOutRow = {
  id: number; reason: string; started_at: string; ended_at: string | null;
  started_by_name: string | null; ended_by_name: string | null;
};
/** The optional fields are answered by tagging out only (`may_still_run` false never means the machine is off), but
 *  `offline_access_until` is told to every reader: until when a list already on an adapter admits people offline. */
export type TagOutState = Partial<Pick<TagOutAnswer,
  "stop_queued" | "may_still_run" | "unreachable" | "session_not_closed" | "offline_access_until">> & {
  tagged_out: boolean; current: TagOutRow | null; history: TagOutRow[]; can_tag_out: boolean; can_release: boolean;
};

export const safetyKeys = {
  tagout: (msId: number, machineId: number) => ["safety", "tagout", msId, machineId] as const,
};

const path = (machineId: number) => `/admin/machines/${machineId}/tagout`;

export function useTagOut(msId: number, machineId: number) {
  return useQuery({ queryKey: safetyKeys.tagout(msId, machineId),
    queryFn: ({ signal }) => staffRequest<TagOutState>(path(machineId), { signal }) });
}

/** Both mutations return the fresh state, so the cache is replaced rather than refetched. The other lists that show
 *  a tag-out are refreshed (UX-B P2): the machine's downtime ledger, the space schedule's downtime layer
 *  (`scheduleKey`), the supervised-session machine picker (`supervisedKeys.machines`, "locked out") and the
 *  viewer's own machine access (`accessKeys.mine`, the locked-out banner). Literal prefixes avoid importing those
 *  feature modules here. */
function useTagOutMutation<Body>(msId: number, machineId: number, suffix: string) {
  const client = useQueryClient();
  return useMutation({
    // After a failure the panel must say what is true, so it reads the state again (the answer may only be lost).
    onError: () => { void client.invalidateQueries({ queryKey: safetyKeys.tagout(msId, machineId) }); },
    // A release must never wait for the connection: the machine may have been tagged out again since. A tag-out may.
    networkMode: suffix === "/release" ? "always" : "online",
    mutationFn: (body: Body) => staffRequest<TagOutState>(`${path(machineId)}${suffix}`,
      { method: "POST", body: JSON.stringify(body) }),
    onSuccess: data => {
      client.setQueryData(safetyKeys.tagout(msId, machineId), data);
      for (const queryKey of [["machine-downtime", machineId], ["schedule", msId], ["member-machines", msId], ["member", msId, "machine-access"], ["device-adapters"], ["printer-bindings"]]) {
        void client.invalidateQueries({ queryKey });
      }
    },
  });
}

export const useTagOutStart = (msId: number, machineId: number) =>
  useTagOutMutation<{ reason: string }>(msId, machineId, "");
export const useTagOutRelease = (msId: number, machineId: number) =>
  useTagOutMutation<{ note: string }>(msId, machineId, "/release");
