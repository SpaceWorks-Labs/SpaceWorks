import { QueryErrors } from "../../../components/ui/QueryErrors";
import { plural, t } from "@lingui/core/macro";
import { toast } from "../../../components/ui/toastStore";
import type { Key } from "react";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, DataTable, Field, Modal, ErrorText } from "../../../components/ui";
import { useInventoryArchive } from "./useInventoryArchive";
import { useQuickCreate } from "../quickCreate";
import { inventoryColumns } from "./InventoryColumns";
import { QuantityStepper } from "../QuantityStepper";
import { downloadStaffFile, staffRequest } from "../../../lib/api";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { useUrlListState } from "../../../lib/useUrlListState";
import { ListLayout, DetailLayout } from "../../../components/layouts";
import { useLocation, useSearchParams } from "react-router-dom";
import { inventoryQueryState } from "./inventoryPresentation";
import { InventoryItemDetail } from "./InventoryItemDetail";
import { ListViewControls } from "../ListViewControls";
import { InventoryCategoryFilter } from "./InventoryCategoryFilter";
import { KitDefinitionEditor } from "../../inventory/KitChecklist";
import { EquipmentKitManager } from "../EquipmentKitManager";
import { capabilityOn, featureEnabled } from "../../../lib/features";
import { useReorderSuggestions } from "./ReorderSuggestions";
import { invalidateInventoryViews } from "../queryInvalidation";
import { useDomainSettingsDialog } from "../useDomainSettingsDialog";
import { useAreaPaymentsDrawer } from "../areaPayments/useAreaPaymentsDrawer";
import { MakerspaceLoanPolicySettings } from "../MakerspaceLoanPolicySettings";
import { LoanReservationPolicySettings } from "../LoanReservationPolicySettings";
import { fieldErrors, isVersionConflict } from "../../../lib/api/errors";
import { inventoryRefusalText } from "./inventoryRefusals";
import { categoryResults, type CategoryListResponse, type Makerspace, useStaffGet } from "./shared";
import { allowancesKey, useLimitReached } from "../allowances/allowancesApi";
import {
  adjustPayload,
  defaultToBuyQuantity,
  emptyAdjust,
  emptyForm,
  formFromProduct,
  itemChanges,
  payloadFromForm,
  type AdjustmentForm,
  type AdminProduct,
  type ItemForm,
} from "./InventoryPanelShared";
import { IndividualAssets, ItemModal } from "./InventoryPanelParts";
export function Inventory({ makerspace, canViewAudit = false, canUseToBuy = false, canEditInventory = false }: { makerspace: Makerspace; canViewAudit?: boolean; canUseToBuy?: boolean; canEditInventory?: boolean }) {
  const [equipmentKitsOpen, setEquipmentKitsOpen] = useState(false);
  const queryClient = useQueryClient();
  const { pathname } = useLocation();
  const [params, setParams] = useSearchParams();
  const kitEnabled = featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist");
  const list = useUrlListState({ id: "", q: "", ordering: "name", page: "1", archived: "false", low_stock: "false", out_of_stock: "false", category: "" });
  const search = list.values.q;
  const [selectedIds, setSelectedIds] = useState<Key[]>([]);
  const [form, setForm] = useState<ItemForm>(emptyForm);
  const [adjustForm, setAdjustForm] = useState<AdjustmentForm>(emptyAdjust);
  const [editing, setEditing] = useState<AdminProduct | null>(null);
  const [editSnapshot, setEditSnapshot] = useState<AdminProduct | null>(null);
  const [toBuyTarget, setToBuyTarget] = useState<AdminProduct | null>(null);
  const [toBuyQty, setToBuyQty] = useState("1");
  const [toBuyMessage, setToBuyMessage] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  // The loan policy (loan period, renewals, limits) belongs to the Inventory Manager, not only the Space Manager.
  const domainSettings = useDomainSettingsDialog(makerspace.id, "inventory", canEditInventory,
    (makerspace.enabled_modules ?? []).includes("request_workflow") ? <><MakerspaceLoanPolicySettings makerspaceId={makerspace.id} enabledFeatures={makerspace.enabled_features ?? []} />
      {["loans.pickup_windows", "loans.reservations", "loans.waitlist"].some(key => capabilityOn(makerspace, key)) ? <LoanReservationPolicySettings makerspaceId={makerspace.id} /> : null}</> : undefined,
    makerspace.public_site_enabled ?? false);
  const loanPayments = useAreaPaymentsDrawer(makerspace.id, "lending");
  useQuickCreate("item", () => { if (!canEditInventory) return; setForm(emptyForm); setAddOpen(true); });
  const [fixTarget, setFixTarget] = useState<AdminProduct | null>(null);
  const [assetFixTarget, setAssetFixTarget] = useState<AdminProduct | null>(null);
  const [fixQty, setFixQty] = useState("1");
  const [qrConfirm, setQrConfirm] = useState<boolean | null>(null);
  const [bulkQrMessage, setBulkQrMessage] = useState("");
  const [bulkQrFailures, setBulkQrFailures] = useState<{ id: Key; text: string }[]>([]);
  const showArchived = list.values.archived === "true";
  const showLowStock = list.values.low_stock === "true";
  const outOfStock = list.values.out_of_stock === "true";
  const archivedFilter = list.values.archived === "all" ? "all" : String(showArchived);
  const debouncedSearch = useDebouncedValue(search);
  useEffect(() => {
    setSelectedIds([]);
    setForm(emptyForm);
    setAdjustForm(emptyAdjust);
    setEditing(null);
    setToBuyTarget(null);
    setToBuyQty("1");
    setToBuyMessage("");
    setAddOpen(false);
    setFixTarget(null);
    setAssetFixTarget(null);
    setFixQty("1");
    setQrConfirm(null);
    setBulkQrMessage("");
    setBulkQrFailures([]);
  }, [makerspace.id]);
  const filters = new URLSearchParams({ archived: archivedFilter, q: debouncedSearch });
  if (showLowStock) filters.set("low_stock", "true");
  if (outOfStock) filters.set("out_of_stock", "true");
  if (list.values.category) filters.set("category", list.values.category);
  if (list.values.id) filters.set("id", list.values.id);
  const inventoryQuery = `/admin/makerspace/${makerspace.id}/inventory?page=${list.page}&ordering=${encodeURIComponent(list.values.ordering)}&${filters}`;
  const products = useStaffGet<{ count: number; results: AdminProduct[] }>(["inventory", makerspace.id, archivedFilter, showLowStock ? "low" : "all", outOfStock, debouncedSearch, list.page, list.values.ordering, list.values.id, list.values.category], inventoryQuery);
  useEffect(() => { setSelectedIds([]); }, [makerspace.id, list.query]);
  const categories = useStaffGet<CategoryListResponse>(["categories", makerspace.id], `/admin/makerspace/${makerspace.id}/categories`);
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: allowancesKey(makerspace.id) });
    invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
    queryClient.invalidateQueries({ queryKey: ["categories", makerspace.id] });
  };
  const create = useMutation({
    mutationFn: () => staffRequest<AdminProduct>(`/admin/makerspace/${makerspace.id}/inventory`, { method: "POST", body: JSON.stringify(payloadFromForm(form, true)) }),
    // The image uploader needs an existing product id.
    onSuccess: (created) => { setAddOpen(false); invalidate(); openEdit(created); toast(t`Item created. Add a photo so members can recognise it.`); },
  });
  const update = useMutation({
    mutationFn: () => editSnapshot ? staffRequest(`/admin/inventory/${editSnapshot.id}`, { method: "PATCH",
      body: JSON.stringify({ ...itemChanges(form, formFromProduct(editSnapshot, kitEnabled)), expected_updated_at: editSnapshot.updated_at }),
    }) : Promise.resolve(),
    onSuccess: () => { closeEdit(); setAdjustForm(emptyAdjust); invalidate(); },
    onError: error => isVersionConflict(error) ? queryClient.invalidateQueries({ queryKey: ["inventory", makerspace.id] }) : undefined,
  });
  const adjust = useMutation({
    mutationFn: (item: AdminProduct) => staffRequest<AdminProduct>(`/admin/inventory/${item.id}/adjust-quantity`, {
      method: "POST", body: JSON.stringify({
        ...adjustPayload(adjustForm), expected_available: item.available_quantity,
        expected_damaged: item.damaged_quantity, expected_lost: item.lost_quantity,
        expected_needs_fix: item.needs_fix_quantity,
      }),
    }),
    onSuccess: (updated) => { setEditing(updated); setAdjustForm(emptyAdjust); invalidate(); },
  });
  const { archive, unarchive } = useInventoryArchive(invalidate, () => {});
  const moveToFix = useMutation({
    mutationFn: () => {
      if (!fixTarget) return Promise.reject(new Error(t`Select an item first.`));
      return staffRequest(`/admin/inventory/${fixTarget.id}/needs-fix`, {
        method: "POST",
        body: JSON.stringify({ action: "shelve", quantity: Number(fixQty) || 1,
          expected_available: fixTarget.available_quantity, expected_needs_fix: fixTarget.needs_fix_quantity }),
      });
    },
    onSuccess: () => {
      setFixTarget(null);
      setFixQty("1");
      invalidate();
    },
  });
  const bulkQr = useMutation({
    mutationFn: async (enabled: boolean) => {
      const ids = [...selectedIds];
      const results = await Promise.allSettled(
        ids.map((id) =>
          staffRequest(`/admin/inventory/${String(id)}`, {
            method: "PATCH",
            body: JSON.stringify({ public_self_checkout_enabled: enabled }),
          }),
        ),
      );
      return {
        total: ids.length,
        succeeded: results.filter((result) => result.status === "fulfilled").length,
        failures: results.flatMap((result, index) => {
          if (result.status !== "rejected") return [];
          const id = ids[index], name = rows.find(row => row.id === id)?.name ?? t`Item #${String(id)}`;
          return [{ id, text: t`${name} — ${inventoryRefusalText(result.reason) ?? t`Update failed.`}` }];
        }),
      };
    },
    onSuccess: (result) => {
      setQrConfirm(null);
      setBulkQrMessage(t`${result.succeeded} of ${result.total} items updated. ${result.failures.length} failed.`);
      setBulkQrFailures(result.failures);
      invalidate();
    },
  });
  const exportInventory = useMutation({
    mutationFn: (format: "csv" | "xlsx") => {
      const base = `/admin/makerspace/${makerspace.id}/inventory/export?format=${format}`;
      const query = selectedIds.length
        ? `${base}&ids=${selectedIds.map((id) => String(id)).join(",")}`
        : `${base}&${filters}`;
      return downloadStaffFile(query, `inventory-${makerspace.slug}.${format}`);
    },
  });
  const openFix = (product: AdminProduct) => {
    if (product.tracking_mode === "individual") {
      setAssetFixTarget(product);
      return;
    }
    setFixTarget(product);
    setFixQty(product.available_quantity > 0 ? "1" : "0");
  };
  const openToBuy = (product: AdminProduct) => {
    setToBuyTarget(product);
    setToBuyQty(defaultToBuyQuantity(product));
    setToBuyMessage("");
  };
  const toBuy = useMutation({
    mutationFn: () => {
      if (!toBuyTarget) {
        return Promise.reject(new Error(t`Select an item first.`));
      }
      return staffRequest(`/procurement/makerspace/${makerspace.id}/to-buy`, {
        method: "POST",
        body: JSON.stringify({ name: toBuyTarget.name, quantity: Number(toBuyQty) || 1, link: "", estimated_unit_cost: "" }),
      });
    },
    onSuccess: () => {
      setToBuyMessage(toBuyTarget ? t`${toBuyTarget.name} added to To buy.` : t`Item added to To buy.`);
      setToBuyTarget(null);
      setToBuyQty("1");
      queryClient.invalidateQueries({ queryKey: ["procurement", makerspace.id] });
    },
  });
  const rows = useMemo(() => products.data?.results ?? [], [products.data?.results]);
  const categoryRows = categoryResults(categories.data);
  const itemId = params.get("item") ?? "";
  const linkedItem = useStaffGet<{ results: AdminProduct[] }>(["inventory", makerspace.id, "item", itemId],
    `/admin/makerspace/${makerspace.id}/inventory?id=${encodeURIComponent(itemId)}&archived=all`, Boolean(itemId) && !rows.some(row => String(row.id) === itemId));
  const openEdit = (product: AdminProduct) => {
    setEditing(product);
    setParams(current => { current.set("item", String(product.id)); return current; });
    resetDraft(product);
    setAdjustForm(emptyAdjust);
  };
  const closeEdit = () => { setEditing(null); setParams(current => { current.delete("item"); current.delete("itemTab"); return current; }); };
  useEffect(() => {
    const id = params.get("item");
    if (!id) { setEditing(null); return; }
    const item = rows.find(row => String(row.id) === id) ?? linkedItem.data?.results.find(row => String(row.id) === id);
    if (item && editing?.id !== item.id) { setEditing(item); resetDraft(item); }
    else if (item && item !== editing) setEditing(item);
  }, [params, rows, linkedItem.data, editing, kitEnabled]);
  function resetDraft(product: AdminProduct) {
    setEditSnapshot(product);
    setForm(formFromProduct(product, kitEnabled));
    update.reset();
  }
  const reorder = useReorderSuggestions({ makerspaceId: makerspace.id, canProcure: canUseToBuy });
  const itemsFull = useLimitReached(makerspace.id, "products");
  const columns = inventoryColumns({ canEdit: canEditInventory, openEdit, openFix, openToBuy, archive: item => archive.mutate(item), unarchive: item => unarchive.mutate(item), canUseToBuy, pending: archive.isPending || unarchive.isPending, stockTab: showLowStock || outOfStock });
  const openBulkQr = (enabled: boolean) => { setBulkQrMessage(""); setBulkQrFailures([]); setToBuyMessage(""); setQrConfirm(enabled); };
  const addItem = { label: t`Add item`, onClick: () => { setForm(emptyForm); setAddOpen(true); },
    disabled: Boolean(itemsFull), disabledReason: itemsFull ?? undefined };
  const href = (archived: string, low: string, out: string) => { const next = new URLSearchParams(params); next.set("archived", archived); next.set("low_stock", low); next.set("out_of_stock", out); next.delete("page"); return `${pathname}?${next}`; };
  const activeTab = showArchived ? "archived" : outOfStock ? "out" : showLowStock ? "low" : "all";
  if (addOpen) return <ItemModal title={t`Add item`} open onClose={() => setAddOpen(false)} form={form} setForm={setForm} categories={categoryRows} makerspace={makerspace} includeQuantities pending={create.isPending} error={create.error?.message} fieldErrors={fieldErrors(create.error)} onSubmit={() => create.mutate()}>
    {kitEnabled ? <KitDefinitionEditor value={form.kit_components ?? []} onChange={value => setForm(current => ({ ...current, kit_components: value }))} /> : null}
  </ItemModal>;
  return <><QueryErrors queries={[categories]} />{reorder.error}{(
    <ListLayout width="wide" header={{ title: t`Inventory`, subtitle: t`Parts, tools and the stock ready for your next project.`, primary: canEditInventory ? addItem : undefined,
      secondary: { label: t`Export`, menu: [{ label: selectedIds.length ? t`Export CSV (${selectedIds.length} selected)` : t`Export CSV`, pending: exportInventory.isPending, onClick: () => exportInventory.mutate("csv") }, { label: selectedIds.length ? t`Export Excel (${selectedIds.length} selected)` : t`Export Excel`, pending: exportInventory.isPending, onClick: () => exportInventory.mutate("xlsx") }] }, overflow: [...domainSettings.actions, ...loanPayments.actions, { label: t`Equipment kits`, onClick: () => setEquipmentKitsOpen(true) }], meta: plural(products.data?.count ?? 0, { one: "# item", other: "# items" }) }}
      callout={reorder.callout} state={inventoryQueryState(products, "inventory")} isEmpty={!rows.length} filtered={Boolean(search || showArchived || showLowStock || outOfStock || list.values.id || list.values.category)}
      empty={canEditInventory ? { message: t`No parts added yet. Add your first item.`, action: addItem } : { message: t`No parts added yet. A Space Manager or Inventory Manager can add items.` }} filteredEmpty={{ message: showArchived ? t`No archived items.` : showLowStock ? t`Nothing low on stock.` : t`Nothing matches these filters.`, action: { label: t`Clear filters`, onClick: () => list.restore({}) } }}
      tabs={[{ key: "all", label: t`All`, href: href("false", "false", "false") }, { key: "low", label: t`Low stock`, href: href("false", "true", "false") }, { key: "out", label: t`Out of stock`, href: href("false", "false", "true") }, { key: "archived", label: t`Archived`, href: href("true", "false", "false") }]} activeTab={activeTab}
      filters={{ toolbar: <ListViewControls state={list} makerspaceId={makerspace.id} entity="inventory" searchLabel={t`Search inventory`}
        sorts={[["name", t`Name`], ["-name", t`Name descending`], ["available_quantity", t`Available first`], ["-available_quantity", t`Available last`]]}
        activeCount={Number(Boolean(list.values.category))} controls={<InventoryCategoryFilter categories={categoryRows} value={list.values.category} onChange={value => list.setFilter("category", value)} />} /> }}
      bulkBar={{ count: selectedIds.length, onClear: () => setSelectedIds([]), actions: [...(canEditInventory ? [{ label: t`Enable QR`, pending: bulkQr.isPending, onClick: () => openBulkQr(true) }, { label: t`Disable QR`, pending: bulkQr.isPending, onClick: () => openBulkQr(false) }] : []), { label: t`Export CSV`, pending: exportInventory.isPending, onClick: () => exportInventory.mutate("csv") }, { label: t`Export Excel`, pending: exportInventory.isPending, onClick: () => exportInventory.mutate("xlsx") }] }}
      body={{ kind: "table", table: <DataTable<AdminProduct> listState={list} ordering={list.values.ordering} onOrderingChange={value => list.setFilter("ordering", value)} columns={columns} data={rows} getRowId={row => row.id} selectedIds={selectedIds} onSelectionChange={setSelectedIds} /> }}
      pagination={{ page: list.page, pageSize: 24, count: products.data?.count ?? 0, onChange: list.setPage }}
      detail={<>
      {reorder.panel}
      <div role="status" className="text-sm text-muted">{toBuyMessage || bulkQrMessage}
        {bulkQrFailures.length ? <ul className="list-disc ps-5">{bulkQrFailures.map(failure => <li key={failure.id}>{failure.text}</li>)}</ul> : null}
      </div><ErrorText message={exportInventory.error?.message} />
      {editing ? <InventoryItemDetail product={editing} makerspace={makerspace} canViewAudit={canViewAudit} kitEnabled={kitEnabled} form={form} setForm={setForm} categories={categoryRows} onClose={closeEdit}
        pending={update.isPending} error={inventoryRefusalText(update.error)} fieldErrors={fieldErrors(update.error)} canEdit={canEditInventory} onSave={() => update.mutate()}
        editSnapshot={editSnapshot ?? undefined} onDiscard={() => resetDraft(editing)} saveError={update.error}
        onConverted={converted => { setEditing(converted); setForm(current => ({ ...current, tracking_mode: converted.tracking_mode })); toast(converted.tracking_mode === "individual" ? t`${converted.name} is now tracked as individual units.` : t`${converted.name} is now tracked as a count.`); }} onArchive={() => { archive.mutate(editing); closeEdit(); }}
        adjustForm={adjustForm} setAdjustForm={setAdjustForm} adjustPending={adjust.isPending} adjustError={inventoryRefusalText(adjust.error)} onAdjust={() => adjust.mutate(editing)} invalidate={invalidate} /> : itemId ? <DetailLayout presentation="drawer" open onClose={closeEdit} title={t`Inventory item`} state={inventoryQueryState(linkedItem, "this item")} isEmpty={!linkedItem.data?.results.length} empty={{ message: t`This item isn't available in this makerspace. Close this drawer to return to inventory.` }} main={null} /> : null}
      {canUseToBuy ? (
        <Modal open={Boolean(toBuyTarget)} onClose={() => setToBuyTarget(null)} title={t`Add to To buy`} footer={<div className="desk-actions flex flex-wrap justify-end gap-2"><button className="desk-button-ghost" type="button" disabled={toBuy.isPending} onClick={() => setToBuyTarget(null)}>{t`Cancel`}</button><button className="desk-button-primary" type="button" disabled={toBuy.isPending} onClick={() => toBuy.mutate()}>{toBuy.isPending ? t`Adding…` : t`Add`}</button></div>}>
          <div className="grid gap-3 text-sm">
            <p className="font-semibold text-ink">{toBuyTarget?.name}</p>
            <Field label={t`Quantity`}><QuantityStepper label="quantity" min={1} value={toBuyQty} onValueChange={setToBuyQty} /></Field>
            <ErrorText message={toBuy.error?.message} />
          </div>
        </Modal>
      ) : null}
      <Modal open={Boolean(fixTarget)} onClose={() => setFixTarget(null)} title={t`Move to repair shelf`} footer={<div className="desk-actions flex flex-wrap justify-end gap-2"><button className="desk-button-ghost" type="button" disabled={moveToFix.isPending} onClick={() => setFixTarget(null)}>{t`Cancel`}</button><button className="desk-button-warn" type="button" disabled={moveToFix.isPending || !fixTarget || Number(fixQty) < 1 || Number(fixQty) > (fixTarget?.available_quantity ?? 0)} onClick={() => moveToFix.mutate()}>{moveToFix.isPending ? t`Moving…` : t`Move to repair shelf`}</button></div>}>
        <div className="grid gap-3 text-sm">
          <p className="font-semibold text-ink">{fixTarget?.name}</p>
          <p className="text-muted">{t`Move available units out of circulation for repair.`}</p>
          <Field label={t`Quantity (${fixTarget?.available_quantity ?? 0} available)`}><QuantityStepper label="quantity" min={1} max={fixTarget?.available_quantity ?? 1} value={fixQty} onValueChange={setFixQty} /></Field>
          <ErrorText message={inventoryRefusalText(moveToFix.error)} />
        </div>
      </Modal>
      <Modal open={Boolean(assetFixTarget)} onClose={() => setAssetFixTarget(null)} title={assetFixTarget ? t`Choose an asset to repair · ${assetFixTarget.name}` : t`Choose an asset to repair`} footer={<div className="desk-actions flex flex-wrap justify-end gap-2"><button className="desk-button-ghost" type="button" onClick={() => setAssetFixTarget(null)}>{t`Close`}</button></div>}>
        {assetFixTarget ? <IndividualAssets productId={assetFixTarget.id} makerspaceId={makerspace.id} refreshInventory={invalidate} /> : null}
      </Modal>
      {domainSettings.dialog}
      {loanPayments.dialog}
      <Modal open={equipmentKitsOpen} onClose={() => setEquipmentKitsOpen(false)} title={t`Equipment kits`}><EquipmentKitManager tenant={makerspace.id} canEdit={canEditInventory} /></Modal>
      <ConfirmDialog open={qrConfirm !== null} title={qrConfirm ? t`Enable public QR` : t`Disable public QR`} message={qrConfirm ? plural(selectedIds.length, { one: "Enable public self-checkout QR for # selected item?", other: "Enable public self-checkout QR for # selected items?" }) : plural(selectedIds.length, { one: "Disable public self-checkout QR for # selected item?", other: "Disable public self-checkout QR for # selected items?" })} confirmLabel={qrConfirm ? t`Enable` : t`Disable`} pending={bulkQr.isPending} error={bulkQr.error} onCancel={() => setQrConfirm(null)} onConfirm={() => { if (qrConfirm !== null) bulkQr.mutate(qrConfirm); }} />
      </>} />
  )}</>;
}
