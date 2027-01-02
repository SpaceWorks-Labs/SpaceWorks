import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { QuantityStepper } from "../QuantityStepper";
import { typedNumberOrNaN } from "../../../lib/typedNumber";
import { RequestFlowDialog } from "./RequestFlowDialog";
import type { HardwareRequest } from "./Queues";

type AcceptedQuantity = { item_id: number; quantity: number };

export function AcceptRequestModal({
  row,
  open,
  pending,
  error,
  onClose,
  onSubmit,
}: {
  row: HardwareRequest | null;
  open: boolean;
  pending: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (acceptedQuantities: AcceptedQuantity[]) => void;
}) {
  const [quantities, setQuantities] = useState<Record<number, number>>({});

  useEffect(() => {
    if (!open || !row) return;
    // Default to full accept; the manager dials each line down as needed.
    setQuantities(Object.fromEntries(row.items.map((item) => [item.id, item.requested_quantity])));
  }, [open, row]);

  // r4 F4 (decision 2326): an emptied line is held as NaN and blocks Accept; it is never accepted as 0 (declined).
  const blank = Object.values(quantities).some((value) => Number.isNaN(value));
  const total = Object.values(quantities).reduce((sum, value) => sum + (Number.isNaN(value) ? 0 : value), 0);
  const canSubmit = total > 0 && !blank && !pending;

  return (
    <RequestFlowDialog open={open} onClose={onClose} title={row ? t`Accept request #${ph({ id: row.id })}` : t`Accept request`}
      formId="accept-request-form" pending={pending} canSubmit={canSubmit} submitLabel={t`Accept`}>
      <form
        id="accept-request-form"
        className="grid gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (!row || !canSubmit) return;
          onSubmit(row.items.map((item) => ({ item_id: item.id, quantity: quantities[item.id] ?? item.requested_quantity })));
        }}
      >
        <p className="text-sm text-muted">
          {t`Accept up to the requested quantity per item. Lower a line to approve a partial amount; set 0 to decline that item (at least one unit must be accepted).`}</p>
        <div className="grid gap-2">
          {row?.items.map((item) => (
            <label key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line p-3 text-sm">
              <span className="min-w-0 flex-1 basis-40 break-words">
                <span className="font-medium text-ink">{item.product_name}</span>
                <span className="ml-1 text-xs text-muted">{t`(requested ${ph({ requested: item.requested_quantity })})`}</span>
              </span>
              <QuantityStepper
                label={item.product_name}
                max={item.requested_quantity}
                value={Number.isNaN(quantities[item.id]) ? "" : quantities[item.id] ?? item.requested_quantity}
                disabled={pending}
                onValueChange={(value) =>
                  setQuantities((current) => ({
                    ...current,
                    [item.id]: ((typed) => Number.isNaN(typed) ? typed : Math.max(0, Math.min(item.requested_quantity, typed)))(typedNumberOrNaN(value, 0, "en-US")),
                  }))
                }
              />
            </label>
          ))}
        </div>
        {blank ? <p className="text-xs text-warn-ink">{t`Fill in every quantity. Use 0 to decline an item.`}</p> : null}
        {total === 0 && !blank ? <p className="text-xs text-warn-ink">{t`Accept at least one unit, or reject the request instead.`}</p> : null}
        {error ? <p className="rounded-md border border-danger-line bg-panel px-3 py-2 text-sm text-danger">{error}</p> : null}
      </form>
    </RequestFlowDialog>
  );
}
