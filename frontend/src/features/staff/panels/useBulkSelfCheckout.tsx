import { ph, plural, t } from "@lingui/core/macro";
import type { Key } from "react";
import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ConfirmDialog } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { inventoryRefusalText } from "./inventoryRefusals";
import type { AdminProduct } from "./InventoryPanelShared";

/** Inventory bulk bar: allow or stop public self-checkout for the selected items. The field is
 *  `public_self_checkout_enabled`; the bar used to call it "Enable QR" (persona-fx-lending F15). */
export function useBulkSelfCheckout({ makerspaceId, selectedIds, rows, invalidate, beforeOpen }: {
  makerspaceId: number; selectedIds: Key[]; rows: AdminProduct[]; invalidate: () => void; beforeOpen: () => void;
}) {
  const [confirm, setConfirm] = useState<boolean | null>(null);
  const [message, setMessage] = useState("");
  const [failures, setFailures] = useState<{ id: Key; text: string }[]>([]);
  useEffect(() => { setConfirm(null); setMessage(""); setFailures([]); }, [makerspaceId]);
  const mutation = useMutation({
    mutationFn: async (enabled: boolean) => {
      const ids = [...selectedIds];
      // Five at a time: a few hundred requests at once would flood the server and the browser's own queue (screens-02b S5).
      const results: PromiseSettledResult<unknown>[] = [];
      for (let start = 0; start < ids.length; start += 5) {
        results.push(...await Promise.allSettled(ids.slice(start, start + 5).map((id) => staffRequest(`/admin/inventory/${String(id)}`, {
          method: "PATCH", body: JSON.stringify({ public_self_checkout_enabled: enabled }),
        }))));
      }
      return {
        total: ids.length,
        succeeded: results.filter((result) => result.status === "fulfilled").length,
        failures: results.flatMap((result, index) => {
          if (result.status !== "rejected") return [];
          const id = ids[index], name = rows.find(row => row.id === id)?.name ?? t`Item #${ph({ id: String(id) })}`;
          return [{ id, text: t`${name} — ${ph({ inventoryRefusalText: inventoryRefusalText(result.reason) ?? t`Update failed.` })}` }];
        }),
      };
    },
    onSuccess: (result) => {
      setConfirm(null);
      const updated = plural(ph({ total: result.total }), { one: `${ph({ succeeded: result.succeeded })} of # item updated.`, other: `${ph({ succeeded: result.succeeded })} of # items updated.` });
      setMessage(result.failures.length ? t`${ph({ updated })} ${ph({ failuresCount: result.failures.length })} failed.` : updated);
      setFailures(result.failures);
      invalidate();
    },
  });
  const open = (enabled: boolean) => { setMessage(""); setFailures([]); beforeOpen(); setConfirm(enabled); };
  const count = selectedIds.length;
  return {
    message, failures,
    actions: [{ label: t`Allow self-checkout`, pending: mutation.isPending, onClick: () => open(true) },
      { label: t`Stop self-checkout`, pending: mutation.isPending, onClick: () => open(false) }],
    dialog: <ConfirmDialog open={confirm !== null} title={confirm ? t`Allow self-checkout` : t`Stop self-checkout`}
      message={confirm ? plural(count, { one: "Let members check out # selected item themselves by scanning its QR?", other: "Let members check out # selected items themselves by scanning their QR?" })
        : plural(count, { one: "Stop self-checkout for # selected item?", other: "Stop self-checkout for # selected items?" })}
      confirmLabel={confirm ? t`Allow` : t`Stop`} pending={mutation.isPending} error={mutation.error}
      onCancel={() => setConfirm(null)} onConfirm={() => { if (confirm !== null) mutation.mutate(confirm); }} />,
  };
}
