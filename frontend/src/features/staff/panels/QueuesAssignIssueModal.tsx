import { ph, t } from "@lingui/core/macro";
import { RequestFlowDialog } from "./RequestFlowDialog";
import { useEffect, useState } from "react";

import { IssueReadiness } from "../handover/IssueReadiness";
import { ErrorText, Field } from "../../../components/ui";
import QrScanner from "../../../components/ui/QrScanner";
import { staffRequest } from "../../../lib/api";
import { EvidenceUpload } from "./EvidenceUpload";
import { QuantityStepper } from "../QuantityStepper";
import { BoxCodeField, ShelfLine, submitForm } from "./QueuesModalShared";
import type { AssignIssueValues, FormModalProps, IssueReject } from "./QueuesModalTypes";
import { ShowOnShelf } from "../shelf/ShowOnShelf";
import { KitChecklistCapture, useKitChecklist } from "../../inventory/KitChecklist";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { typedNumberOrNaN } from "../../../lib/typedNumber";

type UnitDisposition = "needs_fix" | "damaged";
type ScannedAsset = { payload: string; label: string; itemId: number; disposition?: UnitDisposition };
type CountedRejects = Record<number, { broken: number; disposition: "needs_fix" | "remove" }>;

export function AssignIssueModal({ row, open, pending, error, onClose, onSubmit, makerspaceId, kitEnabled = false }: FormModalProps<AssignIssueValues> & { makerspaceId: number; kitEnabled?: boolean }) {
  const [boxCode, setBoxCode] = useState("");
  const [evidenceId, setEvidenceId] = useState<number | null>(null);
  const [remark, setRemark] = useState(t`Issued from staff app.`);
  const [rejects, setRejects] = useState<CountedRejects>({});
  const [quantities, setQuantities] = useState<Record<number, number>>({});
  const [shortReason, setShortReason] = useState("");
  useUnsavedWork(open && shortReason !== "");
  const [scanned, setScanned] = useState<ScannedAsset[]>([]);
  const [showScanner, setShowScanner] = useState(false);
  const [validationError, setValidationError] = useState("");
  const items = row?.items ?? [];
  const assetRejects = scanned.filter((asset) => asset.disposition !== undefined);
  const issueScans = scanned.filter((asset) => asset.disposition === undefined);
  const rejectList: IssueReject[] = [
    ...Object.entries(rejects).filter(([, value]) => value.broken > 0).map(([itemId, value]) => ({ item_id: Number(itemId), ...value })),
    ...assetRejects.map((asset) => ({
      item_id: asset.itemId, asset_qr_payload: asset.payload, disposition: asset.disposition ?? "needs_fix",
    })),
  ];
  const issueLines = items.map((item) => {
    const rejected = item.requires_asset_qr
      ? assetRejects.filter((asset) => asset.itemId === item.id).length
      : rejects[item.id]?.broken ?? 0;
    const sound = item.accepted_quantity - rejected;
    return { item, sound, issued: Math.min(sound, quantities[item.id] ?? sound) };
  });
  const short = issueLines.some(({ sound, issued }) => issued < sound);
  const issueQuantities = Object.fromEntries(issueLines
    .filter(({ sound, issued }) => issued < sound)
    .map(({ item, issued }) => [item.id, issued]));
  const requiredScans = issueLines.reduce((sum, { item, issued }) => sum + (item.requires_asset_qr ? issued : 0), 0);
  const kits = useKitChecklist(`/admin/makerspace/${makerspaceId}/kit-checklist-preview`,
    { request_id: row?.id, phase: "issue", box_code: boxCode.trim(), rejects: rejectList, issue_quantities: issueQuantities },
    open && Boolean(row) && kitEnabled && Boolean(boxCode.trim()));

  useEffect(() => {
    if (open) {
      setBoxCode("");
      setEvidenceId(null);
      setRemark(t`Issued from staff app.`);
      setQuantities({});
      setShortReason("");
      setRejects({});
      setScanned([]);
      setShowScanner(false);
      setValidationError("");
    }
  }, [open, row]);

  const handleScan = async (payload: string) => {
    const clean = payload.trim();
    if (!clean) return;
    if (scanned.some((item) => item.payload === clean)) { setValidationError(t`This unit is already scanned.`); return; }
    try {
      const { target } = await staffRequest<{ target: { type: string; product_id?: number; asset_tag?: string } }>("/admin/qr/resolve", {
        method: "POST",
        body: JSON.stringify({ payload: clean }),
      });
      const item = items.find((line) => line.requires_asset_qr && line.accepted_quantity > 0 && line.product_id === target.product_id);
      if (target.type !== "asset" || !item) {
        setValidationError(t`Scan a unit QR for an accepted item on this request.`);
        return;
      }
      setValidationError("");
      setScanned((assets) => assets.some((asset) => asset.payload === clean)
        ? assets : [...assets, { payload: clean, label: target.asset_tag ?? clean, itemId: item.id }]);
      setShowScanner(false);
    } catch {
      setValidationError(t`Could not resolve the scanned unit QR.`);
    }
  };

  const setUnitDisposition = (payload: string, disposition?: UnitDisposition) => {
    setScanned((assets) => assets.map((asset) => asset.payload === payload ? { ...asset, disposition } : asset));
  };

  const setBroken = (itemId: number, broken: number) => setRejects((current) => ({
    ...current,
    // r4 F4 (decision 2326): an emptied box is held as NaN and refused on submit, never read as 0.
    [itemId]: { broken: Number.isNaN(broken) ? broken : Math.max(0, broken), disposition: current[itemId]?.disposition ?? "needs_fix" },
  }));
  const setDisposition = (itemId: number, disposition: "needs_fix" | "remove") => setRejects((current) => ({
    ...current,
    [itemId]: { broken: current[itemId]?.broken ?? 0, disposition },
  }));

  return (
    <RequestFlowDialog open={open} onClose={onClose} title={row ? t`Assign and issue request #${ph({ id: row.id })}` : t`Assign and issue`} formId="assign-issue-form" pending={pending} submitLabel={t`Assign + issue`}>
      <form id="assign-issue-form" className="grid gap-3" onSubmit={(event) => submitForm(event, () => submitAssign())}>
        {open && row ? <IssueReadiness requestId={row.id} /> : null}
        {row?.assigned_box_label ? <p className="text-xs text-muted">{t`Box: `}<span className="font-medium text-ink">{row.assigned_box_label}</span></p> : null}
        <BoxCodeField value={boxCode} onChange={setBoxCode} makerspaceId={makerspaceId} pending={pending} />
        <div className="grid gap-1 text-sm">
          <span className="font-medium text-ink">{t`Issue photo`}</span>
          <EvidenceUpload makerspaceId={makerspaceId} evidenceType="issue" disabled={pending} onUploaded={setEvidenceId} />
        </div>
        <label className="grid gap-1 text-sm">
          <span className="font-medium text-ink">{t`Remark`}</span>
          <textarea className="desk-input min-h-20 w-full resize-y" value={remark} disabled={pending} onChange={(event) => setRemark(event.target.value)} />
        </label>
        {items.some((item) => item.requires_asset_qr && item.accepted_quantity > 0) ? (
          <AssetScanList scanned={scanned} issuedScans={issueScans.length} requiredScans={requiredScans} pending={pending}
            onScan={() => { setValidationError(""); setShowScanner(true); }} onDisposition={setUnitDisposition}
            onRemove={(payload) => setScanned((assets) => assets.filter((asset) => asset.payload !== payload))} />
        ) : null}
        <IssueItems makerspaceId={makerspaceId} lines={issueLines} pending={pending} rejects={rejects}
          setBroken={setBroken} setDisposition={setDisposition}
          setQuantity={(id, issued) => setQuantities((current) => ({ ...current, [id]: issued }))} />
        {short ? <Field label={t`Reason for issuing fewer units`}>
          <textarea className="desk-input min-h-20 w-full resize-y" value={shortReason} maxLength={500}
            disabled={pending} onChange={(event) => setShortReason(event.target.value)} />
        </Field> : null}
        {showScanner ? <QrScanner feedback={validationError ? <p role="alert" className="text-sm text-danger">{validationError}</p> : null} onScan={handleScan} onClose={() => setShowScanner(false)} /> : null}
        <ErrorText message={validationError || error} />
        <KitChecklistCapture checklist={kits} />
      </form>
    </RequestFlowDialog>
  );

  function submitAssign() {
    if (!boxCode.trim()) return setValidationError(t`Box QR code is required.`);
    if (evidenceId === null) return setValidationError(t`Upload an issue photo before issuing.`);
    if (Object.values(rejects).some(({ broken }) => Number.isNaN(broken))) return setValidationError(t`Fill in how many units are broken. Use 0 for none.`);
    if (issueLines.some(({ sound, issued }) => sound < 0 || !Number.isInteger(issued) || issued < 0)) {
      return setValidationError(t`Enter a whole-number issue quantity within the accepted sound units on each line.`);
    }
    if (!issueLines.some(({ issued }) => issued > 0)) {
      return setValidationError(t`Issue at least one unit or cancel the request instead.`);
    }
    if (short && !shortReason.trim()) return setValidationError(t`Enter a reason for issuing fewer units.`);
    if (issueLines.some(({ item, issued }) => item.requires_asset_qr
      && issueScans.filter((asset) => asset.itemId === item.id).length !== issued)) {
      return setValidationError(t`Scan exactly the units being issued for each individually tracked item.`);
    }
    if (!kits.ready) return setValidationError(t`Complete the kit checklist before issuing.`);
    onSubmit({
      boxCode: boxCode.trim(), evidenceId, remark, rejects: rejectList,
      assetQrPayloads: issueScans.map((asset) => asset.payload), kitChecklist: kits.counts,
      issueQuantities, shortReason: short ? shortReason.trim() : "",
    });
  }
}

function AssetScanList({ scanned, issuedScans, requiredScans, pending, onScan, onRemove, onDisposition }: {
  scanned: ScannedAsset[]; issuedScans: number; requiredScans: number; pending: boolean;
  onScan: () => void; onRemove: (payload: string) => void; onDisposition: (payload: string, value?: UnitDisposition) => void;
}) {
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium text-ink">{t`Scanned for issue (${issuedScans}/${requiredScans})`}</p>
        <button className="desk-button-ghost" type="button" disabled={pending} onClick={onScan}>{t`Scan asset QR`}</button>
      </div>
      {scanned.map((asset) => (
        <div key={asset.payload} className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface px-3 py-1">
          <span className="text-sm text-ink">{asset.label}</span>
          <select className="desk-input" aria-label={t`Outcome for ${ph({ assetLabel: asset.label })}`} value={asset.disposition ?? ""} disabled={pending}
            onChange={(event) => onDisposition(asset.payload, event.target.value as UnitDisposition || undefined)}>
            <option value="">{t`Issue`}</option>
            <option value="needs_fix">{t`Reject to repair shelf`}</option>
            <option value="damaged">{t`Reject as damaged`}</option>
          </select>
          <button className="desk-button-danger" type="button" disabled={pending} onClick={() => onRemove(asset.payload)}>{t`Remove scan`}</button>
        </div>
      ))}
    </div>
  );
}

type IssueLine = { item: NonNullable<FormModalProps<AssignIssueValues>["row"]>["items"][number]; sound: number; issued: number };

function IssueItems({ makerspaceId, lines, pending, rejects, setBroken, setDisposition, setQuantity }: {
  makerspaceId: number; lines: IssueLine[]; pending: boolean; rejects: CountedRejects;
  setBroken: (itemId: number, broken: number) => void;
  setDisposition: (itemId: number, disposition: "needs_fix" | "remove") => void;
  setQuantity: (itemId: number, issued: number) => void;
}) {
  return (
    <div className="@container grid gap-2">
      {lines.filter(({ item }) => item.accepted_quantity > 0).map(({ item, sound, issued }) => (
        <div key={item.id} className="rounded-md border border-line p-2">
          <p className="text-sm font-medium text-ink">{item.product_name} <span className="text-muted">x{item.accepted_quantity}</span></p>
          <ShelfLine location={item.storage_location} />
          <ShowOnShelf makerspaceId={makerspaceId} targetType="item" targetId={item.product_id} name={item.product_name} />
          <div className="mt-2 flex flex-wrap items-end gap-2">
            <Field label={t`Issue quantity for ${ph({ productName: item.product_name })}`}>
              <QuantityStepper max={Math.max(0, sound)} value={Number.isNaN(issued) ? "" : Math.max(0, issued)} disabled={pending}
                onValueChange={(value) => setQuantity(item.id, typedNumberOrNaN(value, 0, "en-US"))} />
            </Field>
            {!item.requires_asset_qr ? <>
              <Field label={t`Reject as broken`}>
                <QuantityStepper max={item.accepted_quantity} value={Number.isNaN(rejects[item.id]?.broken) ? "" : rejects[item.id]?.broken ?? 0} disabled={pending}
                  onValueChange={(value) => setBroken(item.id, typedNumberOrNaN(value, 0, "en-US"))} />
              </Field>
              {(rejects[item.id]?.broken ?? 0) > 0 ? <Field label={t`Send broken units to`}>
                <select className="desk-input" value={rejects[item.id]?.disposition ?? "needs_fix"} disabled={pending}
                  onChange={(event) => setDisposition(item.id, event.target.value as "needs_fix" | "remove")}>
                  <option value="needs_fix">{t`Repair shelf`}</option>
                  <option value="remove">{t`Remove from inventory`}</option>
                </select>
              </Field> : null}
            </> : null}
          </div>
        </div>
      ))}
    </div>
  );
}
