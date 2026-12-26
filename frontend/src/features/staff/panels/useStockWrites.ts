import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast, toastSession } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { adjustPayload, adjustUnreadable, emptyAdjust, type AdjustmentForm, type AdminProduct } from "./InventoryPanelShared";
import { isStaleCount, LostStockAnswer, useLostStockAnswers, type StockCounts } from "./lostStockAnswer";
import { tellStockElsewhere } from "./stockNotice";

const signed = (value: number) => value > 0 ? `+${value}` : String(value);
const countsOf = (item: AdminProduct): StockCounts => ({ available_quantity: item.available_quantity, needs_fix_quantity: item.needs_fix_quantity,
  damaged_quantity: item.damaged_quantity, lost_quantity: item.lost_quantity });

/**
 * The two stock writes of the inventory screen: a correction and a move to the repair shelf (screens-02a-r2 F1).
 * Each sends the counts the person saw. After `stale_count` the new counts are loaded before the refusal is shown, so
 * the person checks them and presses again; what was typed stays. After a lost answer see `useLostStockAnswers`.
 */
export function useStockWrites({ makerspaceId, editing, invalidate, onAdjusted }: {
  makerspaceId: number; editing: AdminProduct | null; invalidate: () => unknown; onAdjusted: (updated: AdminProduct) => void;
}) {
  const [adjustForm, setAdjustForm] = useState<AdjustmentForm>(emptyAdjust);
  // The item as it was when typing began: a later refetch must not quietly replace the counts the correction is based on.
  const [adjustFrom, setAdjustFrom] = useState<AdminProduct | null>(null);
  const [fixTarget, setFixTarget] = useState<AdminProduct | null>(null);
  const [fixQty, setFixQty] = useState("1");
  const send = useLostStockAnswers<AdminProduct>(makerspaceId);
  // screens-02a-r4 F1: an answer may come after another item was opened. It may only touch the form of its own item.
  const openItem = useRef<number | null>(null);
  const openFixItem = useRef<number | null>(null);
  useEffect(() => { openItem.current = editing?.id ?? null; openFixItem.current = fixTarget?.id ?? null; }, [editing?.id, fixTarget?.id]);
  // screens-02a-r5 F3: once the screen is left, no item is open, so a late refusal is told on the next screen.
  useEffect(() => () => { openItem.current = null; openFixItem.current = null; }, []);
  const tellElsewhere = (error: unknown, name: string, session: number | undefined) => { tellStockElsewhere(error, name, session); void invalidate(); };

  const reload = async (id: number) => {
    const [fresh] = await Promise.all([
      staffRequest<{ results: AdminProduct[] }>(`/admin/makerspace/${makerspaceId}/inventory?id=${id}&archived=all`).catch(() => null),
      invalidate(),
    ]);
    return fresh?.results.find(item => item.id === id) ?? null;
  };
  // The variables hold the counts and the amount of the press, so a write that waits for the connection cannot pick up newer ones.
  const adjust = useMutation({
    mutationFn: ({ seen, change }: { seen: AdminProduct; change: ReturnType<typeof adjustPayload> }) => send({ id: seen.id, name: seen.name, seen: countsOf(seen),
      change: t`Correction: ${ph({ available: signed(change.delta_available) })} available, ${ph({ damaged: signed(change.delta_damaged) })} damaged, ${ph({ lost: signed(change.delta_lost) })} lost`,
      delta: { available_quantity: change.delta_available, damaged_quantity: change.delta_damaged, lost_quantity: change.delta_lost },
      post: expected => staffRequest<AdminProduct>(`/admin/inventory/${seen.id}/adjust-quantity`, {
        method: "POST", body: JSON.stringify({ ...change, expected_available: expected.available_quantity,
          expected_damaged: expected.damaged_quantity, expected_lost: expected.lost_quantity, expected_needs_fix: expected.needs_fix_quantity }),
      }) }),
    onMutate: () => toastSession(),
    onSuccess: ({ item, saved }, _sent, session) => {
      if (openItem.current === item.id) { clearAdjust(); onAdjusted(item); } else void invalidate();
      if (saved && session === toastSession()) toast(saved);
    },
    onError: async (error, { seen }, session) => {
      if (openItem.current !== seen.id) { tellElsewhere(error, seen.name, session); return; }
      if (isStaleCount(error)) { const fresh = await reload(seen.id); if (openItem.current === seen.id) setAdjustFrom(fresh); }
      else if (error instanceof LostStockAnswer && error.now) { clearAdjust(); onAdjusted(error.now); }
    },
  });
  const moveToFix = useMutation({
    mutationFn: ({ target, quantity }: { target: AdminProduct | null; quantity: number }) => {
      if (!target) return Promise.reject(new Error(t`Select an item first.`));
      return send({ id: target.id, name: target.name, seen: countsOf(target), change: t`Move ${ph({ quantity })} to the repair shelf`,
        delta: { available_quantity: -quantity, needs_fix_quantity: quantity },
        post: expected => staffRequest<AdminProduct>(`/admin/inventory/${target.id}/needs-fix`, {
          method: "POST", body: JSON.stringify({ action: "shelve", quantity,
            expected_available: expected.available_quantity, expected_needs_fix: expected.needs_fix_quantity }),
        }) });
    },
    onMutate: () => toastSession(),
    onSuccess: ({ saved }, { target }, session) => { if (openFixItem.current === target?.id) openFix(null); invalidate(); if (saved && session === toastSession()) toast(saved); },
    onError: async (error, { target }, session) => {
      if (target && openFixItem.current !== target.id) { tellElsewhere(error, target.name, session); return; }
      const lost = error instanceof LostStockAnswer ? error.now as AdminProduct | null : null;
      if (!target || !(lost || isStaleCount(error))) return;
      const fresh = lost ?? await reload(target.id);
      if (lost) { setFixQty(""); void invalidate(); }
      if (fresh) setFixTarget(current => current?.id === fresh.id ? fresh : current);
    },
  });

  useEffect(() => { clearAdjust(); if (!adjust.isPending) adjust.reset(); }, [editing?.id]);
  const adjustError = adjust.variables?.seen.id === editing?.id ? adjust.error : null;
  function clearAdjust() { setAdjustForm(emptyAdjust); setAdjustFrom(null); }
  function changeAdjust(next: SetStateAction<AdjustmentForm>) { setAdjustFrom(current => current?.id === editing?.id ? current : editing); setAdjustForm(next); }
  function applyAdjust(item: AdminProduct) { if (!adjustUnreadable(adjustForm)) adjust.mutate({ seen: adjustFrom?.id === item.id ? adjustFrom : item, change: adjustPayload(adjustForm) }); }
  // line-web-04b r6: a whole number the item has on its shelf; an emptied or part number moves nothing, never 1.
  const fixCount = parseIntegerDraft(fixQty, 1, fixTarget?.available_quantity ?? 0);
  function applyFix() { if (fixCount.value !== null) moveToFix.mutate({ target: fixTarget, quantity: fixCount.value }); }
  function openFix(item: AdminProduct | null) {
    moveToFix.reset();
    setFixTarget(item);
    setFixQty(!item || item.available_quantity > 0 ? "1" : "0");
  }
  return { adjustForm, changeAdjust, clearAdjust, adjust, adjustError, applyAdjust, fixTarget, openFix, fixQty, fixCount, setFixQty, moveToFix, applyFix };
}
