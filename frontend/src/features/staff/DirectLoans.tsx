import { ph, plural, t } from "@lingui/core/macro";
import { KitChecklistCapture, useKitChecklist } from "../inventory/KitChecklist";
import { capabilityOn, featureEnabled } from "../../lib/features";
import { DirectHandoverWizard } from "./handover/DirectHandoverWizard";
import { useQuickCreate } from "./quickCreate";
import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import QrScanner from "../../components/ui/QrScanner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useBorrower } from "./handover/LoanPickers";
import { ListLayout } from "../../components/layouts";
import { useSearchParams } from "react-router-dom";
import type { DirectLoan as IssuedLoan } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { usePaginatedQuery } from "../../lib/usePaginatedQuery";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { DirectLoanList, type DirectLoan } from "./DirectLoanList";
import { invalidateInventoryViews } from "./queryInvalidation";
import { DirectLoanReturnModal } from "./DirectLoanReturnModal";
import { DamageChargeDialog } from "./loanCharges/DamageChargeStep";
import { type Makerspace } from "./StaffPanels";
import { MemberClaimCodes } from "./MemberClaimCodes";
import { DirectLoanCompactWork } from "./DirectLoanCompactWork";
import { useDirectLoanReturn } from "./useDirectLoanReturn";
import { useDirectLoanContainer } from "./useDirectLoanContainer";
import {
  labelForTarget,
  type LineDraft,
  type ProductOption,
  type QrResolveResponse,
  type ScannedPayload,
} from "./DirectLoansTypes";
import { answerLost, keyHeader, lostAnswerCallout, lostAnswerLeaveText, useHandoutKey } from "./handover/lostAnswer";
import { Callout } from "../../components/ui";
import { handoutRefusalText } from "./lendingRefusals";
import { HandoutDueField } from "./handover/HandoutDueField";
import { formatZonedDateTime, typedInstant } from "../../lib/format";
import { isRetryable } from "../../lib/api/errors";

const standardRemark = () => t`Issued from direct handout.`;

export function DirectLoans({ makerspace, canIssueDirectLoan = true }: { makerspace: Makerspace; canIssueDirectLoan?: boolean }) {
  const canStart = canIssueDirectLoan && (makerspace.enabled_features === undefined
    || capabilityOn(makerspace, "inventory.self_checkout"));
  const queryClient = useQueryClient();
  const [guided, setGuided] = useState(false);
  const [params, setParams] = useSearchParams();
  // DEEP-UX-3 A14 (UX-PRO-FIX-2): `?loan=<id>` is a stable link to one handout, whatever tab it is on.
  const loanId = /^\d+$/.test(params.get("loan") ?? "") ? params.get("loan") : null;
  const rawTab = params.get("handout");
  const tab = canStart && (rawTab === "returned" || rawTab === "claim-codes") ? rawTab : "on-loan";
  const status = tab === "returned" ? "returned" : "checked_out";
  // IN4: find a borrower's handouts and the overdue ones without paging through every loan.
  const [search, setSearch] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const term = useDebouncedValue(search.trim());
  const overdue = overdueOnly && tab === "on-loan";
  const loanFilters = `${term ? `&search=${encodeURIComponent(term)}` : ""}${overdue ? "&overdue=true" : ""}`;
  useQuickCreate("request", () => { if (canStart) startHandout(); });
  const [borrowerId, setBorrowerId] = useState("");
  const borrower = useBorrower(makerspace.id, borrowerId);
  const [recorded, setRecorded] = useState<{ id: number; name: string; due?: string | null } | null>(null);
  const [lineRows, setLineRows] = useState<LineDraft[]>([{ key: 1, productId: "", quantity: "1" }]);
  const [nextLineKey, setNextLineKey] = useState(2);
  const [scanned, setScanned] = useState<ScannedPayload[]>([]);
  const [showScanner, setShowScanner] = useState(false);
  const [scanError, setScanError] = useState("");
  const [repeated, setRepeated] = useState(false);
  const [qrPayloads, setQrPayloads] = useState("");
  const [issueEvidenceId, setIssueEvidenceId] = useState<number | null>(null);
  const [issueRemark, setIssueRemark] = useState(standardRemark);
  const [due, setDue] = useState("");
  const [issueUploadKey, setIssueUploadKey] = useState(0);
  const container = useDirectLoanContainer(makerspace.id);
  const resetContainer = container.reset;
  // A scan or an upload that answers after its handout was closed belongs to nobody (screens-01a-r2 F4).
  const attempt = useRef(0);
  /** Every way a handout ends, recorded or not, leaves an empty form for the next person. */
  const clearHandout = useCallback(() => {
    attempt.current += 1;
    setBorrowerId("");
    setLineRows([{ key: 1, productId: "", quantity: "1" }]);
    setNextLineKey(2);
    setScanned([]);
    setShowScanner(false);
    setScanError("");
    setRepeated(false);
    setQrPayloads("");
    resetContainer();
    setIssueEvidenceId(null);
    setIssueRemark(standardRemark());
    setDue("");
    setIssueUploadKey((key) => key + 1);
  }, [resetContainer]);
  useEffect(() => { clearHandout(); }, [makerspace.id, clearHandout]);
  const returnFlow = useDirectLoanReturn(makerspace);
  // Each item line finds its product by server search (UX-PRO R1); the picked rows are kept here.
  const [productById, setProductById] = useState(() => new Map<number, ProductOption>());
  const loans = usePaginatedQuery<DirectLoan>({
    // Unfiltered lists keep the original key so every existing invalidation still reaches them.
    key: loanId ? ["direct-loans", makerspace.id, "one", loanId] : ["direct-loans", makerspace.id, status, ...(loanFilters ? [loanFilters] : [])],
    path: loanId ? `/admin/makerspace/${makerspace.id}/direct-loans?id=${loanId}` : `/admin/makerspace/${makerspace.id}/direct-loans?status=${status}${loanFilters}`,
    resetKey: loanId ? `${makerspace.id}:one:${loanId}` : `${makerspace.id}:${status}${loanFilters}`,
    enabled: tab !== "claim-codes",
  });
  const pastedQrPayloads = qrPayloads.split("\n").map((value) => value.trim()).filter(Boolean);
  // A picked item whose quantity is emptied, 0 or unreadable stops the handout; it is never left out of it (line-web-04b r6).
  const manualLines = lineRows.flatMap((line) => {
    const product = productById.get(Number(line.productId));
    return product && product.tracking_mode !== "individual" ? [{ product_id: product.id, quantity: parseIntegerDraft(line.quantity, 1).value }] : [];
  });
  const validManualLines = manualLines.flatMap(({ product_id, quantity }) => quantity === null ? [] : [{ product_id, quantity }]);
  const quantitiesValid = validManualLines.length === manualLines.length;
  const kits = useKitChecklist(`/admin/makerspace/${makerspace.id}/kit-checklist-preview`,
    { phase: "issue", qr_payloads: Array.from(new Set([...scanned.map((item) => item.payload), ...pastedQrPayloads])),
      items: validManualLines,
      container_id: container.containerId ? Number(container.containerId) : null },
    featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist") && Boolean(container.containerId || scanned.length || pastedQrPayloads.length || validManualLines.length));
  const handoutKey = useHandoutKey();
  const issue = useMutation({
    mutationFn: () =>
      staffRequest<IssuedLoan>(`/admin/makerspace/${makerspace.id}/direct-loans`, {
        method: "POST",
        headers: keyHeader(handoutKey.current()),
        body: JSON.stringify({
          kit_checklist: kits.counts,
          ...(due ? { due_at: typedInstant(due, makerspace.timezone) } : {}),
          borrower_id: Number(borrowerId),
          evidence_id: issueEvidenceId as number,
          remark: issueRemark.trim(),
          container_id: container.containerId ? Number(container.containerId) : null,
          qr_payloads: Array.from(new Set([
            ...scanned.map((item) => item.payload),
            ...pastedQrPayloads,
          ])),
          items: validManualLines,
        }),
      }),
    onError: (error) => {
      handoutKey.settle(error);
      if (answerLost(error)) void queryClient.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] });
    },
    onSuccess: (loan) => {
      handoutKey.settle();
      setGuided(false);
      // screens-01a F9: the next person in the queue never inherits this borrower.
      setRecorded({ id: loan.id, due: loan.due_at, name: borrower?.display_name || borrower?.username || t`account #${ph({ borrowerId })}` });
      queryClient.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] });
      invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
      clearHandout();
    },
  });
  // While the outcome is unknown the entry stays as it was sent; the only way on is to check it.
  const lost = answerLost(issue.error);
  const hasIssueContent =
    validManualLines.length > 0 || scanned.length > 0 || pastedQrPayloads.length > 0 || Boolean(container.containerId);
  const entered = Boolean(borrowerId) || hasIssueContent || issueEvidenceId !== null || issueRemark !== standardRemark() || Boolean(due)
    || lineRows.some((line) => line.productId);
  const closeHandout = () => { handoutKey.settle(); issue.reset(); clearHandout(); setGuided(false); };
  const canIssue =
    canStart && Boolean(borrowerId) &&
    hasIssueContent && quantitiesValid &&
    issueEvidenceId !== null &&
    !issue.isPending && kits.ready;
  const addLine = () => {
    setLineRows((rows) => [...rows, { key: nextLineKey, productId: "", quantity: "1" }]);
    setNextLineKey((key) => key + 1);
  };
  const updateLine = (key: number, patch: Partial<LineDraft>) => {
    setLineRows((rows) => rows.map((line) => (line.key === key ? { ...line, ...patch } : line)));
  };
  const pickProduct = (key: number, product: ProductOption | null) => {
    if (product) setProductById((known) => new Map(known).set(product.id, product));
    updateLine(key, { productId: product ? String(product.id) : "" });
  };
  const removeLine = (key: number) => {
    setLineRows((rows) => rows.filter((line) => line.key !== key));
  };
  const removeScanned = (payload: string) => {
    setScanned((items) => items.filter((item) => item.payload !== payload));
  };
  const handleScan = async (payload: string) => {
    const cleanPayload = payload.trim();
    if (!cleanPayload) return;
    const inList = scanned.some((item) => item.payload === cleanPayload);
    setRepeated(inList);
    setScanError("");
    if (inList) return;
    const mine = attempt.current;
    let label: string, target: string;
    try {
      const result = await staffRequest<QrResolveResponse>("/admin/qr/resolve", {
        method: "POST",
        body: JSON.stringify({ payload: cleanPayload }),
      });
      label = labelForTarget(result.target, cleanPayload);
      target = `${result.target.type}_id=${result.target.id}`;
    } catch (cause) {
      if (mine !== attempt.current) return;
      // A code we could not check is not a tool: say so in the scanner instead of adding its raw text to the handout.
      setScanError(cause instanceof Error ? cause.message : t`Tool QR could not be checked.`);
      return;
    }
    if (mine !== attempt.current) return;
    setScanned((items) =>
      items.some((item) => item.payload === cleanPayload)
        ? items
        : [...items, { payload: cleanPayload, label, target }],
    );
  };

  const uploadedFor = (mine: number) => (id: number | null) => { if (mine === attempt.current) setIssueEvidenceId(id); };
  const compactWork = <>{lost ? <div role="alert" className="mb-4"><Callout {...lostAnswerCallout(() => issue.mutate())} /></div> : null}<fieldset className="contents" disabled={lost || issue.isPending}><DirectLoanCompactWork
    borrower={{ makerspaceId: makerspace.id, borrowerId, onBorrowerIdChange: setBorrowerId }}
    container={container.field}
    items={{ lineRows, makerspaceId: makerspace.id, productById, onAdd: addLine, onUpdate: updateLine, onPick: pickProduct, onRemove: removeLine }}
    qr={{ scanned, qrPayloads, onOpenScanner: () => { setScanError(""); setRepeated(false); setShowScanner(true); }, onRemoveScanned: removeScanned, onQrPayloadsChange: setQrPayloads }}
    evidence={{ uploadKey: issueUploadKey, makerspaceId: makerspace.id, disabled: issue.isPending, onUploaded: uploadedFor(attempt.current), remark: issueRemark, onRemarkChange: setIssueRemark }}>
        <KitChecklistCapture checklist={kits} />
        <HandoutDueField makerspace={makerspace} value={due} onChange={setDue} query={{ borrowerId, productIds: validManualLines.map((line) => line.product_id), targets: scanned.flatMap((item) => item.target ?? []), containerId: container.containerId }} />
        {issueEvidenceId === null ? <p className="mt-3 text-sm text-muted">{t`Upload an issue photo before issuing.`}</p> : null}
        {!hasIssueContent ? <p className="mt-3 text-sm text-muted">{t`Add at least one item, QR payload, or container before issuing.`}</p> : null}
        {issue.error && !lost ? <p role="alert" className="mt-3 text-sm text-danger">{handoutRefusalText(issue.error)}</p> : null}
        {showScanner ? <QrScanner feedback={<><LiveStatus>{plural(ph({ scannedCount: scanned.length }), { one: "# tool scanned", other: "# tools scanned" })}{repeated ? ` ${t`This tool is already in the list.`}` : ""}</LiveStatus>{scanError ? <p role="alert" className="text-sm text-danger">{scanError}</p> : null}</>} onScan={handleScan} onClose={() => setShowScanner(false)} /> : null}
        {container.scanning ? <QrScanner feedback={null} onScan={payload => void container.scan(payload)} onClose={container.closeScanner} /> : null}
  </DirectLoanCompactWork></fieldset></>;
  const shown = loans.results;
  const tabHref = (key: string) => { const next = new URLSearchParams(params); next.set("handout", key); next.delete("loan"); return `?${next}`; };
  const clearLoan = () => setParams(current => { current.delete("loan"); return current; });
  const startHandout = () => { setRecorded(null); setGuided(true); };
  return <>{recorded ? <LiveStatus className="mb-3 text-sm text-success-ink">{t`Handout #${ph({ id: recorded.id })} recorded for ${ph({ name: recorded.name })}.`}{recorded.due ? ` ${t`Due back: ${ph({ planned: formatZonedDateTime(recorded.due, makerspace.timezone) })}`}` : ""}</LiveStatus> : null}{<ListLayout standalone={false}
    header={{ title: t`Direct handout`, subtitle: t`Lend tools straight from the shelf, without a request.`, primary: canStart ? { label: t`New handout`, icon: "Plus", onClick: startHandout } : undefined }}
    state={tab === "claim-codes" ? { status: "ready" } : { status: loans.isLoading || loans.isPlaceholderData ? "loading" : loans.isError ? "error" : "ready", error: isRetryable(loans.error) ? (t`Couldn't load direct handouts. Try again.`) : (loans.error instanceof Error ? loans.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(loans.error) ? () => void loans.refetch() : undefined }}
    tabs={[{ key: "on-loan", label: t`On loan`, count: tab === "on-loan" ? loans.count : undefined, href: tabHref("on-loan") }, ...(canStart ? [{ key: "returned", label: t`Returned`, count: tab === "returned" ? loans.count : undefined, href: tabHref("returned") }, { key: "claim-codes", label: t`Claim codes`, href: tabHref("claim-codes") }] : [])]} activeTab={tab}
    isEmpty={tab !== "claim-codes" && !shown.length} filtered={Boolean(term || overdue || loanId)}
    filters={tab === "claim-codes" ? undefined : loanId ? { chips: [{ key: "loan", label: t`Handout #${loanId}`, onRemove: clearLoan }], onClear: clearLoan } : { search: { label: t`Search borrowers`, value: search, onChange: setSearch },
      views: tab === "on-loan" ? <button type="button" className={overdueOnly ? "desk-button-primary" : "desk-button"} aria-pressed={overdueOnly} onClick={() => setOverdueOnly(value => !value)}>{t`Overdue only`}</button> : undefined }}
    filteredEmpty={loanId ? { message: t`This handout isn't in this space, or you can no longer see it.`, action: { label: t`Show every handout`, onClick: clearLoan } }
      : { message: t`No handouts match these filters.`, action: { label: t`Clear filters`, onClick: () => { setSearch(""); setOverdueOnly(false); } } }}
    empty={{ message: tab === "returned" ? t`No direct handouts returned yet.` : t`No tools are out on direct handout.`, action: tab === "returned" || !canStart ? undefined : { label: t`New handout`, onClick: startHandout } }}
    body={{ kind: "rows", rows: tab === "claim-codes" ? <MemberClaimCodes makerspaceId={makerspace.id} /> : <DirectLoanList loans={shown} onReturn={returnFlow.openReturnModal} makerspaceId={makerspace.id} modules={makerspace.enabled_modules} unavailable={makerspace.unavailable_apps} /> }}
    pagination={tab === "claim-codes" ? undefined : { page: loans.page, pageSize: loans.pageSize, count: loans.count, onChange: loans.setPage, query: null }}
    detail={<>
      {guided && canStart ? <DirectHandoverWizard key={makerspace.id} makerspace={makerspace} onClose={closeHandout} compactWork={compactWork}
        compactGuard={lost ? lostAnswerLeaveText() : entered ? t`Leave this handout? Nothing was recorded, and the borrower, tools and photo you entered are cleared.` : undefined} compactAction={{ label: t`Issue direct handout`, disabled: !canIssue && !lost, pending: issue.isPending, onClick: () => issue.mutate() }} /> : null}
      <DirectLoanReturnModal
        loan={returnFlow.returningLoan} makerspaceId={makerspace.id}
        evidenceId={returnFlow.returnEvidenceId} notes={returnFlow.returnNotes} qrPayload={returnFlow.returnQrPayload}
        pending={returnFlow.pending} error={returnFlow.error} onCheckLost={returnFlow.checkLostReturn} onEvidenceUploaded={returnFlow.setReturnEvidenceId}
        onNotesChange={returnFlow.setReturnNotes} onQrPayloadChange={returnFlow.setReturnQrPayload}
        onCancel={returnFlow.closeReturnModal} onSubmit={returnFlow.submitReturn}
      />
      {returnFlow.chargeRequestId ? <DamageChargeDialog key={returnFlow.chargeRequestId} makerspaceId={makerspace.id} requestId={returnFlow.chargeRequestId} onClose={returnFlow.closeChargeStep} /> : null}
    </>}
  />}</>;
}
