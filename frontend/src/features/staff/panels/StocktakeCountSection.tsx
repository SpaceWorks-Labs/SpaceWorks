import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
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
import { formatDate } from "../../../lib/format";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { afterRecord, changeMode, chooseProduct, chooseUnit, EMPTY_COUNT, type CountForm } from "./stocktakeCountForm";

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
type StocktakeDetail = StocktakeRow & { blind?: boolean; lines: StocktakeLine[];
  /** Once applied: the lines that changed no stock although they should have. */
  not_applied_lines?: number[];
  /** Those of them whose item a newer applied count has settled, with the day of that count. */
  counted_again?: { line_id: number; counted_at: string }[] };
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
  /** The unit's recorded status; the server leaves it out of a blind count. */
  status?: string;
};

const CONDITIONS = ["available", "damaged", "lost", "unknown"];

// The count step is what moves a stocktake forward and produces the variance the Apply
// step adjusts on - without it a stocktake has zero lines and Apply is a no-op. Records
// a counted quantity per product, then shows expected/counted/variance from the detail.
export function CountSection({ makerspace, stocktakeId, readOnly = false }: { makerspace: Makerspace; stocktakeId: number; readOnly?: boolean }) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<CountForm>(EMPTY_COUNT);
  const countErrorId = useId();
  const { mode, productId, assetId, containerId, counted, present, condition, notes } = form;
  const change = (values: Partial<CountForm>) => setForm(current => ({ ...current, ...values }));
  // UX-B: a scan note carries its tone (no English-prefix test), and a wedge scanner cannot overlap resolves.
  const [scanNote, setScanNote] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [scanning, setScanning] = useState(false);
  const [focusRequest, setFocusRequest] = useState(0);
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

  const scanned = mode === "asset" && Boolean(assetId) && form.scannedAsset === assetId;
  const needsCondition = mode === "asset" && Boolean(assetId) && present && !condition;

  const record = useMutation({
    mutationFn: (sent: CountForm) => {
      const unit = sent.mode === "asset";
      const payload = {
        ...(unit ? { asset_id: Number(sent.assetId) } : { product_id: Number(sent.productId) }),
        ...(sent.containerId ? { container_id: Number(sent.containerId) } : {}),
        counted_quantity: unit ? Number(sent.present) : parseIntegerDraft(sent.counted, 0).value,
        ...(unit && sent.scannedAsset === sent.assetId ? { scanned: true } : {}),
        ...(sent.condition ? { condition: sent.condition } : {}),
        notes: sent.notes,
      };
      return staffRequest(`/admin/stocktakes/${stocktakeId}/count-lines`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    // Cleared first, so the same item with the same count is announced again.
    onMutate: () => setScanNote(null),
    onSuccess: (_line, sent) => {
      setForm(current => afterRecord(current, sent));
      const name = sent.mode === "asset" ? assetName(Number(sent.assetId)) : productName(Number(sent.productId));
      setScanNote({ tone: "ok", text: sent.mode === "product" ? t`Recorded: ${ph({ name })}, ${ph({ count: parseIntegerDraft(sent.counted, 0).value ?? 0 })}`
        : sent.present ? t`Recorded: ${ph({ name })}, here` : t`Recorded: ${ph({ name })}, missing` });
      // Record count is disabled now, so the keyboard goes back to the scan field, unless the person is already in another field.
      if (!document.activeElement?.matches("input, select, textarea")) setFocusRequest(current => current + 1);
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
    // Cleared first, so scanning the same item again is announced again (aud-a11y-r2 F11).
    setScanNote(null);
    setScanning(true);
    try {
      const result = await staffRequest<StocktakeScanResult>(`/admin/stocktakes/${stocktakeId}/resolve-scan`, {
        method: "POST",
        body: JSON.stringify({ payload }),
      });
      if (result.type === "asset" && result.asset_id && result.product_id) {
        const [product, unit] = [String(result.product_id), String(result.asset_id)];
        setForm(current => chooseUnit(current, product, unit, result.status ?? "", true));
      } else if (result.type === "product" && result.product_id) {
        const product = String(result.product_id);
        setForm(current => chooseProduct(current, product, true));
      } else if (result.type === "box" && result.container_id) {
        change({ containerId: String(result.container_id) });
      }
      if (result.type === "asset" && result.asset_id && result.asset_tag) setKnownTags(current => ({ ...current, [result.asset_id!]: result.asset_tag! }));
      setScanNote({ tone: "ok", text: t`Scanned ${ph({ assetTag: result.asset_tag || result.name || result.label || payload })}` });
    } catch (error) {
      setScanNote({ tone: "error", text: error instanceof Error ? error.message : t`Unable to resolve scanned QR` });
    } finally { scanInFlight.current = false; setScanning(false); }
  };
  const conditionHint = needsCondition ? t`Choose the condition you see. Only then can this unit be recorded.`
    : mode === "asset" && assetId && present && form.recorded === "damaged" ? t`Damaged in the records. Change this only if it works again.` : "";
  const recordError = inventoryRefusalText(record.error);
  const lines = detail.data?.lines ?? [];
  const notApplied = detail.data?.not_applied_lines ?? [];
  const countedAgain = new Map((detail.data?.counted_again ?? []).map(row => [row.line_id, formatDate(row.counted_at, { dateStyle: "medium", timeZone: makerspace.timezone })]));
  const editable = !readOnly && ["draft", "counting"].includes(detail.data?.status ?? "");
  // r4 F2 (decision 2326): an emptied or unreadable count is refused at the box, never recorded as 0 units.
  const countProblem = mode === "product" && productId ? parseIntegerDraft(counted, 0).error : null;
  const canSave = editable && (mode === "asset" ? Boolean(assetId) && !needsCondition : Boolean(productId) && !countProblem);

  return (
    <div className="mt-3 rounded-md border border-line bg-bg p-3">
      {detail.isLoading ? <LogoLoader size={48} className="min-h-32 py-3" /> : detail.error ? <ErrorBlock error={detail.error} resource={t`the count`} onRetry={isRetryable(detail.error) ? () => { void detail.refetch(); } : undefined} /> : null}
      {editable && makerspace.enabled_features?.includes("machines.integrations") ? <StocktakeShelfGuide makerspaceId={makerspace.id} products={products.data?.results ?? []} counted={new Set(lines.map(line => line.product).filter((id): id is number => id !== null))} /> : null}
      {editable ? <ScanWorkbench searchLabel={t`QR payload`} findPending={scanning} focusRequest={focusRequest} onFind={handleScan} onScan={handleScan}
        controls={<div className="@container grid gap-3">
      {/* Sized by the workbench column, not the viewport: beside the camera at xl the column is half width. */}
      <div className="grid gap-3 @lg:grid-cols-2 @4xl:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)_12rem_9rem] @lg:items-end">
        <label className="eyebrow grid gap-1">
          <span>{t`Count type`}</span>
          <select className="desk-input" value={mode} onChange={(event) => { const next = event.target.value as CountForm["mode"]; setForm(current => changeMode(current, next)); }}>
            <option value="product">{t`Product`}</option>
            <option value="asset">{t`Asset`}</option>
          </select>
        </label>
        <LocalSearchPicker label={mode === "asset" ? t`Product for asset` : t`Product`} placeholder={t`Type a product name`}
          items={(products.data?.results ?? []).map(product => ({ id: product.id, label: product.name, detail: product.storage_location }))}
          value={productId} disabled={products.isLoading} onChange={id => setForm(current => chooseProduct(current, id))} />
        {mode === "asset" ? (
          <label className="eyebrow grid gap-1">
            <span>{t`Asset`}</span>
            <select className="desk-input" value={assetId} disabled={!productId || assets.isLoading} onChange={(event) => {
              const unit = event.target.value;
              const status = detail.data?.blind ? "" : assets.data?.results.find(asset => String(asset.id) === unit)?.status ?? "";
              setForm(current => chooseUnit(current, current.productId, unit, status));
            }}>
              <option value="">{t`Select asset`}</option>
              {assets.data?.results.map((asset) => <option key={asset.id} value={asset.id}>{asset.asset_tag}{detail.data?.blind ? "" : ` (${assetStatusLabel(asset.status)})`}</option>)}
            </select>
          </label>
        ) : (
          <label className="eyebrow grid gap-1">
            <span>{t`Line container`}</span>
            <select className="desk-input" value={containerId} onChange={(event) => change({ containerId: event.target.value })}>
              <option value="">{t`No container`}</option>
              {containers.data?.results.map((container) => <option key={container.id} value={container.id}>{container.label}</option>)}
            </select>
          </label>
        )}
        <div className="grid gap-1"><label className="eyebrow grid gap-1">
          <span>{t`Counted`}</span>
          {mode === "asset" ? <select className="desk-input" value={present ? "here" : "missing"} disabled={scanned} onChange={event => change({ present: event.target.value === "here" })}>
            <option value="here">{t`Here`}</option>
            <option value="missing">{t`Missing`}</option>
          </select> : <QuantityStepper label={t`counted`} value={counted} aria-invalid={countProblem ? true : undefined}
            aria-describedby={countProblem ? countErrorId : undefined} onValueChange={value => change({ counted: value })} />}
        </label>
        {countProblem ? <span id={countErrorId} className="text-xs text-danger">{countProblem}</span> : null}</div>
        <label className="eyebrow grid gap-1">
          <span>{t`Condition`}</span>
          <select className="desk-input" value={condition} aria-describedby={conditionHint ? "count-condition-hint" : undefined} onChange={(event) => change({ condition: event.target.value })}>
            {condition ? null : <option value="">{t`Choose a condition`}</option>}
            {CONDITIONS.filter(value => !(scanned && value === "lost")).map((value) => <option key={value} value={value}>{stocktakeConditionLabel(value)}</option>)}
          </select>
        </label>
      </div>
      {conditionHint ? <p id="count-condition-hint" className="text-sm text-muted">{conditionHint}</p> : null}
      {mode === "asset" ? (
        <label className="eyebrow mt-2 grid gap-1">
          <span>{t`Line container`}</span>
          <select className="desk-input" value={containerId} onChange={(event) => change({ containerId: event.target.value })}>
            <option value="">{t`No container`}</option>
            {containers.data?.results.map((container) => <option key={container.id} value={container.id}>{container.label}</option>)}
          </select>
        </label>
      ) : null}
      <label className="eyebrow mt-2 grid gap-1">
        <span>{t`Line notes`}</span>
        <input className="desk-input" value={notes} onChange={(event) => change({ notes: event.target.value })} />
      </label>
      <div className="desk-actions mt-2 flex flex-wrap gap-2">
        <button className="desk-button-primary w-full @md:w-auto" disabled={!canSave || record.isPending || readOnly} onClick={() => record.mutate(form)}>{record.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record count`}</button>
      </div>
        </div>} /> : null}
      {scanNote?.tone === "ok" ? <LiveStatus className="mt-2 text-sm text-muted">{scanNote.text}</LiveStatus> : null}
      {scanNote?.tone === "error" ? <div className="mt-2"><ErrorText message={scanNote.text} /></div> : null}
      {recordError ? <div className="mt-2"><ErrorText message={recordError} /></div> : null}
      {remove.error ? <div className="mt-2"><ErrorText message={inventoryRefusalText(remove.error)} /></div> : null}
      {detail.error ? null : <><StatRow stats={[{ label: t`Lines counted`, value: lines.length }, ...(!detail.data?.blind ? [{ label: t`Variances`, value: lines.filter(line => line.variance_quantity != null && line.variance_quantity !== 0).length }] : [])]} />
      <h2 className="title-section mt-6">{t`Counted so far`}</h2>
      {notApplied.some(id => !countedAgain.has(id)) ? <p className="mt-2 text-sm text-muted">{t`Some lines were not applied, so this count did not change their stock. Count the marked items again in a new count.`}</p> : null}
      {lines.length ? <DataTable<StocktakeLine> data={lines} getRowId={line => line.id} columns={[
        { key: "item", header: t`Item`, render: line => <span className="flex flex-wrap items-center gap-2">{line.asset ? assetName(line.asset) : productName(line.product)}
          {!notApplied.includes(line.id) ? null : countedAgain.has(line.id)
            ? <StatusPill tone="neutral" label={t`Not applied. Counted again on ${ph({ date: countedAgain.get(line.id) ?? "" })}`} />
            : <StatusPill tone="warn" label={t`Not applied, count again`} />}</span> },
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

