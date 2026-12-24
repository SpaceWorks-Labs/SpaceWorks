import { t } from "@lingui/core/macro";
import { useState, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { adjustPayload, emptyAdjust, type AdjustmentForm, type AdminProduct } from "./InventoryPanelShared";

/** The server refuses a stock write whose counts are no longer the ones the person was looking at. */
export const isStaleCount = (error: unknown) => error instanceof StructuredApiError && error.status === 409 && error.code === "stale_count";

/**
 * The two stock writes of the inventory screen: a correction and a move to the repair shelf (screens-02a-r2 F1).
 * Each sends the counts the person saw. After `stale_count` the new counts are loaded before the refusal is shown, so
 * the person checks them and presses again; what was typed stays.
 */
export function useStockWrites({ makerspaceId, editing, invalidate, onAdjusted }: {
  makerspaceId: number; editing: AdminProduct | null; invalidate: () => unknown; onAdjusted: (updated: AdminProduct) => void;
}) {
  const [adjustForm, setAdjustForm] = useState<AdjustmentForm>(emptyAdjust);
  // The item as it was when typing began: a later refetch must not quietly replace the counts the correction is based on.
  const [adjustFrom, setAdjustFrom] = useState<AdminProduct | null>(null);
  const [fixTarget, setFixTarget] = useState<AdminProduct | null>(null);
  const [fixQty, setFixQty] = useState("1");

  const reload = async (id: number) => {
    const [fresh] = await Promise.all([
      staffRequest<{ results: AdminProduct[] }>(`/admin/makerspace/${makerspaceId}/inventory?id=${id}&archived=all`).catch(() => null),
      invalidate(),
    ]);
    return fresh?.results.find(item => item.id === id) ?? null;
  };
  const adjust = useMutation({
    mutationFn: (item: AdminProduct) => {
      const seen = adjustFrom?.id === item.id ? adjustFrom : item;
      return staffRequest<AdminProduct>(`/admin/inventory/${item.id}/adjust-quantity`, {
        method: "POST", body: JSON.stringify({
          ...adjustPayload(adjustForm), expected_available: seen.available_quantity,
          expected_damaged: seen.damaged_quantity, expected_lost: seen.lost_quantity,
          expected_needs_fix: seen.needs_fix_quantity,
        }),
      });
    },
    onSuccess: updated => { clearAdjust(); onAdjusted(updated); },
    onError: async (error, item) => { if (isStaleCount(error)) setAdjustFrom(await reload(item.id)); },
  });
  const moveToFix = useMutation({
    mutationFn: () => {
      if (!fixTarget) return Promise.reject(new Error(t`Select an item first.`));
      return staffRequest(`/admin/inventory/${fixTarget.id}/needs-fix`, {
        method: "POST",
        body: JSON.stringify({ action: "shelve", quantity: Number(fixQty) || 1,
          expected_available: fixTarget.available_quantity, expected_needs_fix: fixTarget.needs_fix_quantity }),
      });
    },
    onSuccess: () => { openFix(null); invalidate(); },
    onError: async error => {
      if (!isStaleCount(error) || !fixTarget) return;
      const fresh = await reload(fixTarget.id);
      if (fresh) setFixTarget(current => current?.id === fresh.id ? fresh : current);
    },
  });

  function clearAdjust() { setAdjustForm(emptyAdjust); setAdjustFrom(null); }
  function changeAdjust(next: SetStateAction<AdjustmentForm>) { setAdjustFrom(current => current?.id === editing?.id ? current : editing); setAdjustForm(next); }
  function openFix(item: AdminProduct | null) {
    moveToFix.reset();
    setFixTarget(item);
    setFixQty(!item || item.available_quantity > 0 ? "1" : "0");
  }
  return { adjustForm, changeAdjust, clearAdjust, adjust, fixTarget, openFix, fixQty, setFixQty, moveToFix };
}
