import { t } from "@lingui/core/macro";
import { useSearchParams } from "react-router-dom";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { downloadStaffFile, staffRequest } from "../../../lib/api";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { type Makerspace, type Product, useStaffGet } from "./shared";
import { invalidateInventoryViews, invalidateQrViews } from "../queryInvalidation";

type ListResponse<T> = { count?: number; results: T[] };
type QrCode = { id: number; payload: string; target_type: string; target_id: number };
type AssetRow = { id: number; asset_tag: string; serial_number: string; status: string; box_label: string | null; qr_code_id: number | null; qr_payload: string | null };
type Batch = { id: number; title: string; status: string; created_at: string };
/** `qr_code` is null once the code was revoked: that label is never printed. */
export type BatchItem = { id: number; qr_code: QrCode | null; label_text: string; target_type: string; target_id: number };
/** A box whose code was revoked gets a new one; the old code stays revoked (journeys-leads-2 L1). */
export const newBoxCode = (makerspaceId: number, boxId: number) => staffRequest<QrCode>("/admin/qr/tools",
  { method: "POST", body: JSON.stringify({ makerspace_id: makerspaceId, box_id: boxId }) });
type BatchDetail = Batch & { items: BatchItem[] };

export function useQrBatchBuilder({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const batchId = params.get("batch") ?? "";
  const setBatchId = (id: string, replace = false) => setParams(current => { if (id) current.set("batch", id); else current.delete("batch"); return current; }, { replace });
  const batchPage = Math.max(1, Number(params.get("page")) || 1);
  const setBatchPage = (page: number, replace = false) => setParams(current => { if (page > 1) current.set("page", String(page)); else current.delete("page"); return current; }, { replace });
  const [requestedLabelMode, setLabelMode] = useState("item");
  const assetUnitsEnabled = makerspace.enabled_modules?.includes("asset_units") ?? true;
  const containersEnabled = makerspace.enabled_modules?.includes("containers") ?? false;
  const labelMode = requestedLabelMode === "container" ? (containersEnabled ? "container" : "item")
    : assetUnitsEnabled ? requestedLabelMode : "item";
  const [container, setContainer] = useState<{ id: number; label: string; qr_code_id?: number | null } | null>(null);
  const [batchTitle, setBatchTitle] = useState("QR labels");
  const [productId, setProductId] = useState("");
  const [assetId, setAssetId] = useState("");
  const [assetCount, setAssetCount] = useState("50");
  const [assetPrefix, setAssetPrefix] = useState("");
  const generationAttempt = useRef<{ url: string; body: string; key: string } | null>(null);
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const batches = useStaffGet<ListResponse<Batch>>(["qr-batches", makerspace.id, batchPage], `/admin/makerspace/${makerspace.id}/qr-print-batches${batchPage > 1 ? `?page=${batchPage}` : ""}`);
  const products = useStaffGet<ListResponse<Product>>(["inventory", makerspace.id], `/admin/makerspace/${makerspace.id}/inventory?page_size=1000`, Boolean(batchId));
  // Opening QR labels continues the most recent batch, as before the revamp. Only once per visit, so
  // "All batches" still shows the list instead of bouncing straight back into a batch.
  const autoSelected = useRef(Boolean(batchId) || batchPage > 1);
  const latestBatchId = batches.data?.results?.[0]?.id;
  useEffect(() => {
    if (autoSelected.current || latestBatchId === undefined) return;
    autoSelected.current = true;
    if (!batchId) setBatchId(String(latestBatchId), true);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- first load only: batchId and setBatchId are read, not tracked, so choosing 'All batches' does not bounce back into a batch
  }, [latestBatchId]); // first load only: setBatchId and batchId are deliberately read, not tracked
  const activeBatchId = Number(batchId) || 0;
  const selectedProductId = Number(productId) || 0;
  const batch = useStaffGet<BatchDetail>(["qr-batch", activeBatchId], `/admin/qr-print-batches/${activeBatchId}`, Boolean(activeBatchId));

  const productOptions = useMemo(() => products.data?.results?.filter((product) => !product.is_archived) ?? [], [products.data]);
  const selectedProduct = useMemo(
    () => productOptions.find(product => product.id === selectedProductId
      && (assetUnitsEnabled || product.tracking_mode !== "individual")),
    [selectedProductId, productOptions, assetUnitsEnabled],
  );
  const selectedIsIndividual = selectedProduct?.tracking_mode === "individual";
  const assets = useStaffGet<ListResponse<AssetRow>>(
    ["inventory-assets", selectedProductId],
    // The reprint picker needs every unit, not the first 24-row page (InventoryPagination accepts page_size).
    `/admin/inventory/${selectedProductId}/assets?page_size=1000`,
    Boolean(assetUnitsEnabled && selectedIsIndividual && selectedProductId),
  );

  const refreshBatch = () => {
    queryClient.invalidateQueries({ queryKey: ["qr-batches", makerspace.id] });
    if (activeBatchId) queryClient.invalidateQueries({ queryKey: ["qr-batch", activeBatchId] });
  };
  const createBatch = useMutation({
    mutationFn: () =>
      staffRequest<Batch>(`/admin/makerspace/${makerspace.id}/qr-print-batches`, {
        method: "POST",
        body: JSON.stringify({ title: batchTitle.trim() }),
      }),
    onSuccess: (created) => {
      setBatchId(String(created.id));
      setBatchModalOpen(false);
      refreshBatch();
    },
  });
  const addItem = async (qrCodeId: number, labelText: string) => {
    await staffRequest(`/admin/qr-print-batches/${activeBatchId}/items`, {
      method: "POST",
      body: JSON.stringify({ qr_code_id: qrCodeId, label_text: labelText }),
    });
  };
  const addProduct = useMutation({
    mutationFn: async () => {
      if (!selectedProduct) throw new Error(t`Choose an inventory item.`);
      if (selectedProduct.tracking_mode === "individual") throw new Error(t`Generate unit QRs for individual inventory.`);
      const qr = await staffRequest<QrCode>("/admin/qr/tools", {
        method: "POST",
        body: JSON.stringify({ makerspace_id: makerspace.id, product_id: selectedProduct.id }),
      });
      await addItem(qr.id, selectedProduct.name);
    },
    onSuccess: refreshBatch,
  });
  // Container (box) labels join a batch by the box's active QR (persona-fx-lending F2).
  const addContainer = useMutation({
    mutationFn: async () => {
      if (!container) return;
      await addItem(container.qr_code_id ?? (await newBoxCode(makerspace.id, container.id)).id, container.label);
    },
    onSuccess: () => { invalidateQrViews(queryClient, makerspace.id); refreshBatch(); },
  });
  const reprintAsset = useMutation({
    mutationFn: async () => {
      const asset = assets.data?.results?.find((item) => item.id === Number(assetId));
      if (!asset) throw new Error(t`Choose an existing unit.`);
      const qr = await staffRequest<QrCode>(`/admin/assets/${asset.id}/qr`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      await addItem(qr.id, asset.asset_tag);
    },
    onSuccess: () => {
      invalidateInventoryViews(queryClient, makerspace.id);
      invalidateQrViews(queryClient, makerspace.id);
      queryClient.invalidateQueries({ queryKey: ["inventory-assets", selectedProductId] });
      refreshBatch();
    },
  });
  // A new code takes the revoked label's place in the batch (the server does the swap).
  const replaceLabel = useMutation({
    mutationFn: async (item: BatchItem) => {
      const qr = item.target_type === "asset"
        ? await staffRequest<QrCode>(`/admin/assets/${item.target_id}/qr`, { method: "POST", body: JSON.stringify({}) })
        : item.target_type === "box" ? await newBoxCode(makerspace.id, item.target_id)
        : await staffRequest<QrCode>("/admin/qr/tools", { method: "POST",
          body: JSON.stringify({ makerspace_id: makerspace.id, product_id: item.target_id }) });
      await addItem(qr.id, item.label_text);
    },
    onSuccess: () => {
      invalidateInventoryViews(queryClient, makerspace.id);
      invalidateQrViews(queryClient, makerspace.id);
      refreshBatch();
    },
  });
  const generateAssets = useMutation({
    mutationFn: () => {
      if (!selectedProduct) return Promise.reject(new Error(t`Choose an inventory item.`));
      const url = `/admin/products/${selectedProduct.id}/assets/generate`;
      const body = JSON.stringify({
        count: parseIntegerDraft(assetCount, 1, 200).value,
        name_prefix: assetPrefix.trim() || selectedProduct.name,
        print_batch_id: activeBatchId,
        ...(labelMode === "add-units" ? { add_units: true } : {}),
      });
      let attempt = generationAttempt.current;
      if (attempt?.url !== url || attempt.body !== body) {
        attempt = { url, body, key: crypto.randomUUID() };
        generationAttempt.current = attempt;
      }
      return staffRequest(url, {
        method: "POST",
        body,
        headers: { "Idempotency-Key": attempt.key },
      });
    },
    onSuccess: () => {
      generationAttempt.current = null;
      invalidateInventoryViews(queryClient, makerspace.id);
      invalidateQrViews(queryClient, makerspace.id);
      queryClient.invalidateQueries({ queryKey: ["inventory-assets", selectedProductId] });
      refreshBatch();
    },
  });
  const downloadZip = useMutation({
    mutationFn: () =>
      downloadStaffFile(
        `/admin/qr-print-batches/${activeBatchId}/download`,
        `qr-batch-${activeBatchId}.zip`,
      ),
  });
  const hasBatch = Boolean(activeBatchId);
  const batchItems = batch.data?.items ?? [];
  const printableCount = batchItems.filter(item => item.qr_code).length;
  const count = parseIntegerDraft(assetCount, 1, 200).value;
  const assetOptions = assets.data?.results?.filter((asset) => asset.status !== "retired") ?? [];
  const canGenerateAssets = hasBatch && Boolean(selectedProduct) && selectedIsIndividual && count !== null;
  const canReprintAsset = hasBatch && selectedIsIndividual && Boolean(assetId);
  const canAddItemQr = hasBatch && Boolean(selectedProduct) && !selectedIsIndividual;
  const selectProduct = (nextId: string) => {
    setProductId(nextId);
    setAssetId("");
    const product = productOptions.find((item) => item.id === Number(nextId));
    setAssetPrefix(product?.name ?? "");
  };

  return {
    batchId, setBatchId, batchModalOpen, setBatchModalOpen, batchTitle,
    setBatchTitle, batches, batchPage, setBatchPage, createBatch, batch, batchItems, printableCount, replaceLabel,
    downloadZip, labelMode, setLabelMode, productId, setProductId, selectProduct,
    productOptions, hasBatch, products, selectedProduct, selectedIsIndividual,
    assetUnitsEnabled, assetCount, setAssetCount, assetPrefix, setAssetPrefix,
    canGenerateAssets, generateAssets, assetId, setAssetId, assets,
    assetOptions, canReprintAsset, reprintAsset, canAddItemQr, addProduct,
    containersEnabled, container, setContainer, addContainer,
  };
}
