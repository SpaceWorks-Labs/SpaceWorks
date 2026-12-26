import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Field, FormErrorSummary, Modal, ErrorText } from "../../../components/ui";
import { fieldErrors } from "../../../lib/api/errors";
import { downloadStaffFile, staffRequest } from "../../../lib/api";
import {
  groupProcurementRows,
  ProcurementRow,
  costSummary,
  labelStatus,
  statusOptions,
  type Kind,
  type ToBuyItem,
  type ToBuyStatus,
} from "./ProcurementPanelRows";
import {
  procurementMachineTypeOptions,
  procurementMachineTypeRequired,
  type ProcurementMachineTypeOptions,
} from "./ProcurementPanelTypes";
import { ProcurementMoveModal } from "./ProcurementMoveModal";
import { RefillConsumableDialog } from "./RefillConsumableDialog";
import { ReorderSuggestions } from "./ReorderSuggestions";
import { ListLayout } from "../../../components/layouts";
import { useSearchParams } from "react-router-dom";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { inventoryQueryState } from "./inventoryPresentation";
import { type Makerspace, useStaffGet } from "./shared";
import { capabilityOn } from "../../../lib/features";
import { invalidateInventoryViews } from "../queryInvalidation";
import { invalidateFinance } from "../../finance/financeApi";
import { MarkBoughtDialog } from "./MarkBoughtDialog";
import { VendorsPanel } from "./VendorsPanel";
import { AreaOverviewPage } from "../areaOverview/AreaOverviewPage";
import { procurementRefusalText } from "./inventoryRefusals";
import { useOperationId } from "../eventProgramme/useOperationId";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, readTypedAmount, shownBoxText, type TypedNumber } from "../../../lib/typedNumber";
import { amountProblem } from "../../../lib/decimalAmount";
import { useSpaceCurrency } from "../../../lib/useSpaceCurrency";

type StatusFilter = "all" | ToBuyStatus;
const ADD_FIELDS = () => ({ name: { id: "tobuy-name", label: t`Item name` }, quantity: { id: "tobuy-quantity", label: t`Quantity` },
  link: { id: "tobuy-link", label: t`Link` }, estimated_unit_cost: { id: "tobuy-estimate", label: t`Estimated unit cost` },
  vendor_name: { id: "tobuy-vendor", label: t`Vendor` }, actual_unit_cost: { id: "tobuy-actual", label: t`Actual unit cost` } });
// The list is a capped array (server max 500); counts say when more rows exist than are shown.
const LIST_LIMIT = 200;
const MAX_QUANTITY = 1_000_000;
type UpdateVariables = { id: number; payload: Partial<{ status: ToBuyStatus; vendor_name: string; actual_unit_cost: number | null }> };

type Form = {
  name: string;
  quantity: string;
  link: string;
  estimated_unit_cost: string;
  vendor_name: string;
  actual_unit_cost: string;
  kind: Kind;
  machine_type: string;
};

const emptyForm: Form = {
  name: "",
  quantity: "1",
  link: "",
  estimated_unit_cost: "",
  vendor_name: "",
  actual_unit_cost: "",
  kind: "hardware",
  machine_type: "",
};

type ProcurementPanelProps = {
  makerspace: Makerspace;
  canChooseKind?: boolean;
  inventoryTabAvailable?: boolean;
};

export function ProcurementPanel({
  makerspace,
  canChooseKind = false,
  inventoryTabAvailable = false,
}: ProcurementPanelProps) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<Form>(emptyForm);
  const createOperationId = useOperationId();
  const completedCreates = useRef(0);
  const [params, setParams] = useSearchParams();
  const statusFilter = (params.get("status") ?? "requested") as StatusFilter;
  const [addOpen, setAddOpen] = useState(false);
  const [moveTarget, setMoveTarget] = useState<ToBuyItem | null>(null);
  const [boughtTarget, setBoughtTarget] = useState<ToBuyItem | null>(null);
  const vendorsEnabled = capabilityOn(makerspace, "inventory.vendors");
  const base = `/procurement/makerspace/${makerspace.id}/to-buy`;
  const statusParam = statusFilter === "all" ? "" : `&status=${statusFilter}`;
  // UX-PRO-FIX-2 (DEEP-UX-4 follow-up 1): server search (`q`) and per-status tab counts.
  const search = params.get("q") ?? "";
  const term = useDebouncedValue(search.trim());
  const searchParam = term ? `&q=${encodeURIComponent(term)}` : "";
  const queryKey = ["procurement", makerspace.id, statusFilter, term];
  const items = useStaffGet<ToBuyItem[]>(queryKey, `${base}?limit=${LIST_LIMIT}${statusParam}${searchParam}`);
  const counts = useStaffGet<{ total: number; status_counts: Record<string, number> }>(["procurement", makerspace.id, "counts", term],
    `${base}/counts${term ? `?q=${encodeURIComponent(term)}` : ""}`);
  const tabCount = (status: string): number | undefined => status === "all" ? counts.data?.total : counts.data?.status_counts?.[status];
  const shownCount = tabCount(statusFilter);
  const machineTypes = useStaffGet<ProcurementMachineTypeOptions>(
    ["procurement-machine-types", makerspace.id, form.kind],
    `${base}/machine-types?kind=${form.kind}`,
  );
  const typeOptions = procurementMachineTypeOptions(machineTypes.data);
  // Server-derived, and it already accounts for the stream, so it needs no local
  // `createsPrintingByDefault` qualifier.
  const requiresMachineType = procurementMachineTypeRequired(machineTypes.data);
  const invalidate = () => void Promise.all([
    queryClient.invalidateQueries({ queryKey: ["procurement", makerspace.id] }),
    queryClient.invalidateQueries({ queryKey: ["operations-report"] }),
  ]);

  const create = useMutation({
    mutationFn: ({ path, body, key }: { path: string; body: string; key: string }) =>
      staffRequest(path, { method: "POST", body, headers: { "Idempotency-Key": key } }),
    onSuccess: () => {
      completedCreates.current += 1;
      setForm(emptyForm);
      setAddOpen(false);
      invalidate();
    },
  });
  // line-web-04b r6: a blank cost is "not known"; unreadable text is refused, never saved as blank, and "1.000" is never one dollar.
  const { currency } = useSpaceCurrency(makerspace.id, addOpen || Boolean(items.data?.some(item => !item.actual_currency)));
  const count = parseIntegerDraft(form.quantity, 1, MAX_QUANTITY);
  const estimated = readTypedAmount(form.estimated_unit_cost, currency, null, "en-US");
  const actual = readTypedAmount(form.actual_unit_cost, currency, null, "en-US");
  const costRefused = (read: TypedNumber) => read.state === "unreadable" || (read.state === "number" && read.value < 0);
  const costProblem = (read: TypedNumber) => costRefused(read) ? amountProblem(currency, "en-US") : undefined;
  const cost = (read: TypedNumber) => read.state === "number" ? read.value : null;
  const canAdd = !create.isPending && Boolean(form.name.trim()) && (!requiresMachineType || Boolean(form.machine_type))
    && count.value !== null && !costRefused(estimated) && !costRefused(actual);
  const submitNewItem = () => {
    if (!canAdd) return;
    const path = canChooseKind ? `${base}?kind=${form.kind}` : base;
    const body = JSON.stringify({
      name: form.name,
      quantity: count.value,
      link: form.link,
      estimated_unit_cost: cost(estimated),
      vendor_name: form.vendor_name,
      actual_unit_cost: cost(actual),
      machine_type: form.machine_type ? Number(form.machine_type) : null,
    });
    create.mutate({ path, body, key: createOperationId([completedCreates.current, path, body]) });
  };

  const update = useMutation({
    mutationFn: (vars: UpdateVariables) =>
      staffRequest(`/procurement/to-buy/${vars.id}`, {
        method: "PATCH",
        body: JSON.stringify(vars.payload),
      }),
    onSuccess: invalidate,
  });

  const remove = useMutation({
    mutationFn: (id: number) => staffRequest(`/procurement/to-buy/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });

  const exportToBuy = useMutation({
    mutationFn: (format: "csv" | "xlsx") => {
      const params = new URLSearchParams({ format });
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (term) params.set("q", term);
      return downloadStaffFile(`${base}/export?${params.toString()}`, `to-buy-${makerspace.slug}.${format}`);
    },
  });

  const rows = items.data ?? [];
  const addErrors = fieldErrors(create.error);
  const openRows = rows.filter(item => !["received", "cancelled"].includes(item.status));
  const receivedRows = rows.filter(item => item.status === "received");

  const add = { label: t`Add item`, onClick: () => setAddOpen(true) };
  const tabHref = (status: string) => { const next = new URLSearchParams(params); next.set("status", status); return `?${next}`; };
  const showView = (view: string) => setParams(current => { const next = new URLSearchParams(current); if (view) next.set("view", view); else next.delete("view"); return next; });
  if (vendorsEnabled && params.get("view") === "vendors") return <VendorsPanel makerspaceId={makerspace.id} onBack={() => showView("")} />;
  // Decision 241: the same list grouped by area, machine type then machine, and item category.
  if (params.get("view") === "groups") return <AreaOverviewPage title={t`To buy, grouped`} makerspaceId={makerspace.id} section="tobuy" onBack={() => showView("")} />;
  return <><QueryErrors queries={[machineTypes, counts]} />{<ListLayout header={{ title: t`To buy`, subtitle: t`What the space needs, from request to shelf.`, primary: add,
    secondary: vendorsEnabled ? { label: t`Vendors`, onClick: () => showView("vendors") } : undefined,
    overflow: [{ label: t`Group by area and machine`, onClick: () => showView("groups") }, { label: t`Export CSV`, pending: exportToBuy.isPending, onClick: () => exportToBuy.mutate("csv") }, { label: t`Export Excel`, pending: exportToBuy.isPending, onClick: () => exportToBuy.mutate("xlsx") }] }}
    callout={rows.some(item => item.status === "received" && !item.moved_to_inventory_at) ? { size: "banner", tone: "warn", lead: t`Received items aren't in inventory yet.`, body: t`Move a purchase onto the shelves when it's ready.`, action: { label: t`Move them`, onClick: () => setMoveTarget(rows.find(item => item.status === "received" && !item.moved_to_inventory_at)!) } } : undefined}
    state={inventoryQueryState(items, "the list")} isEmpty={!rows.length} filtered={statusFilter !== "all" || Boolean(term)}
    filters={{ search: { label: t`Search items or vendors`, value: search, onChange: value => setParams(current => { const next = new URLSearchParams(current); if (value) next.set("q", value); else next.delete("q"); return next; }, { replace: true }) } }}
    empty={{ message: t`Nothing on the list yet. Add the first thing your space needs.`, action: add }}
    filteredEmpty={term ? { message: t`Nothing matches “${term}” in this stage.`, action: { label: t`Clear search`, onClick: () => setParams(current => { const next = new URLSearchParams(current); next.delete("q"); return next; }) } }
      : { message: t`Nothing in this stage yet. Add an item or view all stages.`, action: { label: t`View all`, href: tabHref("all") } }}
    stats={[{ label: t`Estimated total (visible)`, value: costSummary(rows, "estimated") },
      { label: t`Open budget`, value: costSummary(openRows, "estimated") },
      { label: t`Spent (received)`, value: costSummary(receivedRows, "actual") }]}
    tabs={[...statusOptions, "all"].map(status => ({ key: status, label: status === "all" ? t`All` : labelStatus(status as ToBuyStatus), href: tabHref(status), count: tabCount(status) }))} activeTab={statusFilter}
    body={{ kind: "rows", rows: <>{shownCount !== undefined && shownCount > rows.length ? <LiveStatus className="text-sm text-muted">{t`Showing the newest ${ph({ rowsCount: rows.length })} of ${shownCount}. Search to find an older item.`}</LiveStatus> : null}{groupProcurementRows(rows).map(group => <section key={group.key} className="grid gap-3"><h2 className="title-section">{group.label}</h2>
      {group.rows.map(item => <ProcurementRow key={item.id} item={item} spaceCurrency={currency} makerspaceSlug={makerspace.slug} updatePending={update.isPending && update.variables?.id === item.id} deletePending={remove.isPending && remove.variables === item.id}
        onSave={({ actual_unit_cost, ...fields }) => update.mutate({ id: item.id, payload: {
          ...fields,
          ...(actual_unit_cost === undefined ? {} : { actual_unit_cost: actual_unit_cost === "" ? null : Number(actual_unit_cost) }),
        } })}
        onDelete={() => remove.mutate(item.id)} onMove={() => setMoveTarget(item)} onReceiptsChanged={invalidate} onMarkBought={() => setBoughtTarget(item)}
        updateError={update.variables?.id === item.id ? procurementRefusalText(update.error) : undefined} deleteError={remove.variables === item.id ? procurementRefusalText(remove.error) : undefined} />)}</section>)}</> }}
    detail={<>{inventoryTabAvailable ? <ReorderSuggestions makerspaceId={makerspace.id} canProcure /> : null}<Modal open={addOpen} onClose={() => setAddOpen(false)} title={t`Add item`}>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); submitNewItem(); }}>
        {/* UX-PRO-FIX-2: a refused add names each field's problem under it, with a focused summary. */}
        <div className="sm:col-span-2"><FormErrorSummary error={create.error} fields={ADD_FIELDS()} /></div>
        <Field label={t`Item name`} className="sm:col-span-2" error={addErrors.name}><input id="tobuy-name" className="desk-input sm:col-span-2" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label={t`Quantity`} error={count.error ?? addErrors.quantity}><input id="tobuy-quantity" className="desk-input" type="number" required min={1} max={MAX_QUANTITY} value={shownBoxText(form.quantity)} onChange={(e) => setForm({ ...form, quantity: boxText(e.target) })} /></Field>
        <Field label={t`Link`} optional error={addErrors.link}><input id="tobuy-link" className="desk-input" type="url" value={form.link} onChange={(e) => setForm({ ...form, link: e.target.value })} /></Field>
        <Field label={t`Estimated unit cost`} error={costProblem(estimated) ?? addErrors.estimated_unit_cost}><input id="tobuy-estimate" className="desk-input" type="number" min={0} step="any" value={shownBoxText(form.estimated_unit_cost)} onChange={(e) => setForm({ ...form, estimated_unit_cost: boxText(e.target) })} /></Field>
        <Field label={t`Vendor`} error={addErrors.vendor_name}><input id="tobuy-vendor" className="desk-input" value={form.vendor_name} onChange={(e) => setForm({ ...form, vendor_name: e.target.value })} /></Field>
        <Field label={t`Actual unit cost`} error={costProblem(actual) ?? addErrors.actual_unit_cost}><input id="tobuy-actual" className="desk-input" type="number" min={0} step="any" value={shownBoxText(form.actual_unit_cost)} onChange={(e) => setForm({ ...form, actual_unit_cost: boxText(e.target) })} /></Field>
        <label className="eyebrow grid gap-1">
          {t`Machine type`}<select
            className="desk-input"
            value={form.machine_type}
            onChange={(event) => setForm({ ...form, machine_type: event.target.value })}
            required={requiresMachineType}
          >
            <option value="">{requiresMachineType ? t`Select a type` : t`Unassigned`}</option>
            {typeOptions.map((machineType) => (
              <option key={machineType.id} value={machineType.id}>{machineType.name}</option>
            ))}
          </select>
          {requiresMachineType && !machineTypes.isLoading && !typeOptions.length ? (
            <span className="normal-case tracking-normal text-danger">{t`No machine types are linked to your role.`}</span>
          ) : null}
        </label>
        {canChooseKind ? <KindSelect value={form.kind} onChange={(kind) => setForm({ ...form, kind })} /> : null}
        <AddButton disabled={!canAdd} label={create.isPending ? t`Adding…` : canChooseKind ? t`Add item` : t`Add`} className={canChooseKind ? "sm:col-span-2" : undefined} />
      </form>
        <ErrorText message={(Object.keys(addErrors).length ? "" : create.error?.message) || machineTypes.error?.message} />
      </Modal><ErrorText message={exportToBuy.error?.message} />
      <ProcurementMoveModal item={moveTarget?.source_consumable ? null : moveTarget} makerspace={makerspace} onClose={() => setMoveTarget(null)} onMoved={invalidate} />
      {moveTarget?.source_consumable ? <RefillConsumableDialog key={moveTarget.id} item={moveTarget} onClose={() => setMoveTarget(null)}
        onDone={() => { invalidate(); void invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug); }} /> : null}
      {boughtTarget ? <MarkBoughtDialog key={boughtTarget.id} item={boughtTarget} makerspaceId={makerspace.id} timeZone={makerspace.timezone} vendorsEnabled={vendorsEnabled}
        onClose={() => setBoughtTarget(null)} onDone={() => { setBoughtTarget(null); invalidate(); invalidateFinance(queryClient, makerspace.id);
          void invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug); }} /> : null}
    </>} />}</>;
}
function KindSelect({ value, onChange }: { value: Kind; onChange: (kind: Kind) => void }) {
 return <Field label={t`Kind`}><select className="desk-input" value={value} onChange={e => onChange(e.target.value as Kind)}><option value="hardware">{t`Hardware`}</option><option value="printing">{t`Printing`}</option></select></Field>;
}
function AddButton({ disabled, label, className = "" }: { disabled: boolean; label: string; className?: string }) {
 return <button className={`desk-button-primary ${className}`} type="submit" disabled={disabled}>{label}</button>;
}
