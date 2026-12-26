import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { DetailLayout } from "../../../components/layouts";
import { useEffect, useState } from "react";

import { Badge, ConfirmDialog, ErrorText, Field, ListRow, OverflowMenu, RelativeTime, SettingsActions, StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import { useTenantPath } from "../../../lib/tenant";
import { ProcurementReceipts, type ToBuyReceipt } from "./ProcurementReceipts";
import { BoxArt } from "../../../components/BoxSpinner";
import { boxText, readTypedAmount, shownBoxText } from "../../../lib/typedNumber";
import { amountProblem } from "../../../lib/decimalAmount";
import { formatMoney, milliToMoney, moneyToMilli } from "../../../lib/money";

export type Kind = "hardware" | "printing";
export type ToBuyStatus = "requested" | "approved" | "ordered" | "received" | "cancelled";

export type ToBuyItem = {
  id: number;
  kind: Kind;
  machine_type: number | null;
  machine_type_name: string | null;
  name: string;
  quantity: number;
  link: string;
  status: ToBuyStatus;
  estimated_unit_cost: string | null;
  estimated_currency?: string;
  vendor_name: string;
  actual_unit_cost: string | null;
  actual_currency?: string;
  purchase_recorded?: boolean;
  /** Your role is limited to one unit and this item was not added by it (decision 2296). */
  outside_own_unit?: boolean;
  purchaser_username: string | null;
  ordered_at: string | null;
  received_at: string | null;
  moved_to_inventory_at: string | null;
  resulting_product: number | null;
  resulting_pool: number | null;
  resulting_machine: number | null;
  source_pool: number | null;
  // Lane L12: the saved vendor and the machine consumable that raised the row (refilled on "Mark bought").
  vendor?: number | null;
  source_consumable?: number | null;
  source_shop_variant?: number | null;
  created_by_username: string | null;
  receipts: ToBuyReceipt[];
};

export type RowDraft = {
  status: ToBuyStatus;
  vendor_name: string;
  actual_unit_cost: string;
};

export const statusOptions: ToBuyStatus[] = ["requested", "approved", "ordered", "received", "cancelled"];

export type ProcurementGroup = {
  key: string;
  label: string;
  rows: ToBuyItem[];
};

export function groupProcurementRows(rows: ToBuyItem[]): ProcurementGroup[] {
  const groups = new Map<string, ProcurementGroup>();
  for (const item of rows) {
    const key = item.machine_type === null ? "unassigned" : `type-${item.machine_type}`;
    const label = item.machine_type_name ?? t`Unassigned`;
    const group = groups.get(key) ?? { key, label, rows: [] };
    group.rows.push(item);
    groups.set(key, group);
  }
  return [...groups.values()].sort((left, right) => {
    if (left.key === "unassigned") return 1;
    if (right.key === "unassigned") return -1;
    return left.label.localeCompare(right.label);
  });
}

export function ProcurementRow({ item, spaceCurrency, makerspaceSlug, updatePending, deletePending, onSave, onDelete, onMove, onReceiptsChanged, updateError, deleteError, onMarkBought }: {
  item: ToBuyItem;
  /** The space's own currency, for a cost that has none yet. */
  spaceCurrency?: string;
  makerspaceSlug: string;
  updatePending: boolean;
  deletePending: boolean;
  onSave: (changes: Partial<RowDraft>) => void;
  onDelete: () => void;
  onMove: () => void;
  onReceiptsChanged: () => void;
  updateError?: string;
  deleteError?: string;
  onMarkBought?: () => void;
}) {
  const [edits, setEdits] = useState<Partial<RowDraft>>({});

  useEffect(() => setEdits({}), [item]);
  const saved = draftFromItem(item);
  const draft = { ...saved, ...edits };

  const [open, setOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const moved = Boolean(item.moved_to_inventory_at);
  const settled = moved || Boolean(item.purchase_recorded);
  // Money was spent once it arrived: it keeps its receipts and never goes back, even after a cancel.
  const received = item.status === "received" || Boolean(item.received_at);
  const next = settled ? undefined : ({ requested: "approved", approved: "ordered", ordered: "received" } as Partial<Record<ToBuyStatus, ToBuyStatus>>)[item.status];
  const nextLabel = ({ requested: t`Approve`, approved: t`Mark ordered`, ordered: t`Mark received` } as Partial<Record<ToBuyStatus, string>>)[item.status];
  const receiptCount = item.receipts?.length ?? 0;
  // Receiving is when the actual cost and receipt are known, so it opens the drawer pre-set to Received instead of saving blind.
  const notOurs = item.outside_own_unit === true;
  const advance = () => {
    if (next === "received") { setEdits({ status: "received" }); setOpen(true); }
    else if (next) onSave({ status: next });
  };
  const cancellable = !settled && item.status !== "received" && item.status !== "cancelled";
  const recordedHint = item.purchase_recorded ? t`This purchase is recorded in the finance ledger.` : undefined;
  const changes = {
    ...(!settled && draft.status !== saved.status ? { status: draft.status } : {}),
    ...(draft.vendor_name !== saved.vendor_name ? { vendor_name: draft.vendor_name } : {}),
    ...(!item.purchase_recorded && draft.actual_unit_cost !== saved.actual_unit_cost ? { actual_unit_cost: draft.actual_unit_cost } : {}),
  };
  // line-web-04b r6: unreadable text is refused here; before, it reached the server as a cleared cost.
  const costCurrency = item.actual_currency || spaceCurrency;
  const cost = readTypedAmount(draft.actual_unit_cost, costCurrency, item.actual_unit_cost, "en-US");
  const costRefused = changes.actual_unit_cost !== undefined && (cost.state === "unreadable" || (cost.state === "number" && cost.value < 0));
  const estimate = costLabel(item.estimated_unit_cost, item.estimated_currency);
  const actualCurrency = item.actual_currency;
  const actual = costLabel(item.actual_unit_cost, item.actual_currency);
  return <>
    <ListRow title={`${item.name} ×${item.quantity}`} onClick={() => setOpen(true)} identity={{ kind: "icon", icon: "Circle", tone: "accent" }}
      meta={<>{item.vendor_name || t`No vendor yet`} · {item.actual_unit_cost != null ? t`Actual cost ${actual} each` : t`Est. ${estimate} each`} · {item.purchaser_username || t`Unassigned purchaser`} · {plural(ph({ receiptCount }), { one: "# receipt", other: "# receipts" })}{item.source_pool ? <Badge tone="warn">{t`Auto · low stock`}</Badge> : null}</>}
      right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={labelStatus(item.status)} tone={item.status === "received" ? "success" : "neutral"} />
        {next ? <button className="desk-button-ghost" disabled={updatePending || (next === "received" && notOurs)} title={next === "received" && notOurs ? t`Your role is limited to one unit, and this item was not added by it.` : undefined} onClick={advance}>{updatePending ? <><BoxArt size={16} mono />{t`Saving…`}</> : nextLabel}</button> : item.status === "received" && !moved && !item.source_shop_variant ? <button className="desk-button-ghost" onClick={onMove}>{item.source_consumable ? t`Refill consumable` : t`Move to inventory`}</button> : null}
        <OverflowMenu label={t`Actions for ${ph({ name: item.name })}`} actions={[{ label: t`Edit`, onClick: () => setOpen(true) },
          ...(onMarkBought && next ? [{ label: t`Mark bought`, onClick: onMarkBought, disabled: notOurs,
            disabledReason: t`Your role is limited to one unit, and this item was not added by it.` }] : []),
          ...(cancellable ? [{ label: t`Cancel request`, disabled: updatePending, onClick: () => onSave({ status: "cancelled" as const }),
            confirm: { title: t`Cancel ${ph({ name: item.name })}?`, message: t`It moves to Cancelled. You can reopen it from the drawer by changing its status.`, confirmLabel: t`Cancel request` } }] : []),
          { label: t`Delete`, confirms: true, tone: "danger", disabled: deletePending || settled || received, disabledReason: moved ? t`Already moved to inventory: the purchase and its receipts are kept as a record.` : recordedHint ?? (received ? t`This purchase was received, so it and its receipts are kept as a record.` : undefined), onClick: () => setConfirmDelete(true) }]} />
      </div>} />
    <DetailLayout leaveGuard={Object.keys(changes).length ? t`Your unsaved changes will be lost.` : undefined} presentation="drawer" open={open} onClose={() => { setEdits({}); setOpen(false); }} title={item.name} status={<StatusPill label={labelStatus(item.status)} />} state={{ status: "ready" }}
      meta={[plural(ph({ quantity: item.quantity }), { one: "# unit", other: "# units" }), item.kind === "printing" ? t`Printing` : t`Hardware`, item.machine_type_name ?? t`Unassigned`]}
      main={<div className="grid gap-4"><ItemLink link={item.link} />
        {draft.status === "received" && item.status !== "received" ? <p className="text-sm text-muted">{t`Record the actual unit cost and attach the receipt, then save to mark it received.`}</p> : null}
        <p className="text-sm text-muted">{t`Estimated unit cost: ${estimate} · Purchaser: `}{item.purchaser_username ?? t`Unassigned`}</p>
        {item.ordered_at ? <p><Trans>Ordered <RelativeTime date={item.ordered_at} inline /></Trans></p> : null}{item.received_at ? <p><Trans>Received <RelativeTime date={item.received_at} inline /></Trans></p> : null}
        <Field label={t`Vendor for ${ph({ name: item.name })}`}><input className="desk-input" value={draft.vendor_name} onChange={event => setEdits({ ...edits, vendor_name: event.target.value })} /></Field>
        <Field label={t`Actual unit cost for ${ph({ name: item.name })}`} hint={actualCurrency?.toUpperCase()} error={costRefused ? amountProblem(costCurrency, "en-US") : undefined}><input className="desk-input" type="number" min={0} step="any" disabled={item.purchase_recorded} value={shownBoxText(draft.actual_unit_cost)} onChange={event => setEdits({ ...edits, actual_unit_cost: boxText(event.target) })} /></Field>
        <Field label={t`Status for ${ph({ name: item.name })}`} hint={moved ? t`Its stock is already in inventory, so the status stays Received.` : recordedHint}><select className="desk-input" disabled={settled} value={draft.status} onChange={event => setEdits({ ...edits, status: event.target.value as ToBuyStatus })}>{statusOptions.filter(status => !received || status === "received" || status === "cancelled").map(status => <option key={status} value={status}>{labelStatus(status)}</option>)}</select></Field>
        <MoveState item={item} makerspaceSlug={makerspaceSlug} />
        <ProcurementReceipts itemId={item.id} receipts={item.receipts ?? []} onChanged={onReceiptsChanged} canDelete={!settled && !received} />
        <ErrorText message={updateError} />
        {Object.keys(changes).length ? <SettingsActions onDiscard={() => setEdits({})} onSave={() => { if (!costRefused) onSave(changes); }} disabled={costRefused} pending={updatePending} /> : null}
      </div>} />
    <ConfirmDialog open={confirmDelete && !settled && !received} error={deleteError ? new Error(deleteError) : undefined} onCancel={() => setConfirmDelete(false)} onConfirm={onDelete} title={t`Delete ${ph({ name: item.name })}?`} message={t`This removes the item and its receipts from the shopping list.`} confirmLabel={t`Delete`} tone="danger" pending={deletePending} />
    <ErrorText message={deleteError || (!open ? updateError : undefined)} />
  </>;
}

function MoveState({ item, makerspaceSlug }: { item: ToBuyItem; makerspaceSlug: string }) {
  const tenantPath = useTenantPath(makerspaceSlug, "central");
  if (!item.moved_to_inventory_at) return <>-</>;
  if (item.resulting_product) {
    return <RouteLink className="text-accent-ink underline" href={consoleSessionHref(tenantPath(`admin/inventory?item=${item.resulting_product}`))}>{t`Inventory #${ph({ resultingProduct: item.resulting_product })}`}</RouteLink>;
  }
  if (item.resulting_pool) return <>{t`Pool #${ph({ resultingPool: item.resulting_pool })}`}</>;
  if (item.resulting_machine) return <>{t`Machine #${ph({ resultingMachine: item.resulting_machine })}`}</>;
  return <>{t`Moved`}</>;
}

function ItemLink({ link }: { link: string }) {
  const href = safeHref(link);
  if (href) return <a className="text-accent-ink underline" href={href} target="_blank" rel="noreferrer">{t`Open supplier link ↗`}</a>;
  if (link) return <span className="block max-w-56 break-all text-muted" title={link}>{link}</span>;
  return <>-</>;
}

function safeHref(link: string): string | null {
  return /^https?:\/\//i.test(link) ? link : null;
}

function draftFromItem(item: ToBuyItem): RowDraft {
  return {
    status: item.status,
    vendor_name: item.vendor_name ?? "",
    actual_unit_cost: item.actual_unit_cost ?? "",
  };
}

function costLabel(amount: string | null, currency?: string) {
  if (amount == null) return "—";
  return currency ? formatMoney(amount, currency) : t`${amount} (currency unavailable)`;
}

export function costSummary(rows: ToBuyItem[], mode: "estimated" | "actual") {
  const totals = new Map<string, bigint>();
  let missingCurrency = false;
  for (const item of rows) {
    const raw = mode === "actual" ? item.actual_unit_cost : item.estimated_unit_cost;
    if (raw == null) continue;
    const amount = moneyToMilli(String(raw));
    if (amount === null) continue;
    const currency = (mode === "actual" ? item.actual_currency : item.estimated_currency)?.toUpperCase();
    if (!currency) { missingCurrency = true; continue; }
    totals.set(currency, (totals.get(currency) ?? 0n) + amount * BigInt(item.quantity));
  }
  const amounts = [...totals].sort(([left], [right]) => left.localeCompare(right))
    .map(([currency, total]) => t`${ph({ totalAmount: formatMoney(milliToMoney(total), currency) })} ${currency}`);
  if (missingCurrency) amounts.push(t`Some costs have no currency`);
  return amounts.join(" · ") || "—";
}

export function labelStatus(status: ToBuyStatus) {
  const labels: Record<string, string> = { requested: t`Requested`, approved: t`Approved`, ordered: t`Ordered`, received: t`Received`,
    moved_to_inventory: t`Moved to inventory`, cancelled: t`Cancelled`, rejected: t`Rejected` };
  return labels[status] ?? status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ");
}
