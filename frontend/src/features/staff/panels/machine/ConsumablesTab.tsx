import { ph, t } from "@lingui/core/macro";
import { machineRefusalText } from "../../machineRefusals";
import { isRetryable } from "../../../../lib/api/errors";
import { ConfirmDialog, ErrorText, ListRow, StatusPill, OverflowMenu } from "../../../../components/ui";
import { MachineTabContent } from "./MachineTabContent";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getConsumableCandidates,
  getMachineConsumables,
  linkMachineConsumable,
  logMachineConsumption,
  machineKeys,
  unlinkMachineConsumable,
  type ConsumableMeasurement,
  type MachineConsumable,
} from "../../machinesApi";
import { invalidateInventoryViews } from "../../queryInvalidation";
import { BoxArt } from "../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

export function ConsumablesTab({ machineId, canEdit, canOperate }: {
  machineId: number;
  canEdit: boolean;
  canOperate: boolean;
}) {
  const queryClient = useQueryClient();
  const [measurement, setMeasurement] = useState<ConsumableMeasurement>("count");
  const [productId, setProductId] = useState("");
  const [label, setLabel] = useState("");
  const [remaining, setRemaining] = useState("");
  const [lowThreshold, setLowThreshold] = useState("");
  const [note, setNote] = useState("");
  useUnsavedWork([label, remaining, lowThreshold, note].some(Boolean));
  const [unlinking, setUnlinking] = useState<MachineConsumable | null>(null);
  const consumables = useQuery({
    queryKey: machineKeys.consumables(machineId),
    queryFn: () => getMachineConsumables(machineId),
  });
  const candidates = useQuery({
    queryKey: machineKeys.consumableCandidates(machineId),
    queryFn: () => getConsumableCandidates(machineId),
    enabled: canEdit,
  });
  const items = consumables.data ?? [];
  const linkedProducts = new Set(items.flatMap((item) => item.product ? [item.product] : []));
  const eligible = (candidates.data ?? []).filter((item) => !linkedProducts.has(item.id));
  // UX-B P2 stale lists: a link, unlink or logged use also changes the space's merged consumables list and,
  // for a count consumable, the inventory product's stock. The tab has no space id, so those lists are
  // refreshed by key prefix; only mounted queries refetch.
  const refresh = () => invalidateInventoryViews(queryClient);
  const link = useMutation({
    mutationFn: () => linkMachineConsumable(machineId, measurement === "count" ? {
      measurement,
      product_id: Number(productId),
      low_threshold: lowThreshold || null,
      note: note.trim(),
    } : {
      measurement,
      label: label.trim(),
      remaining: remaining || "0",
      low_threshold: lowThreshold || null,
      note: note.trim(),
    }),
    onSuccess: async () => {
      setProductId(""); setLabel(""); setRemaining(""); setLowThreshold(""); setNote("");
      await refresh();
    },
  });
  const unlink = useMutation({
    mutationFn: (id: number) => unlinkMachineConsumable(machineId, id),
    onSuccess: async () => { setUnlinking(null); await refresh(); },
  });
  const unlinkingName = unlinking ? unlinking.product_name ?? unlinking.label : "";

  return (
    <section className="grid gap-3">
      <h3 className="title-section">{t`Consumables`}</h3>
      <MachineTabContent query={consumables} resource={t`consumables`} empty={!items.length} message={t`No consumables linked. Add the first consumable.`}>
      <div className="grid gap-2">
        {items.map((item) => (
          <ConsumableRow key={item.id} item={item} machineId={machineId} canOperate={canOperate}
            canEdit={canEdit} removing={unlink.isPending} onRemove={() => setUnlinking(item)}
            onLogged={refresh} />
        ))}
      </div>
      </MachineTabContent>
      {canEdit ? (
        <form className="grid gap-2 rounded-md border border-line bg-bg p-3"
          onSubmit={(event) => { event.preventDefault(); link.mutate(); }}>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="eyebrow grid gap-1">{t`Measurement`}<select className="desk-input" value={measurement}
                onChange={(event) => setMeasurement(event.target.value as ConsumableMeasurement)}>
                <option value="count">{t`Count (inventory)`}</option>
                <option value="grams">{t`Grams (local ledger)`}</option>
              </select>
            </label>
            {measurement === "count" ? (
              <label className="eyebrow grid gap-1">{t`Inventory product`}<select className="desk-input" value={productId} onChange={(event) => setProductId(event.target.value)} required>
                  <option value="">{candidates.isLoading ? t`Loading…` : t`Select a product`}</option>
                  {eligible.map((item) => <option key={item.id} value={item.id}>{t`${ph({ name: item.name })} (${ph({ available: item.available })} available)`}</option>)}
                </select>
              </label>
            ) : (
              <label className="eyebrow grid gap-1">{t`Label`}<input className="desk-input" maxLength={200} value={label}
                  onChange={(event) => setLabel(event.target.value)} required />
              </label>
            )}
            {measurement === "grams" ? (
              <label className="eyebrow grid gap-1">{t`Starting grams`}<input className="desk-input" type="number" min="0" step="0.01" value={remaining}
                  onChange={(event) => setRemaining(event.target.value)} />
              </label>
            ) : null}
            <label className="eyebrow grid gap-1">{measurement === "count" ? t`Warn at or below (pieces)` : t`Warn at or below (grams)`}<input className="desk-input" type="number" min="0" step={measurement === "count" ? "1" : "0.01"}
                value={lowThreshold} onChange={(event) => setLowThreshold(event.target.value)} />
            </label>
          </div>
          {measurement === "count" && candidates.isError ? <ErrorText message={machineRefusalText(candidates.error)}
            onRetry={isRetryable(candidates.error) ? () => { void candidates.refetch(); } : undefined} /> : null}
          <label className="eyebrow grid gap-1">{t`Note`}<input className="desk-input" maxLength={255} value={note} onChange={(event) => setNote(event.target.value)} />
          </label>
          <button className="desk-button-primary justify-self-start" type="submit"
            disabled={link.isPending || (measurement === "count" ? !productId : !label.trim())}>
            {link.isPending ? <><BoxArt size={16} mono />{t`Linking...`}</> : measurement === "count" ? t`Link product` : t`Add grams consumable`}
          </button>
        </form>
      ) : null}
      {link.error instanceof Error ? <p role="alert" className="text-sm text-danger">{machineRefusalText(link.error)}</p> : null}
      <ConfirmDialog open={unlinking !== null} tone="danger" title={t`Unlink ${unlinkingName}?`}
        message={unlinking?.measurement === "grams"
          ? t`${unlinkingName} is no longer tracked on this machine, and the ${ph({ unlinkingRemaining: unlinking.remaining ?? "0.00" })} g balance kept here is deleted.`
          : t`${unlinkingName} is no longer tracked on this machine. Its inventory stock does not change.`}
        confirmLabel={unlink.isPending ? t`Unlinking…` : t`Unlink`} pending={unlink.isPending} error={unlink.error ? new Error(machineRefusalText(unlink.error)) : undefined}
        onCancel={() => { setUnlinking(null); unlink.reset(); }}
        onConfirm={() => { if (unlinking) unlink.mutate(unlinking.id); }} />
    </section>
  );
}

function ConsumableRow({ item, machineId, canOperate, canEdit, removing, onRemove, onLogged }: {
  item: MachineConsumable;
  machineId: number;
  canOperate: boolean;
  canEdit: boolean;
  removing: boolean;
  onRemove: () => void;
  onLogged: () => Promise<unknown>;
}) {
  const [quantity, setQuantity] = useState("");
  useUnsavedWork(quantity !== "");
  const balance = item.measurement === "count" ? item.available : Number(item.remaining);
  const threshold = item.low_threshold === null ? null : Number(item.low_threshold);
  const isLow = threshold !== null && balance !== null && Number(balance) <= threshold;
  const unavailable = item.can_log === false;
  const log = useMutation({
    mutationFn: () => logMachineConsumption(machineId, item.id, quantity),
    onSuccess: async () => { setQuantity(""); await onLogged(); },
  });

  return (
    <div className="grid gap-3">
      <ListRow title={item.product_name ?? item.label} meta={<>{unavailable
        ? t`The linked product is unavailable. Use an active quantity-tracked product.`
        : item.measurement === "count" ? t`${ph({ available: item.available ?? 0 })} available` : t`${ph({ remaining: item.remaining ?? "0.00" })} g remaining`}
        {item.note ? <span className="block">{item.note}</span> : null}</>}
        right={<div className="flex flex-wrap gap-2">{unavailable ? <StatusPill label={t`Unavailable`} tone="warn" /> : isLow ? <StatusPill label={t`Low`} tone="warn" /> : null}{canEdit ? <OverflowMenu actions={[{ label: t`Unlink`, tone: "danger", confirms: true, disabled: removing, disabledReason: t`Wait for the current change to finish.`, onClick: onRemove }]} /> : null}</div>} />
      {canOperate && !unavailable ? (
        <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); log.mutate(); }}>
          <label className="eyebrow grid gap-1">{item.measurement === "count" ? t`Use (pieces)` : t`Use (grams)`}<input className="desk-input w-32" type="number" min={item.measurement === "count" ? "1" : "0.01"}
              step={item.measurement === "count" ? "1" : "0.01"} value={quantity}
              onChange={(event) => setQuantity(event.target.value)} required />
          </label>
          <button className="desk-button-primary" type="submit" disabled={log.isPending || !quantity}>
            {log.isPending ? <><BoxArt size={16} mono />{t`Logging...`}</> : t`Log consumption`}
          </button>
        </form>
      ) : null}
      {log.error instanceof Error ? <p role="alert" className="mt-2 text-sm text-danger">{machineRefusalText(log.error)}</p> : null}
    </div>
  );
}
