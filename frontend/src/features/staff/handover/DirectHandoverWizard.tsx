import { formatZonedDateTime, typedInstant } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FlowLayout } from "../../../components/layouts";
import { Callout, type Action } from "../../../components/ui";
import type { ReactNode } from "react";
import QrScanner from "../../../components/ui/QrScanner";
import type { DirectLoan } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { featureEnabled } from "../../../lib/features";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { handoutRefusalText } from "../lendingRefusals";
import { KitChecklistCapture, useKitChecklist } from "../../inventory/KitChecklist";
import { StaffListContext } from "../StaffListContext";
import { useResolveCard } from "../panels/memberCards/api";
import { EvidenceUpload } from "../panels/EvidenceUpload";
import type { Makerspace } from "../panels/shared";
import { scannedToolName, type DirectLoanMemberResponse, type ProductOption, type QrResolveResponse } from "../DirectLoansTypes";
import { answerLost, keyHeader, lostAnswerCallout, lostAnswerLeaveText, useHandoutKey } from "./lostAnswer";
import { DirectLoanBorrowerExtras, DirectLoanContainerField } from "../DirectLoanIssueFields";
import { BorrowerPicker, ProductSearchPicker, useBorrower } from "./LoanPickers";
import { HandoutDueField } from "./HandoutDueField";
import { LoanReceipt } from "./LoanReceipt";
import { useDirectLoanContainer } from "../useDirectLoanContainer";
import { invalidateInventoryViews } from "../queryInvalidation";
import { QuantityStepper } from "../QuantityStepper";
import { LiveStatus } from "../../../components/ui/LiveStatus";

// Desk staff who prefer the one-page counter form land back in it next time.
const VIEW_KEY = "sw.direct-handout.view";
function storedCompact() { try { return localStorage.getItem(VIEW_KEY) === "compact"; } catch { return false; } }
function storeCompact(compact: boolean) { try { localStorage.setItem(VIEW_KEY, compact ? "compact" : "guided"); } catch { /* per-browser convenience only */ } }

export function DirectHandoverWizard({ makerspace, onClose, compactWork, compactAction, compactGuard }: { makerspace: Makerspace; onClose: () => void;
  /** Asked before closing while the compact form holds an entry: its state lives in the page, not here. */
  compactGuard?: string; compactWork?: ReactNode; compactAction?: Action }) {
  const [compact, setCompact] = useState(() => Boolean(compactWork) && storedCompact());
  const client = useQueryClient();
  const authority = useContext(StaffListContext);
  const canScanCard = authority.isSuperadmin || authority.actions?.includes("scan_member_cards");
  const [step, setStep] = useState(0);
  const [borrower, setBorrower] = useState("");
  const [cardPayload, setCardPayload] = useState("");
  const [scanning, setScanning] = useState<"card" | "items" | null>(null);
  const [payloads, setPayloads] = useState<string[]>([]);
  // What each scanned code is, so the desk can check the tool in hand against the list and the receipt.
  const [scanned, setScanned] = useState<Record<string, string>>({});
  const [targets, setTargets] = useState<Record<string, string>>({});
  const [due, setDue] = useState("");
  const [qrInput, setQrInput] = useState("");
  const [selected, setSelected] = useState<Record<number, string>>({});
  const [evidence, setEvidence] = useState<number | null>(null);
  const [remark, setRemark] = useState("");
  const [scanError, setScanError] = useState("");
  const [repeated, setRepeated] = useState(false);
  const [receipt, setReceipt] = useState<{ id: number; at: string; borrower: string; labels: string[]; due?: string | null } | null>(null);
  // Tools are found by a server search (UX-PRO R1); the ones picked here carry their quantity steppers.
  const [productRows, setProductRows] = useState<ProductOption[]>([]);
  const chosen = useBorrower(makerspace.id, borrower);
  // Every picked tool keeps its own count: 0 leaves it out, an emptied or unreadable count stops the handout (line-web-04b r6).
  const counts = productRows.map(row => ({ product_id: row.id, ...parseIntegerDraft(selected[row.id] ?? "", 0, row.available_quantity) }));
  const items = counts.flatMap(({ product_id, value }) => value ? [{ product_id, quantity: value }] : []);
  const quantitiesValid = counts.every(({ error }) => error === null);
  const countId = useId();
  const countProblem = (id: number) => counts.find(row => row.product_id === id)?.error;
  const card = useResolveCard(makerspace.id);
  const container = useDirectLoanContainer(makerspace.id);
  const containerId = container.containerId ? Number(container.containerId) : null;
  const kits = useKitChecklist(`/admin/makerspace/${makerspace.id}/kit-checklist-preview`, { phase: "issue", qr_payloads: payloads, items, container_id: containerId }, featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist") && Boolean(items.length || payloads.length || containerId) && quantitiesValid);
  const itemsReady = Boolean(items.length || payloads.length || containerId) && quantitiesValid;
  const ready = Boolean(borrower && itemsReady && evidence && kits.ready);
  const handoutKey = useHandoutKey();
  const issue = useMutation({
    mutationFn: ({ check }: { check?: boolean }) => {
      if (!ready && !check) throw new Error(t`Choose a borrower and eligible tools, then upload an issue photo.`);
      return staffRequest<DirectLoan>(`/admin/makerspace/${makerspace.id}/direct-loans`, { method: "POST", headers: keyHeader(handoutKey.current()), body: JSON.stringify({ borrower_id: Number(borrower), evidence_id: evidence, remark: remark.trim(), container_id: containerId, qr_payloads: payloads, items, kit_checklist: kits.counts, ...(due ? { due_at: typedInstant(due, makerspace.timezone) } : {}) }) });
    },
    onError: error => { handoutKey.settle(error); if (answerLost(error)) void client.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] }); },
    onSuccess: result => { handoutKey.settle(); setReceipt({ id: result.id, due: result.due_at, at: formatZonedDateTime(new Date(), makerspace.timezone), borrower: chosen?.display_name || chosen?.username || borrower, labels: [...(container.label ? [t`Container: ${ph({ containerLabel: container.label })}`] : []), ...items.map(item => `${productRows.find(row => row.id === item.product_id)?.name ?? item.product_id} × ${item.quantity}`), ...payloads.map(payload => scanned[payload] ?? payload)] }); setStep(3); void invalidateInventoryViews(client, makerspace.id, makerspace.slug);
      void client.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] });
    },
  });
  // While the outcome is unknown the entry stays as it was sent; the only way on is to check it.
  const lost = answerLost(issue.error);
  async function scanCard(payload: string) {
    setBorrower(""); setScanError("");
    try {
      const result = await card.mutateAsync(payload);
      // UX-PRO-FIX-2 R1: ask the server for the card's member instead of searching a first page.
      const found = result.outcome === "ok" && result.membership_id ? await staffRequest<DirectLoanMemberResponse>(`/admin/makerspace/${makerspace.id}/direct-loan-members?membership_id=${result.membership_id}`) : undefined;
      const member = (Array.isArray(found) ? found : found?.results ?? []).find(row => row.membership_id !== null && row.membership_id === result.membership_id);
      if (!member) throw new Error(t`This card does not identify an eligible borrower here. Select a verified member or ask a manager.`);
      setBorrower(String(member.user_id)); setScanning(null);
    } catch (cause) { setScanError(cause instanceof Error ? cause.message : t`Card could not be checked.`); }
  }
  async function scanItem(payload: string) {
    const value = payload.trim(); if (!value) return;
    setRepeated(payloads.includes(value));
    if (payloads.includes(value)) { setScanError(""); return; }
    try {
      const result = await staffRequest<QrResolveResponse & { qr: { makerspace: number }; allowed_actions: string[] }>("/admin/qr/resolve", { method: "POST", body: JSON.stringify({ payload: value }) });
      if (result.qr?.makerspace !== makerspace.id) throw new Error(t`Scan a tool from this makerspace.`);
      if (result.target.type === "box") throw new Error(t`Scan a tool or asset QR in this flow.`);
      if (!result.allowed_actions?.includes("direct_handout")) throw new Error(t`This tool is unavailable for direct handout.`);
      setTargets(previous => ({ ...previous, [value]: `${result.target.type}_id=${result.target.id}` }));
      setScanned(previous => ({ ...previous, [value]: scannedToolName(result.target, value) }));
      setPayloads(previous => previous.includes(value) ? previous : [...previous, value]); setScanError("");
    } catch (cause) { setScanError(cause instanceof Error ? cause.message : t`Tool QR could not be checked.`); }
  }
  // leave-guard-r3 F2: each step leaves the screen, so the dialog cannot see what was entered before; this does.
  const entered = Boolean(borrower || cardPayload.trim() || payloads.length || qrInput.trim() || productRows.length || containerId || remark.trim() || due);
  const stepKeys = ["borrower", "tools", "photo", "receipt"];
  return <FlowLayout presentation="dialog" open standalone={false} title={t`Guided direct handout`}
    subject={t`Record who borrowed the tools and the evidence of handover.`}
    state={{ status: "ready" }}
    steps={[t`Who is borrowing?`, t`Scan or select tools`, t`Issue photo`, t`Receipt`].map((label, index) => ({ key: stepKeys[index], label, state: index < step ? "done" : index === step ? "current" : "todo" }))}
    current={stepKeys[step]} compact={compact}
    onCancel={() => { if (!issue.isPending && !compactAction?.pending) onClose(); }}
    leaveGuard={lost ? lostAnswerLeaveText() : receipt ? undefined : evidence ? t`Leave handover? Your uploaded photo will stay unattached until you confirm a handover.` : compactGuard ?? (entered ? t`Your unsaved changes will be lost.` : undefined)}
    footer={{ back: step > 0 && !compact ? { label: t`Back`, disabled: issue.isPending, onClick: () => setStep(step - 1) } : undefined,
      next: compact && compactAction ? compactAction : step < 2 ? { label: t`Next`, disabled: step === 0 ? !borrower : !itemsReady, onClick: () => { setStep(step + 1); setScanError(""); } } : { label: t`Confirm handout`, disabled: (!ready && !lost) || issue.isPending, pending: issue.isPending, pendingLabel: t`Saving…`, onClick: () => issue.mutate({ check: lost }) } }}
    error={lost ? lostAnswerCallout(() => issue.mutate({ check: true })) : undefined}
    result={receipt ? { tone: "success", title: t`Handout #${ph({ receiptId: receipt.id })} recorded`, summary: `${receipt.borrower} · ${receipt.at}`,
      children: <LoanReceipt makerspace={makerspace} title={t`Handout #${ph({ receiptId: receipt.id })}`} borrower={receipt.borrower} at={receipt.at} lines={receipt.labels} due={receipt.due} remark={remark.trim()} />, next: { label: t`Close receipt`, onClick: onClose } } : undefined}
    work={<>
      {compactWork ? <button className="desk-button mb-4" onClick={() => { setCompact(!compact); storeCompact(!compact); }}>{compact ? t`Guided view` : t`Compact view`}</button> : null}
      {compact ? compactWork : <>
    <fieldset className="grid gap-3" disabled={issue.isPending || lost}><legend className="sr-only">{t`Handout details`}</legend>
      {step === 0 ? <>
        {canScanCard ? <><button className="desk-button" onClick={() => setScanning("card")}>{t`Scan member card`}</button><label className="grid gap-1">{t`Type the card code instead`}<input className="desk-input w-full" autoComplete="off" value={cardPayload} onChange={event => setCardPayload(event.target.value)} /></label><button className="desk-button" disabled={!cardPayload.trim() || card.isPending} onClick={() => void scanCard(cardPayload)}>{t`Check card`}</button></> : null}
        <BorrowerPicker makerspaceId={makerspace.id} label={t`Borrower`} value={borrower} onChange={userId => setBorrower(userId)} />
        <DirectLoanBorrowerExtras key={borrower} makerspaceId={makerspace.id} member={chosen} onBorrowerIdChange={setBorrower} />
      </> : null}
      {step === 1 ? <>
        <DirectLoanContainerField {...container.field} />
        <button className="desk-button" onClick={() => { setRepeated(false); setScanning("items"); }}>{t`Scan tools continuously`}</button><label className="grid gap-1">{t`Type the tool code instead`}<input className="desk-input w-full" autoComplete="off" value={qrInput} onChange={event => setQrInput(event.target.value)} /></label><button className="desk-button" disabled={!qrInput.trim()} onClick={() => void scanItem(qrInput)}>{t`Check tool QR`}</button>
        <ul>{payloads.map(value => <li key={value} className="flex flex-wrap items-center gap-2 [overflow-wrap:anywhere]">{scanned[value] ?? value}<button className="desk-button-ghost" aria-label={t`Remove ${ph({ name: scanned[value] ?? value })}`} onClick={() => setPayloads(payloads.filter(payload => payload !== value))}>{t`Remove`}</button></li>)}</ul>
        <ProductSearchPicker makerspaceId={makerspace.id} label={t`Add a tool by name`} value={null}
          eligible={row => row.tracking_mode !== "individual" && row.available_quantity > 0 && !productRows.some(picked => picked.id === row.id)}
          onChange={row => { if (row) { setProductRows([...productRows, row]); setSelected({ ...selected, [row.id]: "1" }); } }} />
        {productRows.map(row => <div key={row.id} className="flex min-w-0 flex-wrap items-end gap-2"><label className="grid min-w-0 flex-1 gap-1 break-words">{row.name}<QuantityStepper label={row.name} max={row.available_quantity} value={selected[row.id] ?? ""} aria-invalid={countProblem(row.id) ? true : undefined}
          aria-describedby={countProblem(row.id) ? `${countId}-${row.id}` : undefined}
          onValueChange={value => setSelected({ ...selected, [row.id]: value })} /></label>
          <button type="button" className="desk-button-ghost" onClick={() => { setProductRows(productRows.filter(item => item.id !== row.id)); setSelected(Object.fromEntries(Object.entries(selected).filter(([id]) => Number(id) !== row.id))); }}>{t`Remove ${ph({ name: row.name })}`}</button>
          {countProblem(row.id) ? <p id={`${countId}-${row.id}`} className="basis-full text-xs text-danger">{countProblem(row.id)}</p> : null}</div>)}
      </> : null}
      {step === 2 ? <><EvidenceUpload makerspaceId={makerspace.id} evidenceType="issue" onUploaded={setEvidence} />{evidence ? <p>{t`Photo uploaded.`}</p> : null}<label className="grid gap-1">{t`Issue remark`}<textarea className="desk-input" value={remark} onChange={event => setRemark(event.target.value)} /></label><KitChecklistCapture checklist={kits} />
        <HandoutDueField makerspace={makerspace} value={due} onChange={setDue} query={{ borrowerId: borrower, productIds: items.map(item => item.product_id), targets: payloads.flatMap(value => targets[value] ?? []), containerId: container.containerId }} /></> : null}
    </fieldset>
      </>}
      {!lost && (issue.error || scanError) ? <div role="alert"><Callout size="inline" tone="danger" lead={scanError || (issue.error ? handoutRefusalText(issue.error) : "") || t`Couldn't issue handout. Try again.`} /></div> : null}
    {container.scanning ? <QrScanner feedback={null} onScan={payload => void container.scan(payload)} onClose={container.closeScanner} /> : null}
    {scanning ? <QrScanner feedback={<><LiveStatus>{scanning === "items" ? <>{plural(ph({ payloadsCount: payloads.length }), { one: "# tool scanned", other: "# tools scanned" })}{repeated ? ` ${t`This tool is already in the list.`}` : ""}</> : t`Check borrower card`}</LiveStatus>{scanError ? <p role="alert">{scanError}</p> : null}</>} onScan={payload => { if (scanning !== "card") void scanItem(payload); else if (card.isPending) return false; else void scanCard(payload); }} onClose={() => setScanning(null)} /> : null}
    </>}
  />;
}
