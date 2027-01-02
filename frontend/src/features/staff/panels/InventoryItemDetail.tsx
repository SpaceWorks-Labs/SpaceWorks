import { ItemEligibility } from "../eligibility/ItemEligibility";
import { ph, t } from "@lingui/core/macro";
import { InventoryDetailNavigation } from "./InventoryDetailNavigation";
import { useState, type Dispatch, type SetStateAction } from "react";
import { inventoryArchiveMessage } from "./inventoryRefusals";
import { TrackingConversionDialog } from "./TrackingConversionDialog";
import { useSearchParams } from "react-router-dom";
import { useTenantPath } from "../../../lib/tenant";
import { isVersionConflict } from "../../../lib/api/errors";
import { DetailLayout } from "../../../components/layouts";
import { ErrorText, SettingsActions, StatCard } from "../../../components/ui";
import { ImageUploader } from "../ImageUploader";
import { KitDefinitionEditor } from "../../inventory/KitChecklist";
import { ChainOfCustodyBlock } from "./LoanTimeline";
import { InventoryItemFields } from "./InventoryItemFields";
import { PriceOverrideCard } from "../pricing/PriceOverrideCard";
import { IndividualAssets, InventoryAvailability, QrHistory, QuantityAdjust } from "./InventoryPanelParts";
import { LendingHistory } from "./InventoryLendingHistory";
import { InventoryItemRelated } from "./InventoryItemRelated";
import { countProblems, formFromProduct, itemChanges, type AdjustmentForm, type AdminProduct, type ItemForm } from "./InventoryPanelShared";
import type { Category, Makerspace } from "./shared";
import { capabilityOn } from "../../../lib/features";
import { ItemWaitlist } from "./ItemWaitlist";
import { ShowOnShelf } from "../shelf/ShowOnShelf";
export function InventoryItemDetail({ product, makerspace, canViewAudit, kitEnabled, form, setForm, categories, onClose, pending, error, onSave, onArchive,
  adjustForm, setAdjustForm, adjustPending, adjustError, onAdjust, invalidate, canEdit = true, fieldErrors, onConverted, editSnapshot, onDiscard, saveError }: {
  canEdit?: boolean; fieldErrors?: Record<string, string>; onConverted?: (product: AdminProduct) => void;
  editSnapshot?: AdminProduct; onDiscard?: () => void; saveError?: unknown;
  product: AdminProduct; makerspace: Makerspace; canViewAudit: boolean; kitEnabled: boolean; form: ItemForm; setForm: Dispatch<SetStateAction<ItemForm>>;
  categories: Category[]; onClose: () => void; pending: boolean; error?: string; onSave: () => void; onArchive: () => void;
  adjustForm: AdjustmentForm; setAdjustForm: Dispatch<SetStateAction<AdjustmentForm>>; adjustPending: boolean; adjustError?: string; onAdjust: () => void; invalidate: () => void;
}) {
  const publicPath = useTenantPath(makerspace.slug, "central");
  const [params] = useSearchParams();
  const allowed = ["details", "stock", "qr", ...(canViewAudit ? ["history", "custody"] : []), "related"];
  const active = allowed.includes(params.get("itemTab") ?? "") ? params.get("itemTab")! : "details";
  const href = (key: string) => { const next = new URLSearchParams(params); next.set("itemTab", key); return `?${next}`; };
  const original = formFromProduct(editSnapshot ?? product, kitEnabled);
  const dirty = Object.keys(itemChanges(form, original)).length > 0;
  const [converting, setConverting] = useState(false);
  const assetUnitsOn = makerspace.enabled_modules?.includes("asset_units") ?? true;
  const individual = product.tracking_mode === "individual";
  const canConvert = canEdit && (individual || assetUnitsOn);
  return <InventoryDetailNavigation><DetailLayout leaveGuard={canEdit && dirty ? t`Your unsaved changes will be lost.` : undefined} presentation="drawer" open onClose={onClose} drawerWidth={720} title={product.name}
    identity={product.image_url ? { kind: "image", src: product.image_url } : { kind: "icon", icon: "Circle", tone: "accent" }}
    status={<InventoryAvailability product={product} />} state={{ status: "ready" }}
    meta={[product.tracking_mode === "individual" ? t`Individual units` : t`Count-tracked`, form.is_public ? t`Public item` : t`Private item`]}
    actions={product.is_public ? { secondary: { label: t`View public page ↗`, href: publicPath(`items/${product.id}`), external: true } } : undefined}
    tabs={allowed.map(key => ({ key, label: ({ details: t`Details`, stock: t`Stock`, qr: t`QR & assets`, history: t`History`, custody: t`Custody`, related: t`Related` } as Record<string, string>)[key], href: href(key) }))} activeTab={active}
    main={<>
      {active === "details" ? <ShowOnShelf makerspaceId={makerspace.id} targetType="item" targetId={product.id} name={product.name} /> : null}
      {active === "details" ? <><InventoryItemFields form={form} setForm={setForm} categories={categories} error={error} makerspace={makerspace} readOnly={!canEdit} fieldErrors={fieldErrors}
        onConvert={canConvert && onConverted ? () => setConverting(true) : undefined}>
        {canEdit ? <>{kitEnabled ? <KitDefinitionEditor value={form.kit_components ?? []} onChange={value => setForm(current => ({ ...current, kit_components: value }))} /> : null}
        <ImageUploader endpoint={`/admin/inventory/${product.id}/image`} currentUrl={product.image_url} label={t`Item photo`} onChanged={invalidate} />
        <PriceOverrideCard makerspaceId={makerspace.id} targetType="inventory_product" targetId={product.id} /></> : null}
      </InventoryItemFields>{canEdit && dirty ? <SettingsActions onDiscard={onDiscard ?? (() => setForm(original))} onSave={onSave} pending={pending} disabled={!form.name.trim() || Object.keys(countProblems(form, false)).length > 0 || isVersionConflict(saveError)} /> : null}</> : null}
      {active === "stock" ? <div className="@container grid gap-6"><div className="grid grid-cols-2 gap-3 @xl:grid-cols-3">{[
        [t`Total`, product.total_quantity], [t`Available`, product.available_quantity], [t`Issued`, product.issued_quantity], [t`Damaged`, product.damaged_quantity], [t`Lost`, product.lost_quantity],
        [t`Reserved`, product.reserved_quantity], [t`On repair shelf`, product.needs_fix_quantity],
      ].map(([label, value]) => <StatCard key={label} label={String(label)} value={value} />)}</div>
        {/* INV-FLOWS: an individual item's stock is owned by its units (adjust-quantity answers 409 individual_stock_is_unit_owned). */}
        {canEdit && product.tracking_mode !== "individual" ? <QuantityAdjust product={product} form={adjustForm} setForm={setAdjustForm} pending={adjustPending} error={adjustError} onSubmit={onAdjust} /> : null}
        {canEdit && individual && assetUnitsOn ? <p className="text-sm text-muted">{t`This item's stock follows its units. Change a unit's status below, or move it to the repair shelf, instead of adjusting counts.`}</p> : null}
        {individual && assetUnitsOn ? <IndividualAssets productId={product.id} makerspaceId={makerspace.id} refreshInventory={invalidate} canEdit={canEdit} /> : null}
        {capabilityOn(makerspace, "loans.waitlist") ? <ItemWaitlist makerspaceId={makerspace.id} productId={product.id} timeZone={makerspace.timezone} /> : null}</div> : null}
      {active === "qr" ? <><QrHistory defaultOpen title={t`Product QR history`} queryKey={["product-qr-history", product.id]} path={`/admin/inventory/${product.id}/qr-history`} />{individual && assetUnitsOn ? <IndividualAssets productId={product.id} makerspaceId={makerspace.id} refreshInventory={invalidate} canEdit={canEdit} /> : null}</> : null}
      {active === "history" && canViewAudit ? <LendingHistory productId={product.id} /> : null}
      {active === "custody" && canViewAudit ? <ChainOfCustodyBlock productId={product.id} makerspaceId={makerspace.id} /> : null}
      {active === "details" ? <ItemEligibility makerspaceId={makerspace.id} area="public_inventory" itemKey={`product:${product.id}`} /> : null}
      {active === "related" ? <InventoryItemRelated product={product} makerspaceId={makerspace.id} /> : null}
      {active !== "details" ? <ErrorText message={error} /> : null}
      {converting && canConvert && onConverted ? <TrackingConversionDialog open product={product} makerspaceId={makerspace.id} slug={makerspace.slug} onClose={() => setConverting(false)}
        onConverted={converted => { setConverting(false); onConverted(converted); }} /> : null}
    </>}
    danger={canEdit && !product.is_archived ? [{ title: t`Archive item`, consequence: t`Hides this item from active inventory and the public catalogue. You can undo this change.`, action: { label: t`Archive`, onClick: onArchive, confirm: { title: t`Archive ${ph({ productName: product.name })}?`, message: inventoryArchiveMessage(product) } } }] : undefined} /></InventoryDetailNavigation>;
}
