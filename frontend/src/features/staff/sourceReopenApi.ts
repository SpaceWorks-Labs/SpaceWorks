import { staffRequest } from "../../lib/api";

/** Whether a move has paused a space, and whether the pause may end now. */
export type SourcePause = {
  state: "open" | "paused" | "migrated_out";
  can_reopen: boolean;
  reason: "" | "migrated_out" | "running" | "held";
  lease_expires_at: string | null;
  fencing_token: number;
};

const base = (makerspaceId: number) => `/admin/makerspace/${makerspaceId}/tenant-migration`;

export const sourcePauseKey = (makerspaceId: number) => ["tenant-migration", makerspaceId, "pause"] as const;
export const getSourcePause = (makerspaceId: number) => staffRequest<SourcePause>(`${base(makerspaceId)}/source-pause`);
export const endSourcePause = (makerspaceId: number, payload: { confirm: string; fencing_token: number }) =>
  staffRequest<SourcePause>(`${base(makerspaceId)}/source-pause`, { method: "POST", body: JSON.stringify(payload) });
export const forceReopenSource = (makerspaceId: number, pairingId: string, confirm: string) =>
  staffRequest<void>(`${base(makerspaceId)}/pairings/${pairingId}/force-reopen`, { method: "POST", body: JSON.stringify({ confirm }) });
