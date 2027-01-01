import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { FlowLayout } from "../../components/layouts";
import QrScanner from "../../components/ui/QrScanner";
import { lostAnswerCallout, lostAnswerLeaveText } from "./handover/lostAnswer";
import { EvidenceUpload } from "./panels/EvidenceUpload";
import { QuantityStepper } from "./QuantityStepper";
import type { DirectLoan, DirectLoanReturnItem } from "./DirectLoanList";
import { KitChecklistCapture, useKitChecklist, type KitCount } from "../inventory/KitChecklist";
import { typedNumberOrNaN } from "../../lib/typedNumber";

type AssetOutcome = "returned" | "damaged" | "missing";
type PendingOutcome = AssetOutcome | "pending";
const OUTCOME_LABELS = (): Record<AssetOutcome, string> => ({ returned: t`Returned`, damaged: t`Damaged`, missing: t`Missing` });

function disposition(outcome: PendingOutcome = "returned", allowPartial: boolean): PendingOutcome {
  return !allowPartial && outcome === "pending" ? "returned" : outcome;
}
type QuantityResolution = { item_id: number; returned: number; damaged: number; missing: number };
type AssetResolution = QuantityResolution & { assets: { asset_id: number; outcome: AssetOutcome }[] };
export type DirectLoanResolution = QuantityResolution | AssetResolution;

type DirectLoanReturnModalProps = {
  loan: DirectLoan | null;
  makerspaceId: number;
  evidenceId: number | null;
  notes: string;
  qrPayload: string;
  pending: boolean;
  error: string;
  /** The answer to the last try was lost: checks what was recorded. */
  onCheckLost?: () => void;
  onEvidenceUploaded: (evidenceId: number | null) => void;
  onNotesChange: (notes: string) => void;
  onQrPayloadChange: (payload: string, source: "manual" | "camera") => void;
  onCancel: () => void;
  onSubmit: (resolutions: DirectLoanResolution[], kitChecklist?: KitCount[], allowPartial?: boolean) => void;
};

// Quantity buckets per item (non-individual): default everything to "returned".
type QtyState = Record<number, { returned: number; damaged: number; missing: number }>;
// Per-asset outcome for individual-tracked items.
type AssetState = Record<number, Record<number, PendingOutcome>>;

export function DirectLoanReturnModal({
  loan,
  makerspaceId,
  evidenceId,
  notes,
  qrPayload,
  pending,
  error,
  onCheckLost,
  onEvidenceUploaded,
  onNotesChange,
  onQrPayloadChange,
  onCancel,
  onSubmit,
}: DirectLoanReturnModalProps) {
  const [step, setStep] = useState(0);
  const [showScanner, setShowScanner] = useState(false);
  const [qtyState, setQtyState] = useState<QtyState>({});
  const [assetState, setAssetState] = useState<AssetState>({});
  const returnItems: DirectLoanReturnItem[] = loan?.return_items ?? [];
  const [allowPartial, setAllowPartial] = useState(false);

  useEffect(() => {
    setStep(0);
    setAllowPartial(false);
    if (!loan) return;
    const items = loan.return_items ?? [];
    // Default a clean return: quantity items pre-fill returned = remaining; individual
    // items default every still-issued asset to "returned". Staff reclassify as needed.
    setQtyState(
      Object.fromEntries(
        items
          .filter((item) => item.tracking_mode !== "individual")
          .map((item) => [item.item_id, { returned: item.remaining_quantity, damaged: 0, missing: 0 }]),
      ),
    );
    setAssetState(
      Object.fromEntries(
        items
          .filter((item) => item.tracking_mode === "individual")
          .map((item) => [
            item.item_id,
            Object.fromEntries(item.assets.map((asset) => [asset.asset_id, "returned" as AssetOutcome])),
          ]),
      ),
    );
    // Once per opened loan: a reload of its numbers keeps what was typed (decision 2434).
  }, [loan?.id]);

  const scanRequired = Boolean(loan?.return_scan_required);
  const buildResolutions = (): DirectLoanResolution[] =>
    returnItems.map((item) => {
      if (item.tracking_mode === "individual") {
        const outcomes = assetState[item.item_id] ?? {};
        const assets = item.assets.flatMap(({ asset_id }) => {
          const outcome = disposition(outcomes[asset_id], allowPartial);
          return outcome === "pending" ? [] : [{ asset_id, outcome }];
        });
        return {
          item_id: item.item_id,
          returned: assets.filter((a) => a.outcome === "returned").length,
          damaged: assets.filter((a) => a.outcome === "damaged").length,
          missing: assets.filter((a) => a.outcome === "missing").length,
          assets,
        };
      }
      const buckets = qtyState[item.item_id] ?? { returned: item.remaining_quantity, damaged: 0, missing: 0 };
      return { item_id: item.item_id, ...buckets };
    });

  const resolutions = buildResolutions();
  const itemsValid = returnItems.every((item, index) => {
    const { returned, damaged, missing } = resolutions[index];
    const total = returned + damaged + missing;
    return [returned, damaged, missing].every(value => Number.isInteger(value) && value >= 0)
      && (allowPartial ? total <= item.remaining_quantity : total === item.remaining_quantity);
  });
  const submitted = resolutions.filter(row => row.returned + row.damaged + row.missing > 0);
  const canResolve = itemsValid && (!returnItems.length || submitted.length > 0);
  const kits = useKitChecklist(`/admin/makerspace/${makerspaceId}/kit-checklist-preview`,
    { loan_id: loan?.id, phase: "return", resolutions: submitted }, Boolean(loan?.has_kit_checklist && canResolve));
  const canSubmit =
    evidenceId !== null &&
    notes.trim().length > 0 &&
    (!scanRequired || qrPayload.trim().length > 0) &&
    canResolve &&
    kits.ready &&
    !pending;

  // screens-01a F22: a blocked button says what is missing.
  const blocked = pending ? undefined : !canResolve ? t`Account for every item first.` : !kits.ready ? t`Finish the kit checklist first.`
    : step === 0 ? undefined : evidenceId === null ? t`Add the return photo first.` : scanRequired && !qrPayload.trim() ? t`Scan the tool's QR code first.`
    : step === 2 && !notes.trim() ? t`Write the return notes first.` : undefined;
  const updateQty = (itemId: number, key: "returned" | "damaged" | "missing", value: string) => {
    setQtyState((current) => ({
      ...current,
      // r4 F4 (decision 2326): an emptied count is held as NaN, which itemsValid refuses; it is never sent as 0.
      [itemId]: { ...(current[itemId] ?? { returned: 0, damaged: 0, missing: 0 }), [key]: typedNumberOrNaN(value, 0, "en-US") },
    }));
  };
  const updateAsset = (itemId: number, assetId: number, outcome: PendingOutcome) => {
    setAssetState((current) => ({ ...current, [itemId]: { ...(current[itemId] ?? {}), [assetId]: outcome } }));
  };

  return <FlowLayout presentation="dialog" open={Boolean(loan)} standalone={false}
    title={loan ? t`Return ${ph({ targetLabel: loan.target_label })}` : t`Return direct handout`}
    subject={t`Check the tools, then record the return photo and notes.`}
    state={{ status: "ready" }}
    steps={[{ key: "items", label: t`Check items` }, { key: "evidence", label: t`Photo and QR` }, { key: "notes", label: t`Return notes` }].map((item, index) => ({ ...item, state: index < step ? "done" : index === step ? "current" : "todo" }))}
    current={["items", "evidence", "notes"][step]}
    onCancel={() => { if (!pending) onCancel(); }}
    footer={{ back: step > 0 ? { label: t`Back`, disabled: pending, onClick: () => setStep(step - 1) } : undefined,
      next: step < 2 ? { label: t`Next`, disabled: pending || (step === 0 ? !canResolve || !kits.ready : evidenceId === null || (scanRequired && !qrPayload.trim())), disabledReason: blocked, onClick: () => setStep(step + 1) }
        : { label: t`Submit return`, disabled: !canSubmit && !onCheckLost, disabledReason: blocked, pending, pendingLabel: t`Returning…`, onClick: () => { if (onCheckLost) onCheckLost(); else if (canSubmit) { if (allowPartial) onSubmit(submitted, kits.counts, true); else onSubmit(submitted, kits.counts); } } } }}
    leaveGuard={onCheckLost ? lostAnswerLeaveText() : evidenceId !== null ? t`Leave handover? Your uploaded photo will stay unattached until you confirm a handover.` : undefined}
    error={onCheckLost ? lostAnswerCallout(onCheckLost) : error ? { size: "inline", tone: "danger", lead: error } : undefined}
    work={<fieldset className="@container grid min-w-0 gap-4" disabled={Boolean(onCheckLost)}>
      <div hidden={step !== 1}>
        <div className="grid gap-1 text-sm">

          <span className="font-medium text-ink">{t`Return photo`}</span>
          <EvidenceUpload
            makerspaceId={makerspaceId}
            evidenceType="return"
            disabled={pending}
            onUploaded={onEvidenceUploaded}
          />
        </div>
      </div>
      <div hidden={step !== 0}>
        {returnItems.reduce((total, item) => total + item.remaining_quantity, 0) > 1 ? <label className="flex items-center gap-2">
          <input type="checkbox" checked={allowPartial} disabled={pending} onChange={event => setAllowPartial(event.target.checked)} />
          {t`Return only some items`}
        </label> : null}
        <KitChecklistCapture checklist={kits} />
        {returnItems.length ? (
          <div className="grid gap-2">
            <p className="text-sm font-medium text-ink">{t`Return outcomes`}</p>
            {returnItems.map((item) =>
              item.tracking_mode === "individual" ? (
                <div key={item.item_id} className="rounded-md border border-line p-2">
                  <p className="text-sm font-medium text-ink">{item.product_name}</p>
                  <div className="mt-2 grid gap-2">
                    {item.assets.map((asset) => (
                      <label
                        key={asset.asset_id}
                        className="grid min-w-0 gap-1 text-xs text-muted @md:grid-cols-[minmax(0,1fr)_auto] @md:items-center"
                      >
                        <span className="font-medium text-ink [overflow-wrap:anywhere]">{asset.asset_tag}</span>
                        <select
                          className="desk-input"
                          value={disposition(assetState[item.item_id]?.[asset.asset_id], allowPartial)}
                          disabled={pending}
                          onChange={(event) => updateAsset(item.item_id, asset.asset_id, event.target.value as PendingOutcome)}
                        >
                          <option value="returned">{t`Returned`}</option>
                          <option value="damaged">{t`Damaged`}</option>
                          <option value="missing">{t`Missing`}</option>
                          {allowPartial ? <option value="pending">{t`Not returned now`}</option> : null}
                        </select>
                      </label>
                    ))}
                  </div>
                </div>
              ) : (
                <div key={item.item_id} className="rounded-md border border-line p-2">
                  <p className="text-sm font-medium text-ink">
                    {item.product_name} <span className="text-xs text-muted">{t`(${ph({ count: item.remaining_quantity })} out)`}</span>
                  </p>
                  <div className="mt-2 grid gap-3 @xl:grid-cols-3">
                    {(["returned", "damaged", "missing"] as const).map((key) => (
                      <label key={key} className="grid min-w-0 gap-1 text-xs text-muted">
                        <span>{OUTCOME_LABELS()[key]}</span>
                        <QuantityStepper
                          label={OUTCOME_LABELS()[key]}
                          max={item.remaining_quantity}
                          value={((count) => Number.isNaN(count) ? "" : count)((qtyState[item.item_id] ?? { returned: 0, damaged: 0, missing: 0 })[key])}
                          disabled={pending}
                          onValueChange={(value) => updateQty(item.item_id, key, value)}
                        />
                      </label>
                    ))}
                  </div>
                </div>
              ),
            )}
            {!canResolve ? (
              <p className="text-xs text-warn-ink">{allowPartial ? t`Resolve at least one unit within the quantities still on loan.` : t`Resolve every outstanding unit before submitting.`}</p>
            ) : null}
          </div>
        ) : null}
      </div>
      <div hidden={step !== 1}>
        <label className="grid gap-1 text-sm">
          <span className="font-medium text-ink">{scanRequired ? t`Return QR scan` : t`Return QR scan (optional)`}</span>
          <div className="flex flex-col gap-2 @lg:flex-row">
            <input
              className="desk-input w-full min-w-0"
              autoComplete="off"
              aria-label={t`Return QR scan`}
              value={qrPayload}
              disabled={pending}
              onChange={(event) => onQrPayloadChange(event.target.value, "manual")}
            />
            <button className="desk-button" type="button" disabled={pending} onClick={() => setShowScanner(true)}>
              {t`Scan QR`}</button>
          </div>
        </label>
      </div>
      <div hidden={step !== 2}>
        <label className="grid gap-1 text-sm">
          <span className="font-medium text-ink">{t`Return notes`}</span>
          <textarea
            className="desk-input min-h-24 w-full resize-y"
            value={notes}
            disabled={pending}
            onChange={(event) => onNotesChange(event.target.value)}
          />
        </label>
      </div>
        {showScanner ? (
          <QrScanner
            feedback={null}
            onScan={(payload) => {
              onQrPayloadChange(payload.trim(), "camera");
              setShowScanner(false);
            }}
            onClose={() => setShowScanner(false)}
          />
        ) : null}
    </fieldset>}
  />;
}
