import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { Field, Modal, SegmentedControl } from "../../../components/ui";
import { staffShopError, type StockMove } from "./staffShopApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export type StockTarget = { variantId: number; label: string; onHand: number };
type Mode = "restock" | "adjust";
const ADJUST_KINDS = [{ value: "count", label: t`Shelf count` }, { value: "damage", label: t`Damaged` }, { value: "internal_use", label: t`Used in the space` }];

/**
 * Restock adds what arrived. An adjustment records why the count changed: a shelf count sets the
 * difference to the counted number; damage and internal use take items out. Every move is kept in history.
 */
export function ShopStockDialog({ target, mode, pending, error, onClose, onSubmit }: {
  target: StockTarget; mode: Mode; pending: boolean; error: unknown; onClose: () => void; onSubmit: (move: StockMove) => void;
}) {
  const [kind, setKind] = useState<StockMove["kind"]>(mode === "restock" ? "restock" : "count");
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  useUnsavedWork([value, reason].some(Boolean));
  const read = parseIntegerDraft(value, kind === "count" ? 0 : 1);
  const number = read.value ?? Number.NaN;
  const valid = read.value !== null;
  // Damage and internal use are a signed delta. A count sends what was counted: the server takes the
  // difference from the record as it is when saved. A sale made before the count is therefore not undone,
  // but one made between counting and saving cannot be told apart, so the dialog says to save at once.
  const quantity = kind === "restock" ? number : kind === "count" ? number - target.onHand : -number;
  const canSubmit = !pending && valid && (kind === "count" || quantity !== 0) && (kind === "restock" || Boolean(reason.trim()));
  const itemLabel = target.label;
  const label = kind === "restock" ? t`How many arrived` : kind === "count" ? t`Counted on the shelf` : t`How many to take out`;
  return <Modal open onClose={() => { if (!pending) onClose(); }} title={mode === "restock" ? t`Restock ${itemLabel}` : t`Adjust ${itemLabel}`}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" className="desk-button min-h-11" onClick={onClose} disabled={pending}>{t`Close`}</button>
      <button type="submit" form="shop-stock" className="desk-button-primary min-h-11" disabled={!canSubmit}>
        {pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record`}</button></div>}>
    <form id="shop-stock" className="grid gap-4" onSubmit={event => {
      event.preventDefault();
      if (!canSubmit) return;
      onSubmit(kind === "count" ? { kind, counted: number, reason: reason.trim() } : { kind, quantity, reason: reason.trim() });
    }}>
      <p className="text-sm text-muted">{t`On hand now: `}<span className="font-semibold tabular-nums text-ink">{target.onHand}</span></p>
      {mode === "adjust" ? <SegmentedControl label={t`Why the count changes`} value={kind} options={ADJUST_KINDS} onChange={next => setKind(next as StockMove["kind"])} /> : null}
      <Field label={label} error={value ? read.error ?? undefined : undefined}><input className="desk-input min-h-11 w-32 tabular-nums" type="number" min={0} step={1} value={shownBoxText(value)}
        onChange={event => setValue(boxText(event.target))} /></Field>
      {kind === "count" ? <p className="text-sm text-muted">{t({ id: "shop.stock.saveAfterCounting",
        message: "Save straight after counting. Count again if something was sold in between." })}</p> : null}
      {kind === "count" && valid ? <LiveStatus className="text-sm">{quantity === 0 ? t`No change.` : t`${ph({ sign: quantity > 0 ? "+" : "" })}${quantity} against the record.`}</LiveStatus> : null}
      <Field label={kind === "restock" ? t`Note (optional)` : t`Reason`}><input className="desk-input min-h-11" value={reason}
        onChange={event => setReason(event.target.value)} /></Field>
      {error ? <p role="alert" className="text-sm text-danger">{staffShopError(error)}</p> : null}
    </form>
  </Modal>;
}
