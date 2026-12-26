import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ErrorText, Field, Modal } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import type { ToBuyItem } from "./ProcurementPanelRows";
import { BoxArt } from "../../../components/BoxSpinner";
import { readTypedNumber } from "../../../lib/typedNumber";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/**
 * Credits a received to-buy item back to the machine consumable that raised it, once. Used
 * when the item reached Received without "Mark bought" (which refills in the same step).
 */
export function RefillConsumableDialog({ item, onClose, onDone }: { item: ToBuyItem; onClose: () => void; onDone: () => void }) {
  const [amount, setAmount] = useState("");
  useUnsavedWork(amount !== "");
  const read = readTypedNumber(amount, 2); // grams, by the shared reader (line-web-04b r6)
  const refill = useMutation({
    mutationFn: () => staffRequest<ToBuyItem>(`/procurement/to-buy/${item.id}/refill-consumable`,
      { method: "POST", body: JSON.stringify({ amount: read.state === "number" ? read.exact : "" }) }),
    onSuccess: () => { onDone(); onClose(); },
  });
  const ready = read.state === "number" && read.value > 0;
  return <Modal open onClose={onClose} title={t`Refill consumable from ${ph({ name: item.name })}`}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); if (ready) refill.mutate(); }}>
      <p className="text-sm text-muted">{t`Adds what arrived to the machine consumable this request came from. It can only be credited once.`}</p>
      <Field label={t`Amount received (grams)`} error={read.state === "unreadable" ? t`Enter an amount like 12.50.` : undefined}><input className="desk-input" inputMode="decimal" required value={amount}
        onChange={event => setAmount(event.target.value)} /></Field>
      <ErrorText message={refill.error?.message} />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!ready || refill.isPending}>{refill.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Refill`}</button>
      </div>
    </form>
  </Modal>;
}
