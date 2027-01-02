import { formatZonedDateTime } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ListRow } from "../../../components/ui";
import { FlowLayout } from "../../../components/layouts";
import QrScanner from "../../../components/ui/QrScanner";
import type { AdminRequest } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { featureEnabled } from "../../../lib/features";
import { KitChecklistCapture, useKitChecklist } from "../../inventory/KitChecklist";
import { EvidenceUpload } from "../panels/EvidenceUpload";
import type { HardwareRequest } from "../panels/Queues";
import type { Makerspace } from "../panels/shared";
import { ScanCardBox } from "../panels/memberCards/ScanCardBox";
import { HandoverBoxScan } from "./HandoverBoxScan";
import { IssueReadiness } from "./IssueReadiness";
import { LoanReceipt } from "./LoanReceipt";
import { HandoverItems, initialResolutions, validResolutions } from "./HandoverItems";
import { DamageChargeStep, needsDamageCharges } from "../loanCharges/DamageChargeStep";
import { issueErrorMessage } from "../issueErrors";
import { invalidateRequestQueues } from "../panels/QueuesInvalidation";
import { isStaleLendingConflict } from "../lendingRefusals";
import { scannedToolName, type QrResolveResponse } from "../DirectLoansTypes";
import { answerLost, isOutOnLoan, keyHeader, lostAnswerCallout, lostAnswerLeaveText, requestReturnKey } from "./lostAnswer";
import { isOldReturnNumbers, outstandingUnits, reloadLoan } from "../returnNumbers";
import { goneToolsNotice, withoutGoneTools } from "../goneTools";
import { DeclareLostDialog } from "../panels/DeclareLostDialog";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const steps = () => [t`Scan container`, t`Check borrower card`, t`Check items`, t`Photo and confirmation`, t`Receipt`];
export function HandoverWizard({ row: opened, makerspace, mode, canScanCards = false, onClose }: {
  row: HardwareRequest; makerspace: Makerspace; mode: "issue" | "return"; canScanCards?: boolean; onClose: () => void;
}) {
  // Reloaded when the server says the numbers moved on (decision 2434); what was typed stays.
  const [reloaded, setReloaded] = useState<HardwareRequest | null>(null);
  const row = reloaded ?? opened;
  const client = useQueryClient();
  const stepLabels = steps();
  const [step, setStep] = useState(0);
  const [compact, setCompact] = useState(false);
  const [boxCode, setBoxCode] = useState("");
  const [captureSource, setCaptureSource] = useState<"manual" | "camera">("manual");
  const [borrowerChecked, setBorrowerChecked] = useState(false);
  const [evidence, setEvidence] = useState<number | null>(null);
  const [remark, setRemark] = useState("");
  const [typed, setResolutions] = useState(() => initialResolutions(row));
  const resolutions = withoutGoneTools(row, typed);
  const toolCount = (lines: typeof typed) => lines.reduce((sum, line) => sum + (line.assets?.length ?? 0), 0);
  const [assets, setAssets] = useState<string[]>([]);
  const [scanned, setScanned] = useState<Record<string, string>>({});
  const [scanner, setScanner] = useState(false);
  const [assetInput, setAssetInput] = useState("");
  const [scanError, setScanError] = useState("");
  const [repeated, setRepeated] = useState(false);
  const [boxAssigned, setBoxAssigned] = useState(false);
  const [receiptAt, setReceiptAt] = useState("");
  const [due, setDue] = useState<string | null>(null);
  // persona-fx-lending-r2 F8: a tool that is not coming back has no container to scan; offer declare-lost from here.
  const [declaring, setDeclaring] = useState(false);
  const finalResolutions = resolutions.filter(value => value.returned + value.damaged + value.missing > 0);
  const requiredAssets = row.items.filter(item => item.requires_asset_qr).reduce((count, item) => count + item.accepted_quantity, 0);
  const itemsReady = mode === "issue" ? assets.length === requiredAssets : validResolutions(row, resolutions);
  const kitEnabled = mode === "issue" ? featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist") : Boolean(row.has_kit_checklist);
  const kits = useKitChecklist(`/admin/makerspace/${makerspace.id}/kit-checklist-preview`,
    { request_id: row.id, phase: mode, box_code: boxCode, ...(mode === "return" ? { resolutions: finalResolutions } : {}) }, kitEnabled && Boolean(boxCode) && itemsReady);
  const ready = Boolean(boxCode && borrowerChecked && evidence && itemsReady && kits.ready && (mode !== "return" || remark.trim()));
  const mutation = useMutation({
    mutationFn: async ({ check }: { check?: boolean }) => {
      if (!ready && !check) throw new Error(t`Complete the scan, borrower, items and photo steps first.`);
      if (mode === "issue") {
        // After a lost answer: a request that is out on loan was issued by the first try (decision 2282).
        if (check && await isOutOnLoan(makerspace.id, row.id)) return null;
        await staffRequest(`/admin/requests/${row.id}/assign-box`, { method: "POST", body: JSON.stringify({ box_code: boxCode }) });
        setBoxAssigned(true);
        return staffRequest<AdminRequest>(`/admin/requests/${row.id}/issue`, { method: "POST", body: JSON.stringify({ evidence_id: evidence, remark: remark.trim(), asset_qr_payloads: assets, kit_checklist: kits.counts }) });
      } else {
        await staffRequest(`/admin/requests/${row.id}/return`, { method: "POST", headers: keyHeader(requestReturnKey(row)), body: JSON.stringify({ evidence_id: evidence, box_code: boxCode, capture_source: captureSource, remark: remark.trim(), resolutions: finalResolutions, kit_checklist: kits.counts, seen_outstanding: outstandingUnits(row.items) }) });
      }
      return null;
    },
    onSuccess: issued => {
      setReceiptAt(formatZonedDateTime(new Date(), makerspace.timezone)); setDue(issued?.return_due_at ?? row.return_due_at); setStep(4);
      invalidateRequestQueues(client, makerspace.id, { inventory: true, needsFix: true, ledger: true }, row);
    },
    onError: (error) => {
      void client.invalidateQueries();
      if (isOldReturnNumbers(error)) void reloadLoan(makerspace.id, row.id).then(fresh => { if (fresh) setReloaded(fresh); });
    },
  });
  async function scanAsset(payload: string) {
    const clean = payload.trim(); if (!clean) return;
    setRepeated(assets.includes(clean));
    if (assets.includes(clean)) { setScanError(""); return; }
    try {
      const result = await staffRequest<{ qr: { makerspace: number }; target: QrResolveResponse["target"] }>("/admin/qr/resolve", { method: "POST", body: JSON.stringify({ payload: clean }) });
      if (result.qr?.makerspace !== makerspace.id) throw new Error(t`Scan an asset from this makerspace.`);
      if (result.target.type !== "asset") throw new Error(t`Scan an individual asset QR.`);
      if (result.target.status !== "available") throw new Error(t`This asset is unavailable for issue.`);
      setScanned(previous => ({ ...previous, [clean]: scannedToolName(result.target, clean) }));
      setAssets(previous => previous.includes(clean) ? previous : [...previous, clean]); setScanError("");
    } catch (cause) { setScanError(cause instanceof Error ? cause.message : t`Asset QR could not be checked.`); }
  }
  const nextReady = step === 0 ? Boolean(boxCode) : step === 1 ? borrowerChecked : itemsReady;
  const blockedReason = step === 0 ? t`Scan or check the container QR to continue.`
    : step === 1 ? t`Check the borrower against this request to continue.`
    : step === 2 ? t`Check the quantities and required asset scans to continue.`
    : t`Add the required photo, return remark and kit checklist before confirming.`;
  const saving = mutation.isPending;
  // leave-guard-r3 F2: each step leaves the screen, so the dialog cannot see what was entered before; this does.
  const entered = Boolean(boxCode || borrowerChecked || assets.length || assetInput.trim() || remark.trim()) || JSON.stringify(resolutions) !== JSON.stringify(initialResolutions(row));
  // While the outcome is unknown the entry stays as it was sent; the only way on is to check it.
  const lost = answerLost(mutation.error);
  const send = () => mutation.mutate({ check: lost });
  const receiptLine = (item: HardwareRequest["items"][number]) => {
    const resolution = finalResolutions.find(value => value.item_id === item.id);
    const outcome = mode === "issue" ? plural(ph({ acceptedQuantity: item.accepted_quantity }), { one: "# issued", other: "# issued" })
      : resolution ? t`${ph({ returned: resolution.returned })} returned, ${ph({ damaged: resolution.damaged })} damaged, ${ph({ missing: resolution.missing })} missing` : t`No return recorded in this handover`;
    return `${item.product_name}: ${outcome}`;
  };
  return <><FlowLayout presentation="dialog" open={!declaring} title={mode === "issue" ? t`Issue request #${ph({ id: row.id })}` : t`Return request #${ph({ id: row.id })}`}
    subject={row.requester_display || row.requester_username} state={{ status: "ready" }} compact={compact}
    current={String(step)} steps={stepLabels.map((label, index) => ({ key: String(index), label,
      state: index < step ? "done" : index === step ? "current" : "todo" }))}
    onStepSelect={key => { if (!saving && Number(key) < step) setStep(Number(key)); }}
    onCancel={() => { if (!saving) onClose(); }}
    leaveGuard={lost ? lostAnswerLeaveText() : step === 4 ? undefined : evidence ? t`Leave handover? Your uploaded photo will stay unattached until you confirm a handover.` : entered ? t`Your unsaved changes will be lost.` : undefined}
    footer={{ back: step > 0 && step < 4 && !compact ? { label: t`Back`, disabled: saving, onClick: () => setStep(step - 1) } : undefined,
      next: { label: step < 3 && !compact ? t`Next` : mode === "issue" ? t`Confirm issue` : t`Confirm return`, pending: saving, pendingLabel: t`Saving…`,
        disabled: step < 3 && !compact ? !nextReady : !ready && !lost, disabledReason: blockedReason,
        onClick: () => { if (step < 3 && !compact) setStep(step + 1); else send(); } } }}
    result={step === 4 ? { tone: "success", title: mode === "issue" ? t`Issued to ${ph({ requesterDisplay: row.requester_display || row.requester_username })}` : t`Return recorded`,
      summary: t`Request #${ph({ id: row.id })} · ${receiptAt}`,
      children: <><LoanReceipt makerspace={makerspace} title={t`Request #${ph({ id: row.id })}`} borrower={row.requester_display || row.requester_username} at={receiptAt}
        lines={[...row.items.map(receiptLine), ...assets.map(payload => scanned[payload] ?? payload), t`Container ${boxCode}`]} due={mode === "issue" ? due : null} remark={remark.trim()} />
        {mode === "return" && needsDamageCharges(makerspace, finalResolutions) ? <DamageChargeStep makerspaceId={makerspace.id} requestId={row.id} /> : null}</>,
      next: { label: t`Done`, onClick: onClose } } : undefined}
    error={lost ? lostAnswerCallout(send) : mutation.error ? { size: "panel", tone: "danger", lead: boxAssigned && mode === "issue" ? t`Box assigned, but issue failed.` : mode === "issue" ? t`Couldn't confirm the issue.` : t`Couldn't confirm the return.`,
      body: `${issueErrorMessage(mutation.error)}${boxAssigned && mode === "issue" && !isStaleLendingConflict(mutation.error) ? ` ${t`The request still needs the issue step; retry with the assigned box.`}` : ""}`,
      // UI-EDIT-A: a request that already moved on can't be retried; close and pick it up from its new queue.
      action: isStaleLendingConflict(mutation.error) ? { label: t`Close`, onClick: onClose }
        : { label: mode === "issue" ? t`Retry issue` : t`Retry return`, disabled: saving || !ready, onClick: send } } : undefined}
    work={<>{mode === "issue" && step < 4 ? <IssueReadiness requestId={row.id} /> : null}<button className="desk-button mb-4" type="button" disabled={saving} onClick={() => setCompact(!compact)}>{compact ? t`Guided view` : t`Compact view`}</button>
    {step < 4 ? <LiveStatus className="mb-4 text-sm text-warn-ink">{goneToolsNotice(toolCount(typed) - toolCount(resolutions))}</LiveStatus> : null}
    <fieldset className="grid gap-3" disabled={saving || lost}><legend className="sr-only">{stepLabels[step]}</legend>
      {(compact || step === 0) ? <HandoverBoxScan code={boxCode} onCode={(code, source) => { setBoxCode(code); setCaptureSource(source); }} makerspaceId={makerspace.id} /> : null}
      {mode === "return" && (compact || step === 0) ? <p className="text-sm text-muted">{t`Tool not coming back?`} <button type="button" className="desk-button-ghost" onClick={() => setDeclaring(true)}>{t`Declare it lost`}</button></p> : null}
      {(compact || step === 1) ? <><ListRow title={row.requester_display || row.requester_username} identity={{ kind: "avatar", name: row.requester_display || row.requester_username, seed: row.requester_username }} meta={t`Borrower · Request #${ph({ id: row.id })}`} />{canScanCards ? <ScanCardBox makerspaceId={makerspace.id} /> : null}<label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={borrowerChecked} onChange={event => setBorrowerChecked(event.target.checked)} />{t`I checked the borrower against this request`}</label></> : null}
      {(compact || step === 2) ? <><HandoverItems row={row} mode={mode} resolutions={resolutions} onChange={setResolutions} />{mode === "issue" && requiredAssets > 0 ? <>
        <p>{t`Individual assets: ${ph({ assetsCount: assets.length })} / ${requiredAssets}`}</p><button className="desk-button" type="button" onClick={() => setScanner(true)}>{t`Scan items continuously`}</button>
        <label className="grid gap-1">{t`Type the tool code instead`}<input className="desk-input w-full" autoComplete="off" value={assetInput} onChange={event => setAssetInput(event.target.value)} /></label><button className="desk-button" disabled={!assetInput.trim()} type="button" onClick={() => void scanAsset(assetInput)}>{t`Check asset QR`}</button>
        <ul>{assets.map(payload => <li key={payload} className="flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]">{scanned[payload] ?? payload}<button className="desk-button-ghost" type="button" aria-label={t`Remove ${ph({ name: scanned[payload] ?? payload })}`} onClick={() => setAssets(assets.filter(value => value !== payload))}>{t`Remove`}</button></li>)}</ul>{scanError ? <p role="alert">{scanError}</p> : null}
      </> : null}{!itemsReady ? <LiveStatus>{t`Check all quantities and required asset scans before continuing.`}</LiveStatus> : null}</> : null}
      {(compact || step === 3) ? <><EvidenceUpload makerspaceId={makerspace.id} evidenceType={mode} onUploaded={setEvidence} />{evidence ? <p>{t`Photo uploaded.`}</p> : null}<label className="grid gap-1">{mode === "return" ? t`Return remark (required)` : t`Issue remark`}<textarea className="desk-input" value={remark} onChange={event => setRemark(event.target.value)} /></label><KitChecklistCapture checklist={kits} /><p className="[overflow-wrap:anywhere]">{t`Request #${ph({ id: row.id })} · Container ${boxCode}. Confirm only after checking the photo and all items.`}</p></> : null}
    </fieldset>
    {scanner ? <QrScanner feedback={<><LiveStatus>{t`Individual assets: ${ph({ assetsCount: assets.length })} / ${requiredAssets}`}{repeated ? ` ${t`This tool is already in the list.`}` : ""}</LiveStatus>{scanError ? <p role="alert">{scanError}</p> : null}</>} onScan={payload => void scanAsset(payload)} onClose={() => setScanner(false)} /> : null}
    </>} />
    {mode === "return" ? <DeclareLostDialog row={row} open={declaring} makerspaceId={makerspace.id} onClose={() => setDeclaring(false)}
      onDone={() => { setDeclaring(false); onClose(); }} /> : null}</>;
}
