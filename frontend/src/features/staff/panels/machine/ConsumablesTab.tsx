import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../../components/ui/NumberTextInput";
import { machineRefusalText } from "../../machineRefusals";
import { isRetryable } from "../../../../lib/api/errors";
import { ConfirmDialog, ErrorText, ListRow, StatusPill, OverflowMenu } from "../../../../components/ui";
import { MachineTabContent } from "./MachineTabContent";
import { useId, useState } from "react";
import { boxText, readTypedNumber } from "../../../../lib/typedNumber";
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
import { sendOnce } from "../../eventProgramme/useOperationId";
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
  // r4 F4 (decision 2326): the starting grams are required (0 for an empty spool) and a warning level that is
  // not a number is refused; neither is sent as 0 or as "no warning" on its own. type="number" boxes give en-US text.
  const startRead = readTypedNumber(remaining, 2, "en-US");
  const warnRead = readTypedNumber(lowThreshold, measurement === "count" ? 0 : 2, "en-US");
  const startProblem = measurement === "grams" && (startRead.state !== "number" || startRead.value < 0) ? t`Enter the starting grams. Use 0 for an empty spool.` : null;
  const warnProblem = warnRead.state === "unreadable" || (warnRead.state === "number" && warnRead.value < 0) ? t`Enter the warning level as a number of 0 or more, or leave it blank.` : null;
  const startId = useId();
  const warnId = useId();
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
      low_threshold: warnRead.state === "number" ? warnRead.exact : null,
      note: note.trim(),
    } : {
      measurement,
      label: label.trim(),
      remaining: startRead.state === "number" ? startRead.exact : "",
      low_threshold: warnRead.state === "number" ? warnRead.exact : null,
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
          onSubmit={(event) => { event.preventDefault(); if (!startProblem && !warnProblem) link.mutate(); }}>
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
              <div className="grid gap-1"><label className="eyebrow grid gap-1">{t`Starting grams`}<input className="desk-input" type="number" min="0" step="0.01" required value={remaining.replace("\u0000", "")}
                  aria-invalid={remaining && startProblem ? true : undefined} aria-describedby={startId} onChange={(event) => setRemaining(boxText(event.target))} /></label>
                <span id={startId} className={`text-xs normal-case ${remaining && startProblem ? "text-danger" : "text-muted"}`}>{startProblem ?? t`Use 0 for an empty spool.`}</span>
              </div>
            ) : null}
            <div className="grid gap-1"><label className="eyebrow grid gap-1">{measurement === "count" ? t`Warn at or below (pieces)` : t`Warn at or below (grams)`}<input className="desk-input" type="number" min="0" step={measurement === "count" ? "1" : "0.01"}
                value={lowThreshold.replace("\u0000", "")} aria-invalid={warnProblem ? true : undefined} aria-describedby={warnProblem ? warnId : undefined}
                onChange={(event) => setLowThreshold(boxText(event.target))} /></label>
              {warnProblem ? <span id={warnId} className="text-xs normal-case text-danger">{warnProblem}</span> : null}
            </div>
          </div>
          {measurement === "count" && candidates.isError ? <ErrorText message={machineRefusalText(candidates.error)}
            onRetry={isRetryable(candidates.error) ? () => { void candidates.refetch(); } : undefined} /> : null}
          <label className="eyebrow grid gap-1">{t`Note`}<input className="desk-input" maxLength={255} value={note} onChange={(event) => setNote(event.target.value)} />
          </label>
          <button className="desk-button-primary justify-self-start" type="submit"
            disabled={link.isPending || Boolean(startProblem || warnProblem) || (measurement === "count" ? !productId : !label.trim())}>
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
    // stock-once L2: the same amount after a lost answer keeps its key, so it is booked once.
    mutationFn: (used: string) => sendOnce(`machine-consumption:${machineId}:${item.id}`, Number(used), key => logMachineConsumption(machineId, item.id, used, key)),
    onSuccess: async () => { setQuantity(""); await onLogged(); },
    // A lost answer may have been saved, so the balance is loaded again.
    onError: () => onLogged(),
  });

  return (
    <div className="grid gap-3">
      <ListRow title={item.product_name ?? item.label} meta={<>{unavailable
        ? t`The linked product is unavailable. Use an active quantity-tracked product.`
        : item.measurement === "count" ? t`${ph({ available: item.available ?? 0 })} available` : t`${ph({ remaining: item.remaining ?? "0.00" })} g remaining`}
        {item.note ? <span className="block">{item.note}</span> : null}</>}
        right={<div className="flex flex-wrap gap-2">{unavailable ? <StatusPill label={t`Unavailable`} tone="warn" /> : isLow ? <StatusPill label={t`Low`} tone="warn" /> : null}{canEdit ? <OverflowMenu actions={[{ label: t`Unlink`, tone: "danger", confirms: true, disabled: removing, disabledReason: t`Wait for the current change to finish.`, onClick: onRemove }]} /> : null}</div>} />
      {canOperate && !unavailable ? (
        <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); log.mutate(quantity); }}>
          <label className="eyebrow grid gap-1">{item.measurement === "count" ? t`Use (pieces)` : t`Use (grams)`}<NumberTextInput decimals={2} className="desk-input w-32" min={item.measurement === "count" ? "1" : "0.01"}
              step={item.measurement === "count" ? "1" : "0.01"} value={quantity}
              onChange={text => setQuantity(text)} required />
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
