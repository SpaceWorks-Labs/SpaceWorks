import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { formatTime } from "../../../lib/format";
import { communicationKeys } from "../eventCommunicationsApi";
import type { BroadcastCampaign, BroadcastDraft } from "./broadcastApi";

export type AutosaveState = { saving: boolean; failed: boolean; conflict: boolean; savedAt: string | null };
const DELAY_MS = 1500;
const content = (draft: Omit<BroadcastDraft, "render_schema_version">) => ({ subject: draft.subject, body: draft.body, statuses: draft.statuses,
  attendance: draft.attendance, design: draft.design, ctas: draft.ctas ?? [] });
export const draftDigest = (draft: Omit<BroadcastDraft, "render_schema_version">) => JSON.stringify(content(draft));
export const draftComplete = (draft: BroadcastDraft) => !!draft.subject.trim() && !!draft.body.trim() && draft.statuses.length > 0;

/**
 * Server-side draft autosave (X41, parity B22): a versioned PATCH of the author's own private draft. A draft
 * belongs to its author only (others get a 404), there is one per author and event. Only one save runs at a
 * time, so each one carries the version the last returned; `flush` saves the newest text and resolves with the
 * stored draft, or with null when it could not be saved.
 */
export function useDraftAutosave(tenant: number, event: number, saved: BroadcastCampaign | null, draft: BroadcastDraft, onSaved: (row: BroadcastCampaign) => void) {
  const client = useQueryClient();
  const [state, setState] = useState<AutosaveState>({ saving: false, failed: false, conflict: false, savedAt: null });
  const version = useRef(saved?.version ?? 0);
  const last = useRef(saved ? draftDigest(saved) : "");
  const savedId = useRef(saved?.id ?? null);
  const latest = useRef(draft); latest.current = draft;
  const running = useRef<Promise<BroadcastCampaign | null> | null>(null);
  // A newly opened or reopened draft is the saved baseline; any difference from it is unsaved work.
  if (saved && saved.id !== savedId.current) { savedId.current = saved.id; last.current = draftDigest(saved); version.current = saved.version; }
  const save = useMutation({
    mutationFn: (body: { operation_id: string; expected_version: number; draft: ReturnType<typeof content> }) => staffRequest<BroadcastCampaign>(`/admin/events/${event}/broadcasts/${saved!.id}/`, { method: "PATCH", headers: { "Idempotency-Key": body.operation_id }, body: JSON.stringify(body) }),
    onSuccess: row => { version.current = row.version; setState({ saving: false, failed: false, conflict: false, savedAt: new Date().toISOString() }); onSaved(row); void client.invalidateQueries({ queryKey: communicationKeys.campaigns(tenant, event) }); },
    onError: (error: unknown) => { last.current = ""; setState(value => ({ ...value, saving: false, failed: true, conflict: (error as { status?: number })?.status === 409 })); },
  });
  useEffect(() => { if (saved && saved.version > version.current) version.current = saved.version; }, [saved]);
  const digest = draftDigest(draft);
  const dirty = digest !== last.current;
  const ready = !!saved && saved.status === "draft" && dirty && draftComplete(draft) && !state.conflict && !state.saving;
  const send = async (stored: BroadcastCampaign | null): Promise<BroadcastCampaign | null> => {
    const next = latest.current;
    if (!stored || stored.status !== "draft" || !draftComplete(next)) return null;
    if (last.current === draftDigest(next)) return stored;
    last.current = draftDigest(next);
    setState(value => ({ ...value, saving: true, failed: false }));
    try { return await save.mutateAsync({ operation_id: crypto.randomUUID(), expected_version: version.current, draft: content(next) }); }
    catch { return null; }
  };
  const flush = (): Promise<BroadcastCampaign | null> => {
    if (state.conflict) return Promise.resolve(null);
    const run = running.current ? running.current.then(send) : send(saved);
    running.current = run;
    void run.finally(() => { if (running.current === run) running.current = null; });
    return run;
  };
  useEffect(() => {
    if (!ready || state.failed) return;
    const timer = setTimeout(() => { void flush(); }, DELAY_MS);
    return () => clearTimeout(timer);
    // `flush` reads the latest render; the digest captures every content change.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `flush` is recreated every render and would restart the debounce timer on each one
  }, [ready, digest, state.failed]);
  return { state, flush, dirty, pending: ready || save.isPending };
}

/** The quiet status line under the message, in the words staff see while they write. */
export function draftStatusText(state: AutosaveState, dirty: boolean, hasDraft: boolean) {
  if (state.conflict) return t`This draft changed in another tab. Reopen it to keep editing.`;
  if (state.saving) return t`Saving…`;
  if (state.failed && dirty) return t`Couldn't save`;
  if (dirty) return t`Unsaved changes`;
  if (hasDraft && state.savedAt) return t`Draft saved · ${ph({ savedAt: formatTime(state.savedAt) })}`;
  if (hasDraft) return t`Draft saved`;
  return t`Changes are saved as a draft automatically.`;
}

/** Discard the author's own draft (DELETE; only a draft can go). */
export function useDraftDiscard(tenant: number, event: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (campaignId: number) => staffRequest<void>(`/admin/events/${event}/broadcasts/${campaignId}/`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: communicationKeys.campaigns(tenant, event) }),
  });
}

/** Ask before the tab closes while work is unsaved. */
export function useUnsavedGuard(active: boolean) {
  useEffect(() => {
    if (!active) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [active]);
}
