import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ph, plural, t } from "@lingui/core/macro";
import type React from "react";
import { useState } from "react";
import { AsyncSearchPicker } from "../AsyncSearchPicker";
import { ContainerSearchPicker } from "./SearchPickers";
import { ListLayout, DetailLayout } from "../../../components/layouts";
import { ErrorText, Field, Modal, EmptyState, ListRow, RelativeTime, SegmentedControl, StatusPill } from "../../../components/ui";
import { inventoryQueryState } from "./inventoryPresentation";
import { QrImage } from "./QrImage";
import { QrLabelPrinterSend } from "./QrLabelPrinterSend";
import { type BatchItem, useQrBatchBuilder } from "./useQrBatchBuilder";
import type { Makerspace, Product } from "./shared";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { assetStatusLabel } from "./InventoryPanelShared";
import { inventoryRefusalText } from "./inventoryRefusals";

const modeLabel = (mode: string) => mode === "individual" ? t`individual units` : t`count`;
const targetLabel = (type: string, id: number) => type === "asset" ? t`Unit #${id}` : type === "box" ? t`Box #${id}` : type === "product" ? t`Item #${id}` : t`Label #${id}`;
export function QrTools({ makerspace }: { makerspace: Makerspace }) {
 const {
   batchId, setBatchId, batchModalOpen, setBatchModalOpen, batchTitle,
   setBatchTitle, batches, batchPage, setBatchPage, createBatch, batch, batchItems, printableCount, replaceLabel,
   downloadZip, labelMode, setLabelMode, productId, setProductId, selectProduct,
   productOptions, hasBatch, products, selectedProduct, selectedIsIndividual,
   assetUnitsEnabled, assetCount, setAssetCount, assetPrefix, setAssetPrefix,
   canGenerateAssets, generateAssets, assetId, setAssetId, assets,
   assetOptions, canReprintAsset, reprintAsset, canAddItemQr, addProduct,
   containersEnabled, container, setContainer, addContainer,
 } = useQrBatchBuilder({ makerspace });
  // The label adapter needs both modules (server: devices/label_access.MODULES).
  const labelPrintersOn = ["devices", "qr_print_batches"].every(key => (makerspace.enabled_modules ?? []).includes(key));
  const createDialog = <>
      <Modal open={batchModalOpen} onClose={() => setBatchModalOpen(false)} title={t`Create QR print batch`} footer={<ModalActions pending={createBatch.isPending} onCancel={() => setBatchModalOpen(false)} onSubmit={() => createBatch.mutate()} submitLabel={t`Create batch`} disabled={!batchTitle.trim()} />}>
        <Field label={t`Batch title`}><input className="desk-input w-full" value={batchTitle} onChange={(event) => setBatchTitle(event.target.value)} /></Field>
        {createBatch.isError ? <ErrorText message={createBatch.error.message} /> : null}
      </Modal>
  </>;
  if (!batchId) return <ListLayout header={{ title: t`QR labels`, subtitle: t`Print labels for items, units and boxes.`, primary: { label: t`New batch`, onClick: () => setBatchModalOpen(true) } }}
    state={inventoryQueryState(batches, "label batches")} isEmpty={!batches.data?.results.length}
    empty={{ message: t`No label batches yet. Start one to print QR labels.`, action: { label: t`New batch`, onClick: () => setBatchModalOpen(true) } }}
    pagination={{ page: batchPage, pageSize: 24, count: batches.data?.count ?? 0, onChange: page => setBatchPage(page), query: batches, onGone: page => setBatchPage(page, true) }}
    body={{ kind: "rows", rows: batches.data?.results.map(item => <ListRow key={item.id} title={item.title} identity={{ kind: "date", date: item.created_at }} meta={<RelativeTime date={item.created_at} />} onClick={() => setBatchId(String(item.id))} />) }} detail={createDialog} />;
  return <DetailLayout title={batch.data?.title ?? t`QR labels`} back={{ label: t`All batches`, onClick: () => setBatchId("") }} state={inventoryQueryState(batch, "this label batch")} meta={[plural(ph({ batchItemsCount: batchItems.length }), { one: "# label", other: "# labels" })]}
    actions={{ primary: { label: t`Download all (ZIP)`, pending: downloadZip.isPending, pendingLabel: t`Preparing…`, disabled: !printableCount, disabledReason: batchItems.length ? t`Every label here was revoked. Replace one first.` : t`Add a label to this batch first.`, onClick: () => downloadZip.mutate() },
      secondary: { label: t`New batch`, icon: "Plus", onClick: () => setBatchModalOpen(true) } }}
    main={<div className="grid gap-6">
        <ActionBox title={t`Add labels`}>
          <SegmentedControl label={t`Label type`} value={labelMode} options={[{ value: "item", label: t`Item` },
            ...(assetUnitsEnabled ? [
              { value: "units", label: t`Units` },
              { value: "add-units", label: t`Add units` },
              { value: "reprint", label: t`Reprint a unit` },
            ] : []),
            ...(containersEnabled ? [{ value: "container", label: t`Container` }] : [])]} onChange={value => { setLabelMode(value); setProductId(""); setAssetId(""); setContainer(null); }} />
          <QueryErrors queries={[products]} />
          {labelMode === "container" ? <div className="mt-2 grid gap-2">
            <ContainerSearchPicker makerspaceId={makerspace.id} label={t`Container`} value={container ? String(container.id) : ""} disabled={!hasBatch}
              onChange={(_id, picked) => setContainer(picked)} />
            <button className="desk-button w-fit" type="button" disabled={!hasBatch || !container || addContainer.isPending} onClick={() => addContainer.mutate()}>
              {addContainer.isPending ? <><BoxArt size={16} mono />{t`Adding…`}</> : t`Add container label`}
            </button>
            {container && !container.qr_code_id ? <p className="text-xs text-muted">{t`The old code of this container was revoked. Adding its label gives it a new code.`}</p> : null}
            {addContainer.isError ? <ErrorText message={addContainer.error.message} /> : null}
          </div> : <ProductPicker products={productOptions.filter(product => labelMode === "item" ? product.tracking_mode !== "individual" : product.tracking_mode === "individual")}
            value={productId} disabled={!hasBatch || !products.isSuccess} onChange={selectProduct} />}
          {selectedProduct ? <p className="mt-2 text-xs text-muted">{t`Tracked as ${ph({ modeLabel: modeLabel(selectedProduct.tracking_mode) })}`}</p> : null}
          {selectedIsIndividual && assetUnitsEnabled ? (
            <div className="mt-2 grid gap-3">
              {labelMode === "units" || labelMode === "add-units" ? <div className="grid gap-2 sm:grid-cols-[110px_1fr_auto]">
                <Field label={t`Unit count`}><input className="desk-input" inputMode="numeric" value={assetCount} onChange={(event) => setAssetCount(event.target.value)} /></Field>
                <Field label={t`Label prefix`}><input className="desk-input" value={assetPrefix} onChange={(event) => setAssetPrefix(event.target.value)} /></Field>
                <button className="desk-button" type="button" disabled={!canGenerateAssets || generateAssets.isPending} onClick={() => generateAssets.mutate()}>
                  {generateAssets.isPending ? <><BoxArt size={16} mono />{t`Generating…`}</>
                    : labelMode === "add-units" ? t`Add units` : t`Generate missing/new unit QRs`}
                </button>
              </div> : null}
              {labelMode === "reprint" ? <div className="grid gap-2 border-t border-line pt-3 sm:grid-cols-[minmax(0,1fr)_auto]">
                <Field label={t`Existing unit to reprint`}><select className="desk-input w-full" value={assetId} disabled={!hasBatch || !assets.isSuccess} onChange={(event) => setAssetId(event.target.value)}>
                  <option value="">{t`Existing unit to reprint`}</option>
                  {assetOptions.map((asset) => (
                    <option key={asset.id} value={asset.id}>
                      {asset.asset_tag} | {assetStatusLabel(asset.status)} | {asset.qr_code_id ? t`QR #${ph({ qrCodeId: asset.qr_code_id })}` : t`no QR linked`}
                    </option>
                  ))}
                </select></Field>
                <button className="desk-button" type="button" disabled={!canReprintAsset || !assets.isSuccess || reprintAsset.isPending} onClick={() => reprintAsset.mutate()}>
                  {reprintAsset.isPending ? <><BoxArt size={16} mono />{t`Adding…`}</> : t`Reprint unit QR`}
                </button>
              </div> : null}
              {assets.isLoading ? <LogoLoader label={t`Loading units…`} size={48} className="min-h-16 py-3" /> : null}
              <QueryErrors queries={[assets]} />
              {assets.isSuccess && !assetOptions.length ? <p className="text-sm text-muted">{t`No individual units yet.`}</p> : null}
            </div>
          ) : null}
          {labelMode === "item" ? (
            <button className="desk-button mt-2" type="button" disabled={!canAddItemQr || addProduct.isPending} onClick={() => addProduct.mutate()}>
              {addProduct.isPending ? <><BoxArt size={16} mono />{t`Adding…`}</> : t`Add/reprint item QR`}
            </button>
          ) : null}
          {addProduct.isError ? <ErrorText message={addProduct.error.message} /> : null}
          {reprintAsset.isError ? <ErrorText message={reprintAsset.error.message} /> : null}
          {generateAssets.isError ? <ErrorText message={inventoryRefusalText(generateAssets.error)} /> : null}
        </ActionBox>

        <div className="rounded-md border border-line bg-surface p-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="title-section">{t`Labels in this batch`}</h3>
              <p className="text-sm text-muted">{plural(ph({ batchItemsCount: batchItems.length }), { one: "# QR label in this batch", other: "# QR labels in this batch" })}</p>
              {printableCount < batchItems.length ? <p className="text-sm text-ink">{plural(ph({ revokedCount: batchItems.length - printableCount }), { one: "# label was revoked and is not printed.", other: "# labels were revoked and are not printed." })}</p> : null}
            </div>

          </div>
          {batch.isLoading ? <LogoLoader label={t`Loading batch…`} size={48} className="min-h-16 py-3" /> : null}
          {batch.isError ? <ErrorText message={batch.error.message} /> : null}
          {!batch.isLoading && !batchItems.length ? <EmptyState message={t`This batch is empty. Add an item or units to start.`} /> : null}
          {/* Fill by label size, not breakpoint: two labels across a phone, more on wide screens, never one giant QR. */}
          <div className="mt-4 grid grid-cols-[repeat(auto-fill,minmax(min(9rem,100%),1fr))] gap-3">
            {batchItems.map((item) => (
              <article key={item.id} className="rounded-md border border-line bg-bg p-3 text-center">
                {item.qr_code ? <QrImage qrId={item.qr_code.id} label={item.label_text} />
                  : <RevokedLabel item={item} draft={batch.data?.status === "draft"} pending={replaceLabel.isPending} onReplace={() => replaceLabel.mutate(item)}
                    error={replaceLabel.variables?.id === item.id ? replaceLabel.error?.message : undefined} />}
                <p className="mt-2 text-sm font-semibold text-ink [overflow-wrap:anywhere]">{item.label_text}</p>
                <p className="text-xs text-muted">{targetLabel(item.target_type, item.target_id)}</p>
              </article>
            ))}
          </div>
          {downloadZip.isError ? <ErrorText message={(downloadZip.error as Error).message} /> : null}
        </div>
        {labelPrintersOn && Number(batchId) ? <QrLabelPrinterSend makerspaceId={makerspace.id} batchId={Number(batchId)} hasItems={printableCount > 0} /> : null}
        {createDialog}
    </div>} />;
}

/** A label whose code was revoked: it says so in words, and a new code can take its place. */
function RevokedLabel({ item, draft, pending, error, onReplace }: { item: BatchItem; draft: boolean; pending: boolean; error?: string; onReplace: () => void }) {
  return <div className="grid min-h-32 place-content-center justify-items-center gap-2 rounded-md border border-dashed border-line p-2">
    <StatusPill label={t`Revoked`} tone="danger" />
    <p className="text-xs text-muted">{!draft ? t`This batch was already printed. Put the new label in a new batch.`
      : t`This label is not printed.`}</p>
    {draft ? <button type="button" className="desk-button" disabled={pending} aria-label={t`Replace the label of ${ph({ label: item.label_text })}`} onClick={onReplace}>{t`Replace`}</button> : null}
    <ErrorText message={error} />
  </div>;
}

/** Searchable over the loaded items, instead of a native select over hundreds of rows (persona-fx-lending F6). */
function ProductPicker({ products, value, disabled, onChange }: { products: Product[]; value: string; disabled: boolean; onChange: (id: string) => void }) {
  const [term, setTerm] = useState("");
  const option = (product: Product) => ({ id: product.id, label: product.name,
    detail: t`${ph({ modeLabel: modeLabel(product.tracking_mode) })} | ${ph({ availableQuantity: product.available_quantity })} available` });
  const needle = term.toLocaleLowerCase();
  const matches = products.filter(product => !needle || product.name.toLocaleLowerCase().includes(needle)).slice(0, 50);
  const held = products.find(product => String(product.id) === value);
  return <AsyncSearchPicker label={t`Inventory item`} placeholder={t`Type an item name`} disabled={disabled}
    selected={held ? [option(held)] : []} options={matches.map(option)} emptyText={t`No matching item.`}
    onSearch={setTerm} onChange={next => onChange(next.length ? String(next[next.length - 1].id) : "")} />;
}

function ActionBox({ children, title }: { children: React.ReactNode; title: string }) {
  return <section className="rounded-md border border-line bg-surface p-3"><h3 className="title-section mb-2">{title}</h3>{children}</section>;
}

function ModalActions(props: { pending: boolean; disabled: boolean; submitLabel: string; onCancel: () => void; onSubmit: () => void }) {
  return (
    <div className="flex flex-wrap justify-end gap-2">
      <button className="desk-button-ghost" type="button" disabled={props.pending} onClick={props.onCancel}>{t`Cancel`}</button>
      <button className="desk-button-primary" type="button" disabled={props.pending || props.disabled} onClick={props.onSubmit}>
        {props.pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : props.submitLabel}
      </button>
    </div>
  );
}
