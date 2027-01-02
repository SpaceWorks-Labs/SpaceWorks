import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { invalidateInventoryViews } from "../queryInvalidation";
import { InventoryPublicPreview } from "./InventoryPublicPreview";
import type { ReactNode } from "react";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Field, StatusBadge, StatCard, DataTable, EmptyState, ErrorBlock, ErrorText, ListRow, Modal, OverflowMenu, Pagination, RelativeTime } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { QrImage } from "./QrImage";
import { AssetEditForm } from "./AssetEditForm";
import { FormPageLayout } from "../../../components/layouts";
import { InventoryItemFields } from "./InventoryItemFields";
import type { LendingFlagSpace } from "./InventoryLendingFlags";
import { type Category, useStaffGet } from "./shared";
import {
  adjustUnreadable,
  assetStatusLabel,
  formatActor,
  scanContextLabel,
  countProblems,
  type Actor,
  type AdjustmentForm,
  type AdminProduct,
  type InventoryAssetRow,
  type ItemForm,
  type QrHistoryResponse,
} from "./InventoryPanelShared";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { inventoryRefusalText } from "./inventoryRefusals";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export function ItemModal({ title, open, onClose, pending, onSubmit, ...fields }: {
  title: string; open: boolean; onClose: () => void; form: ItemForm; setForm: (updater: (current: ItemForm) => ItemForm) => void; categories: Category[];
  includeQuantities?: boolean; pending: boolean; error?: string; onSubmit: () => void; children?: ReactNode;
  makerspace?: LendingFlagSpace; fieldErrors?: Record<string, string>;
}) {
  if (!open) return null;
  return <FormPageLayout header={{ title, subtitle: t`Add a part to your Space Works catalogue.` }} state={{ status: "ready" }}
    form={<InventoryItemFields {...fields} />} submit={{ label: t`Add item`, pending, pendingLabel: t`Adding…`, disabled: !fields.form.name.trim() || Object.keys(countProblems(fields.form, Boolean(fields.includeQuantities))).length > 0,
      disabledReason: fields.form.name.trim() ? t`Fill in every number before adding the item.` : t`Enter an item name.`, onClick: onSubmit }}
    cancel={{ label: t`Cancel`, onClick: onClose }} preview={{ label: t`Public catalogue preview`, content: <InventoryPublicPreview form={fields.form} category={fields.categories.find(category => String(category.id) === fields.form.category)?.name} /> }} />;
}

export function QuantityAdjust({ product, form, setForm, pending, error, onSubmit }: { product: AdminProduct; form: AdjustmentForm; setForm: (updater: (current: AdjustmentForm) => AdjustmentForm) => void; pending: boolean; error?: string; onSubmit: () => void }) {
  useUnsavedWork([form.delta_available, form.delta_damaged, form.delta_lost, form.reason].some(value => value !== "" && value !== "0"));
  return (
    <div className="@container grid gap-3 border-t border-line pt-3">
      <h3 className="title-section">{t`Adjust quantities`}</h3>
      <div className="grid gap-2 @lg:grid-cols-3"><InventoryMetric label={t`Available`} value={product.available_quantity} /><InventoryMetric label={t`Damaged`} value={product.damaged_quantity} /><InventoryMetric label={t`Lost`} value={product.lost_quantity} /></div>
      <div className="grid gap-2 @lg:grid-cols-3"><Field label={t`± Available`}><NumberTextInput className="desk-input" value={form.delta_available} onChange={text => setForm((c) => ({ ...c, delta_available: text }))} /></Field><Field label={t`± Damaged`}><NumberTextInput className="desk-input" value={form.delta_damaged} onChange={text => setForm((c) => ({ ...c, delta_damaged: text }))} /></Field><Field label={t`± Lost`}><NumberTextInput className="desk-input" value={form.delta_lost} onChange={text => setForm((c) => ({ ...c, delta_lost: text }))} /></Field></div>
      {adjustUnreadable(form) ? <p className="text-sm text-danger">{t`Enter a whole number.`}</p> : null}
      <Field label={t`Adjustment reason`}><input className="desk-input" value={form.reason} onChange={(e) => setForm((c) => ({ ...c, reason: e.target.value }))} /></Field>
      {!form.reason.trim() ? <p className="text-sm text-muted">{t`Add an adjustment reason to continue.`}</p> : null}
      <div className="desk-actions flex justify-end"><button className="desk-button-primary w-full @md:w-auto" type="button" disabled={pending || !form.reason.trim() || adjustUnreadable(form)} onClick={onSubmit}>{pending ? t`Applying…` : t`Apply adjustment`}</button></div>
      <ErrorText message={error} />
    </div>
  );
}

export function QrHistory({ title, queryKey, path, defaultOpen = false }: { title: string; queryKey: unknown[]; path: string; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const history = useStaffGet<QrHistoryResponse>(queryKey, path, open);
  const rows = history.data?.scans ?? [];
  return (
    <div className="grid w-full gap-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="title-section">{title}</h3>
        <button className="desk-button-ghost" type="button" onClick={() => setOpen((value) => !value)}>{open ? t`Hide` : t`History`}</button>
      </div>
      {open && history.isLoading ? <LogoLoader size={48} className="min-h-32 py-3" /> : null}
      {open && history.error ? <ErrorBlock error={history.error} resource={t`history`} onRetry={isRetryable(history.error) ? () => { void history.refetch(); } : undefined} /> : null}
      {open && !history.isLoading && !history.error && !rows.length ? <EmptyState message={t`No QR scans recorded. Future scans will appear here.`} /> : null}
      {open && rows.length ? <div className="grid gap-3">{rows.map(scan => <ListRow key={scan.id} title={scanContextLabel(scan.context)} meta={<RelativeTime date={scan.created_at} exact />} right={scan.actor ? <span className="text-sm text-muted">{t`Scanned by staff account #${ph({ actor: scan.actor })}`}</span> : null} />)}</div> : null}

    </div>
  );
}

export function IndividualAssets({ productId, makerspaceId, refreshInventory, canEdit = true }: { productId: number; makerspaceId: number; refreshInventory: () => void; canEdit?: boolean }) {
  const queryClient = useQueryClient();
  const [editingAssetId, setEditingAssetId] = useState<number | null>(null);
  const [historyAssetId, setHistoryAssetId] = useState<number | null>(null);
  // The unit list is DRF-paginated at 24; without a pager units 25+ could never be seen or edited.
  const [page, setPage] = useState(1);
  const assets = useStaffGet<{ count?: number; results: InventoryAssetRow[] }>(["inventory-assets", productId, page], `/admin/inventory/${productId}/assets?page=${page}`);
  useStepBackPage(assets, page, setPage);
  const saveAsset = () => {
    setEditingAssetId(null);
    queryClient.invalidateQueries({ queryKey: ["inventory-assets", productId] });
    refreshInventory();
  };
  const action = useMutation({
    mutationFn: ({ assetId, action }: { assetId: number; action: "shelve" | "repair" }) =>
      staffRequest(`/admin/assets/${assetId}/fix-status`, {
        method: "POST",
        body: JSON.stringify({ action }),
      }),
    onSuccess: () => {
      void invalidateInventoryViews(queryClient, makerspaceId);
    },
  });
  const rows = assets.data?.results ?? [];
  const selected = rows.find(asset => asset.id === editingAssetId);
  return <section className="mt-6 grid gap-4"><h3 className="title-section">{t`Individual assets`}</h3>
    {assets.isLoading ? <LogoLoader size={48} className="min-h-40 py-3" /> : assets.error ? <ErrorBlock error={assets.error} resource={t`assets`} onRetry={isRetryable(assets.error) ? () => { void assets.refetch(); } : undefined} /> : <DataTable data={rows} getRowId={asset => asset.id} emptyTitle={t`No units yet. Create them under QR labels → Units, or convert this item from a count so its stock becomes units.`} columns={[
      { key: "asset_tag", header: t`Asset`, render: asset => <div className="min-w-0 [overflow-wrap:anywhere]"><strong>{asset.asset_tag}</strong><p className="text-xs text-muted">{asset.serial_number}</p></div> },
      { key: "box_label", header: t`Container` },
      { key: "status", header: t`Status`, render: asset => <StatusBadge status={asset.status} label={assetStatusLabel(asset.status)} /> },
      { key: "qr", header: t`QR`, render: asset => asset.qr_code_id ? <details><summary className="desk-button-ghost">{t`Show QR`}</summary><div className="w-40 max-w-full"><QrImage qrId={asset.qr_code_id} label={asset.asset_tag} /></div><p className="break-all text-xs">{asset.qr_payload}</p></details> : t`No QR linked` },
      ...(canEdit ? [{ key: "actions", header: "", render: (asset: InventoryAssetRow) => <div className="flex flex-wrap items-center gap-2">
        <button className="desk-button-ghost" disabled={action.isPending || (asset.status !== "maintenance" && !["available", "damaged"].includes(asset.status))}
          onClick={() => action.mutate({ assetId: asset.id, action: asset.status === "maintenance" ? "repair" : "shelve" })}>{action.isPending && action.variables?.assetId === asset.id ? t`Updating…` : asset.status === "maintenance" ? t`Move back to inventory` : t`To fix`}</button>
        <button className="desk-button-ghost" type="button" aria-label={t`Edit ${ph({ assetTag: asset.asset_tag })}`} onClick={() => setEditingAssetId(asset.id)}>{t`Edit`}</button>
        <OverflowMenu label={t`Actions for ${ph({ assetTag: asset.asset_tag })}`} actions={[{ label: t`QR history`, onClick: () => setHistoryAssetId(asset.id) }]} />
      </div> }] : []),
    ]} />}
    <Pagination page={page} totalPages={Math.ceil((assets.data?.count ?? 0) / 24)} count={assets.data?.count} pageSize={24} onChange={setPage} />
    {/* FLOW-LEND unit_reserved and the other inventory refusals read as plain copy (UI-EDIT-A). */}
    {action.error ? <ErrorText message={inventoryRefusalText(action.error)} /> : null}
    <Modal open={Boolean(selected)} onClose={() => setEditingAssetId(null)} title={selected ? t`Edit ${ph({ assetTag: selected.asset_tag })}` : t`Edit asset`}>
      {selected ? <AssetEditForm key={selected.id} asset={selected} makerspaceId={makerspaceId} onSaved={saveAsset} onCancel={() => setEditingAssetId(null)} /> : null}
    </Modal>
    <Modal open={historyAssetId !== null} onClose={() => setHistoryAssetId(null)} title={t`Asset QR history`}>{historyAssetId ? <QrHistory key={historyAssetId} defaultOpen title={t`Asset QR history`} queryKey={["asset-qr-history", historyAssetId]} path={`/admin/assets/${historyAssetId}/qr-history`} /> : null}</Modal>
  </section>;
}

export function InventoryAvailability({ product }: { product: AdminProduct }) {
  const isLowStock = product.available_quantity <= Math.ceil(product.total_quantity * 0.2);
  const badge = product.available_quantity <= 0 ? <StatusBadge status="unavailable" label={t`Unavailable`} /> : isLowStock ? <StatusBadge status="limited" label={t`Limited`} /> : <StatusBadge status="available" label={t`Available`} />;
  return <span className="inline-flex flex-wrap items-center gap-2"><span className="inline-block min-w-8 font-medium tabular-nums text-ink">{product.available_quantity}</span>{badge}</span>;
}

export function InventoryMetric({ label, value }: { label: string; value: number }) {
  return <StatCard label={label} value={value} />;
}

export function AttributionLine({ acceptedBy, issuedBy }: { acceptedBy: Actor | null; issuedBy: Actor | null }) {
  const parts = [
    acceptedBy ? t`Accepted by ${ph({ acceptedBy: formatActor(acceptedBy) })}` : "",
    issuedBy ? t`Issued by ${ph({ issuedBy: formatActor(issuedBy) })}` : "",
  ].filter(Boolean);
  return parts.length ? <p className="text-xs text-muted">{parts.join(" | ")}</p> : null;
}
