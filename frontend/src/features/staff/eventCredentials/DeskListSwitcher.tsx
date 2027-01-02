// D22: the check-in desk can switch from "Entry" to an extra list (swag, a meal, a workshop) with `?list=<id>`
// in the address, so a desk can be bookmarked or shared. In list mode a scan collects from that list instead of
// recording entry; the collection can be undone for 60 seconds, and a waitlisted guest needs an explicit override.
import { ph, t } from "@lingui/core/macro";
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import { staffRequest } from "../../../lib/api";
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorBlock } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { adminBase, useStaffQuery, type CheckInList, type ListEligibility } from "../eventParticipation/api";
import { LIST_REASONS } from "../eventParticipation/CheckInListRow";
import { orderLists } from "../eventParticipation/CheckInListsPanel";
import { deskFeedback } from "./deskFeedback";

export function useDeskList(eventId: number, enabled: boolean) {
  const [params, setParams] = useSearchParams();
  const lists = useStaffQuery<CheckInList[]>(eventId, "/checkin-lists/", enabled);
  const open = orderLists(lists.data ?? []).filter((list) => !list.archived);
  const wanted = params.get("list");
  const active = open.find((list) => String(list.id) === wanted) ?? null;
  const choose = (id: string) => setParams((previous) => { const next = new URLSearchParams(previous); if (id) next.set("list", id); else next.delete("list"); return next; });
  return { open, active, choose, lists, unresolved: Boolean(wanted) && !active };
}

export function DeskListSwitcher({ open, active, choose, lists, unresolved }: ReturnType<typeof useDeskList>) {
  const select = open.length ? <label className="grid gap-1 text-sm text-ink">{t`Desk`}
    <select className="desk-input" value={active?.id ?? (unresolved ? "missing" : "")} onChange={(event) => choose(event.target.value)}>
      {unresolved ? <option value="missing" disabled>{t`Choose a desk`}</option> : null}
      <option value="">{t`Entry check-in`}</option>
      {open.map((list) => <option key={list.id} value={list.id}>{list.name}</option>)}
    </select></label> : null;
  if (!unresolved) return select;
  if (lists.isPending) return <LogoLoader label={t`Loading this desk…`} size={48} className="min-h-24 py-3" />;
  return <div className="grid gap-3">
    {lists.error ? <ErrorBlock error={lists.error} onRetry={() => void lists.refetch()} /> : null}
    <p role={lists.error ? undefined : "alert"} className="text-sm text-danger">{t`The list this desk hands out from is not available, so scanning is off. Nobody is checked in by mistake.`}</p>
    {select ?? <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => choose("")}>{t`Use this desk for entry check-in`}</button>}
  </div>;
}

/** Collects one guest from `list`. Returns a refusal reason (already translated) or null on success. */
export async function collectFromList(eventId: number, list: CheckInList, registrationId: number, name: string, override = false): Promise<{ reason: string; code: string } | null> {
  try {
    const value = await staffRequest<ListEligibility>(`${adminBase(eventId)}/checkin-lists/${list.id}/scan/`, { method: "POST",
      body: JSON.stringify({ operation_id: crypto.randomUUID(), registration_id: registrationId, ...(override ? { override: true } : {}) }) });
    deskFeedback(true);
    const left = value.undo_until ? new Date(value.undo_until).getTime() - Date.now() : 0;
    toast(t`${name} collected from ${ph({ listName: list.name })}.`, left > 1000 && value.scan_id ? { duration: Math.min(left, 60_000), undoKey: `checkin-list-scan-${value.scan_id}`,
      undo: async () => { await staffRequest(`${adminBase(eventId)}/checkin-lists/${list.id}/scan/${value.scan_id}/undo/`, { method: "POST", body: "{}" }); } } : {});
    return null;
  } catch (cause) {
    deskFeedback(false);
    const code = (cause as { code?: string }).code ?? "";
    return { code, reason: LIST_REASONS()[code] ?? (cause instanceof Error ? cause.message : t`Could not record that collection.`) };
  }
}

/** Mounts the switcher and reports the chosen list upward, so the scanner can stay free of list state. */
export function DeskListSwitch({ eventId, onActive }: { eventId: number; onActive: (list: CheckInList | null, blocked: boolean) => void }) {
  const desk = useDeskList(eventId, true);
  const id = desk.active?.id ?? null;
  useEffect(() => { onActive(desk.active, desk.unresolved); }, [id, desk.unresolved]); // eslint-disable-line react-hooks/exhaustive-deps -- reports the active list when its id changes, and whether a desk named in the address is still missing; `desk.active` and `onActive` are new objects/closures each render and would loop the parent
  return <DeskListSwitcher {...desk} />;
}
