import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { stocktakeConditionLabel } from "../lifecycleLabels";
import { DataTable, EmptyState, ErrorBlock, ErrorText, ScanWorkbench, StatRow, StatusPill } from "../../../components/ui";
import { assetStatusLabel } from "./InventoryPanelShared";
import { inventoryRefusalText } from "./inventoryRefusals";
import { type Makerspace, useStaffGet } from "./shared";
import { QuantityStepper } from "../QuantityStepper";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { StocktakeShelfGuide } from "../shelf/StocktakeShelfGuide";
import { isRetryable } from "../../../lib/api/errors";
import { LocalSearchPicker } from "./LocalSearchPicker";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type StocktakeRow = { id: number; status: string; notes: string; container: number | null };
type StocktakeLine = {
  id: number;
  product: number | null;
  asset: number | null;
  expected_quantity: number | null;
  counted_quantity: number;
  variance_quantity: number | null;
  condition: string;
  container: number | null;
  notes: string;
};
type StocktakeDetail = StocktakeRow & { blind?: boolean; lines: StocktakeLine[] };
type ProductOption = { id: number; name: string; tracking_mode: string; storage_location?: string };
type ContainerOption = { id: number; label: string; location?: string };
type AssetOption = { id: number; asset_tag: string; serial_number: string; status: string };
type StocktakeScanResult = {
  type: "box" | "asset" | "product";
  container_id?: number;
  asset_id?: number;
  product_id?: number;
  label?: string;
  asset_tag?: string;
  name?: string;
};

const CONDITIONS = ["available", "damaged", "lost", "unknown"];

// The count step is what moves a stocktake forward and produces the variance the Apply
// step adjusts on - without it a stocktake has zero lines and Apply is a no-op. Records
// a counted quantity per product, then shows expected/counted/variance from the detail.
export function CountSection({ makerspace, stocktakeId, readOnly = false }: { makerspace: Makerspace; stocktakeId: number; readOnly?: boolean }) {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"product" | "asset">("product");
  const [productId, setProductId] = useState("");
  const [assetId, setAssetId] = useState("");
  const [containerId, setContainerId] = useState("");
  const [counted, setCounted] = useState("0");
  // screens-02a F1: a unit is either here or missing. The unit that was scanned is in the counter's hand, so it is here.
  const [present, setPresent] = useState(true);
  const [scannedAsset, setScannedAsset] = useState("");
  const [condition, setCondition] = useState("available");
  const [notes, setNotes] = useState("");
  // UX-B: a scan note carries its tone (no English-prefix test), and a wedge scanner cannot overlap resolves.
  const [scanNote, setScanNote] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [scanning, setScanning] = useState(false);
  const scanInFlight = useRef(false);
  // Asset tags seen while counting, so a recorded line keeps its tag after the product picker resets.
  const [knownTags, setKnownTags] = useState<Record<number, string>>({});
  const detail = useStaffGet<StocktakeDetail>(["stocktake-detail", stocktakeId], `/admin/stocktakes/${stocktakeId}`);
  const products = useStaffGet<{ results: ProductOption[] }>(["inventory-all", makerspace.id], `/admin/makerspace/${makerspace.id}/inventory?page_size=1000`);
  const containers = useStaffGet<{ results: ContainerOption[] }>(["stocktake-containers", makerspace.id], `/admin/makerspace/${makerspace.id}/containers?page_size=1000`);
  const assets = useStaffGet<{ results: AssetOption[] }>(["stocktake-assets", productId], productId ? `/admin/inventory/${productId}/assets?page_size=1000` : "", Boolean(productId));
  const productName = (id: number | null) => products.data?.results.find((product) => product.id === id)?.name ?? (id ? `#${id}` : "-");
  useEffect(() => {
    const rows = assets.data?.results;
    // Returning the same object when nothing is new lets React bail out (no render loop on a fresh-but-equal list).
    if (rows?.length) setKnownTags(current => rows.every(asset => current[asset.id] === asset.asset_tag) ? current : { ...current, ...Object.fromEntries(rows.map(asset => [asset.id, asset.asset_tag])) });
  }, [assets.data]);
  const assetName = (id: number | null) => (id ? knownTags[id] : undefined) ?? (id ? t`Unit #${id}` : "-");
  const containerName = (id: number | null) => containers.data?.results.find((container) => container.id === id)?.label ?? (id ? t`Container #${ph({ id })}` : "-");

  const scanned = mode === "asset" && Boolean(assetId) && scannedAsset === assetId;
  const pickAsset = (id: string, byScan = false) => { setAssetId(id); setPresent(true); setScannedAsset(byScan ? id : ""); };

  const record = useMutation({
    mutationFn: () => {
      const payload = {
        ...(mode === "asset" ? { asset_id: Number(assetId) } : { product_id: Number(productId) }),
        ...(containerId ? { container_id: Number(containerId) } : {}),
        counted_quantity: mode === "asset" ? Number(present) : Number(counted) || 0,
        ...(scanned ? { scanned: true } : {}),
        condition,
        notes,
      };
      return staffRequest(`/admin/stocktakes/${stocktakeId}/count-lines`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: () => {
      setProductId("");
      pickAsset("");
      setContainerId("");
      setCounted("0");
      setCondition("available");
      setNotes("");
      queryClient.invalidateQueries({ queryKey: ["stocktake-detail", stocktakeId] });
      queryClient.invalidateQueries({ queryKey: ["stocktakes", makerspace.id] });
    },
  });
  // persona-fx-lending F11: a wrong line can be removed until the count is completed.
  const remove = useMutation({
    mutationFn: (lineId: number) => staffRequest(`/admin/stocktakes/${stocktakeId}/count-lines/${lineId}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["stocktake-detail", stocktakeId] });
      queryClient.invalidateQueries({ queryKey: ["stocktakes", makerspace.id] });
    },
  });
  const handleScan = async (payload: string) => {
    if (scanInFlight.current) return;
    scanInFlight.current = true;
    setScanning(true);
    try {
      const result = await staffRequest<StocktakeScanResult>(`/admin/stocktakes/${stocktakeId}/resolve-scan`, {
        method: "POST",
        body: JSON.stringify({ payload }),
      });
      if (result.type === "asset" && result.asset_id && result.product_id) {
        setMode("asset");
        setProductId(String(result.product_id));
        pickAsset(String(result.asset_id), true);
        setCondition(current => current === "lost" ? "available" : current);
      } else if (result.type === "product" && result.product_id) {
        setMode("product");
        setProductId(String(result.product_id));
        pickAsset("");
        setCounted(current => current === "0" ? "1" : current);
      } else if (result.type === "box" && result.container_id) {
        setContainerId(String(result.container_id));
      }
      if (result.type === "asset" && result.asset_id && result.asset_tag) setKnownTags(current => ({ ...current, [result.asset_id!]: result.asset_tag! }));
      setScanNote({ tone: "ok", text: t`Scanned ${ph({ assetTag: result.asset_tag || result.name || result.label || payload })}` });
    } catch (error) {
      setScanNote({ tone: "error", text: error instanceof Error ? error.message : t`Unable to resolve scanned QR` });
    } finally { scanInFlight.current = false; setScanning(false); }
  };
  const recordError = inventoryRefusalText(record.error);
  const lines = detail.data?.lines ?? [];
  const editable = !readOnly && ["draft", "counting"].includes(detail.data?.status ?? "");
  const canSave = editable && (mode === "asset" ? Boolean(assetId) : Boolean(productId));

  return (
    <div className="mt-3 rounded-md border border-line bg-bg p-3">
      {detail.isLoading ? <LogoLoader size={48} className="min-h-32 py-3" /> : detail.error ? <ErrorBlock error={detail.error} resource={t`the count`} onRetry={isRetryable(detail.error) ? () => { void detail.refetch(); } : undefined} /> : null}
      {editable && makerspace.enabled_features?.includes("machines.integrations") ? <StocktakeShelfGuide makerspaceId={makerspace.id} products={products.data?.results ?? []} counted={new Set(lines.map(line => line.product).filter((id): id is number => id !== null))} /> : null}
      {editable ? <ScanWorkbench searchLabel={t`QR payload`} findPending={scanning} onFind={handleScan} onScan={handleScan}
        controls={<div className="@container grid gap-3">
      {/* Sized by the workbench column, not the viewport: beside the camera at xl the column is half width. */}
      <div className="grid gap-3 @lg:grid-cols-2 @4xl:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)_12rem_9rem] @lg:items-end">
        <label className="eyebrow grid gap-1">
          <span>{t`Count type`}</span>
          <select className="desk-input" value={mode} onChange={(event) => { setMode(event.target.value as "product" | "asset"); pickAsset(""); }}>
            <option value="product">{t`Product`}</option>
            <option value="asset">{t`Asset`}</option>
          </select>
        </label>
        <LocalSearchPicker label={mode === "asset" ? t`Product for asset` : t`Product`} placeholder={t`Type a product name`}
          items={(products.data?.results ?? []).map(product => ({ id: product.id, label: product.name, detail: product.storage_location }))}
          value={productId} disabled={products.isLoading} onChange={id => { setProductId(id); pickAsset(""); }} />
        {mode === "asset" ? (
          <label className="eyebrow grid gap-1">
            <span>{t`Asset`}</span>
            <select className="desk-input" value={assetId} disabled={!productId || assets.isLoading} onChange={(event) => pickAsset(event.target.value)}>
              <option value="">{t`Select asset`}</option>
              {assets.data?.results.map((asset) => <option key={asset.id} value={asset.id}>{asset.asset_tag}{detail.data?.blind ? "" : ` (${assetStatusLabel(asset.status)})`}</option>)}
            </select>
          </label>
        ) : (
          <label className="eyebrow grid gap-1">
            <span>{t`Line container`}</span>
            <select className="desk-input" value={containerId} onChange={(event) => setContainerId(event.target.value)}>
              <option value="">{t`No container`}</option>
              {containers.data?.results.map((container) => <option key={container.id} value={container.id}>{container.label}</option>)}
            </select>
          </label>
        )}
        <label className="eyebrow grid gap-1">
          <span>{t`Counted`}</span>
          {mode === "asset" ? <select className="desk-input" value={present ? "here" : "missing"} disabled={scanned} onChange={event => setPresent(event.target.value === "here")}>
            <option value="here">{t`Here`}</option>
            <option value="missing">{t`Missing`}</option>
          </select> : <QuantityStepper label={t`counted`} value={counted} onValueChange={setCounted} />}
        </label>
        <label className="eyebrow grid gap-1">
          <span>{t`Condition`}</span>
          <select className="desk-input" value={condition} onChange={(event) => setCondition(event.target.value)}>
            {CONDITIONS.filter(value => !(scanned && value === "lost")).map((value) => <option key={value} value={value}>{stocktakeConditionLabel(value)}</option>)}
          </select>
        </label>
      </div>
      {mode === "asset" ? (
        <label className="eyebrow mt-2 grid gap-1">
          <span>{t`Line container`}</span>
          <select className="desk-input" value={containerId} onChange={(event) => setContainerId(event.target.value)}>
            <option value="">{t`No container`}</option>
            {containers.data?.results.map((container) => <option key={container.id} value={container.id}>{container.label}</option>)}
          </select>
        </label>
      ) : null}
      <label className="eyebrow mt-2 grid gap-1">
        <span>{t`Line notes`}</span>
        <input className="desk-input" value={notes} onChange={(event) => setNotes(event.target.value)} />
      </label>
      <div className="desk-actions mt-2 flex flex-wrap gap-2">
        <button className="desk-button-primary w-full @md:w-auto" disabled={!canSave || record.isPending || readOnly} onClick={() => record.mutate()}>{record.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record count`}</button>
      </div>
        </div>} /> : null}
      {scanNote?.tone === "ok" ? <LiveStatus className="mt-2 text-sm text-muted">{scanNote.text}</LiveStatus> : null}
      {scanNote?.tone === "error" ? <div className="mt-2"><ErrorText message={scanNote.text} /></div> : null}
      {recordError ? <div className="mt-2"><ErrorText message={recordError} /></div> : null}
      {remove.error ? <div className="mt-2"><ErrorText message={inventoryRefusalText(remove.error)} /></div> : null}
      {detail.error ? null : <><StatRow stats={[{ label: t`Lines counted`, value: lines.length }, ...(!detail.data?.blind ? [{ label: t`Variances`, value: lines.filter(line => line.variance_quantity != null && line.variance_quantity !== 0).length }] : [])]} />
      <h2 className="title-section mt-6">{t`Counted so far`}</h2>
      {lines.length ? <DataTable<StocktakeLine> data={lines} getRowId={line => line.id} columns={[
        { key: "item", header: t`Item`, render: line => line.asset ? assetName(line.asset) : productName(line.product) },
        { key: "container", header: t`Container`, render: line => containerName(line.container) },
        { key: "expected_quantity", header: t`Expected`, render: line => line.expected_quantity ?? t`Hidden` },
        { key: "counted_quantity", header: t`Counted` },
        { key: "variance_quantity", header: t`Variance`, render: line => <StatusPill label={line.variance_quantity === null ? t`Hidden` : String(line.variance_quantity)} tone={line.variance_quantity ? "warn" : "neutral"} /> },
        { key: "condition", header: t`Condition`, render: line => <StatusPill label={stocktakeConditionLabel(line.condition)} /> },
        { key: "notes", header: t`Notes` },
        ...(editable ? [{ key: "remove", header: t`Remove`, render: (line: StocktakeLine) => <button type="button" className="desk-button-ghost"
          aria-label={t`Remove ${ph({ asset: line.asset ? assetName(line.asset) : productName(line.product) })}`} disabled={remove.isPending} onClick={() => remove.mutate(line.id)}>{t`Remove`}</button> }] : []),
      ]} /> : <EmptyState message={t`No counts recorded yet. Scan or pick an item to start.`} />}</>}

    </div>
  );
}

