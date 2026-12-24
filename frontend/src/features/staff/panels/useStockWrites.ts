import { t } from "@lingui/core/macro";
import { useState, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { adjustPayload, emptyAdjust, type AdjustmentForm, type AdminProduct } from "./InventoryPanelShared";
import { isStaleCount, LostStockAnswer, useLostStockAnswers, type StockCounts } from "./lostStockAnswer";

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

  const reload = async (id: number) => {
    const [fresh] = await Promise.all([
      staffRequest<{ results: AdminProduct[] }>(`/admin/makerspace/${makerspaceId}/inventory?id=${id}&archived=all`).catch(() => null),
      invalidate(),
    ]);
    return fresh?.results.find(item => item.id === id) ?? null;
  };
  // The variables hold the counts and the amount of the press, so a write that waits for the connection cannot pick up newer ones.
  const adjust = useMutation({
    mutationFn: ({ seen, change }: { seen: AdminProduct; change: ReturnType<typeof adjustPayload> }) => send(seen.id, countsOf(seen),
      { available_quantity: change.delta_available, damaged_quantity: change.delta_damaged, lost_quantity: change.delta_lost },
      expected => staffRequest<AdminProduct>(`/admin/inventory/${seen.id}/adjust-quantity`, {
        method: "POST", body: JSON.stringify({ ...change, expected_available: expected.available_quantity,
          expected_damaged: expected.damaged_quantity, expected_lost: expected.lost_quantity, expected_needs_fix: expected.needs_fix_quantity }),
      })),
    onSuccess: ({ item, saved }) => { clearAdjust(); onAdjusted(item); if (saved) toast(saved); },
    onError: async (error, { seen }) => {
      if (isStaleCount(error)) setAdjustFrom(await reload(seen.id));
      else if (error instanceof LostStockAnswer && error.now) { clearAdjust(); onAdjusted(error.now); }
    },
  });
  const moveToFix = useMutation({
    mutationFn: ({ target, quantity }: { target: AdminProduct | null; quantity: number }) => {
      if (!target) return Promise.reject(new Error(t`Select an item first.`));
      return send(target.id, countsOf(target), { available_quantity: -quantity, needs_fix_quantity: quantity },
        expected => staffRequest<AdminProduct>(`/admin/inventory/${target.id}/needs-fix`, {
          method: "POST", body: JSON.stringify({ action: "shelve", quantity,
            expected_available: expected.available_quantity, expected_needs_fix: expected.needs_fix_quantity }),
        }));
    },
    onSuccess: ({ saved }) => { openFix(null); invalidate(); if (saved) toast(saved); },
    onError: async (error, { target }) => {
      const lost = error instanceof LostStockAnswer ? error.now as AdminProduct | null : null;
      if (!target || !(lost || isStaleCount(error))) return;
      const fresh = lost ?? await reload(target.id);
      if (lost) { setFixQty(""); void invalidate(); }
      if (fresh) setFixTarget(current => current?.id === fresh.id ? fresh : current);
    },
  });

  function clearAdjust() { setAdjustForm(emptyAdjust); setAdjustFrom(null); }
  function changeAdjust(next: SetStateAction<AdjustmentForm>) { setAdjustFrom(current => current?.id === editing?.id ? current : editing); setAdjustForm(next); }
  function applyAdjust(item: AdminProduct) { adjust.mutate({ seen: adjustFrom?.id === item.id ? adjustFrom : item, change: adjustPayload(adjustForm) }); }
  function applyFix() { moveToFix.mutate({ target: fixTarget, quantity: Number(fixQty) || 1 }); }
  function openFix(item: AdminProduct | null) {
    moveToFix.reset();
    setFixTarget(item);
    setFixQty(!item || item.available_quantity > 0 ? "1" : "0");
  }
  return { adjustForm, changeAdjust, clearAdjust, adjust, applyAdjust, fixTarget, openFix, fixQty, setFixQty, moveToFix, applyFix };
}
