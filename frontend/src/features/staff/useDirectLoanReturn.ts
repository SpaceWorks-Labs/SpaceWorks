import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import type { PaginatedDirectLoanList } from "../../generated/api";
import type { DirectLoan } from "./DirectLoanList";
import type { DirectLoanResolution } from "./DirectLoanReturnModal";
import { invalidateInventoryViews } from "./queryInvalidation";
import { isOldReturnNumbers } from "./returnNumbers";
import type { Makerspace } from "./StaffPanels";
import type { ReturnLoanPayload } from "./DirectLoansTypes";
import type { KitCount } from "../inventory/KitChecklist";
import { needsDamageCharges } from "./loanCharges/DamageChargeStep";
import { answerLost, directReturnKey, keyHeader } from "./handover/lostAnswer";
import { isStaleLendingConflict, lendingRefusalText } from "./lendingRefusals";

// The return half of the direct-handout panel: its own modal state, mutation and the
// guard that refuses to submit without evidence, a remark, and (when the loan demands
// one) a return scan. Split out of DirectLoans so the container stays readable.
export function useDirectLoanReturn(makerspace: Makerspace) {
  const queryClient = useQueryClient();
  const [returningLoan, setReturningLoan] = useState<DirectLoan | null>(null);
  const [returnEvidenceId, setReturnEvidenceId] = useState<number | null>(null);
  const [returnNotes, setReturnNotes] = useState("");
  const [returnQrPayload, setReturnQrPayload] = useState("");
  const [captureSource, setCaptureSource] = useState<"manual" | "camera">("manual");
  // Set after a return that recorded damage or loss: the request whose charges staff decide next.
  const [chargeRequestId, setChargeRequestId] = useState<number | null>(null);
  useEffect(() => {
    setReturningLoan(null);
    setReturnEvidenceId(null);
    setReturnNotes("");
    setReturnQrPayload("");
  }, [makerspace.id]);
  const returnLoan = useMutation({
    mutationFn: ({ loanId, evidenceId, notes, qrPayload, captureSource, allowPartial, resolutions, kitChecklist, seenOutstanding, key }: ReturnLoanPayload & { key: string; seenOutstanding?: number }) => {
      const body = JSON.stringify({ evidence_id: evidenceId, notes, qr_payload: qrPayload.trim(), resolutions,
        kit_checklist: kitChecklist ?? [], seen_outstanding: seenOutstanding, ...(qrPayload.trim() ? { capture_source: captureSource } : {}),
        ...(allowPartial ? { allow_partial: true } : {}) });
      return staffRequest<DirectLoan>(`/admin/direct-loans/${loanId}/return`, {
        method: "POST", body, headers: keyHeader(key),
      });
    },
    onSuccess: (returned, { resolutions }) => {
      if (returned?.request_id && needsDamageCharges(makerspace, resolutions)) setChargeRequestId(returned.request_id);
      void queryClient.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] });
      void queryClient.invalidateQueries({ queryKey: ["member", "borrowing-history", makerspace.id] });
      invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
      resetReturnState();
    },
    // UI-EDIT-A: already returned at another desk, or the answer was lost: refresh the list; the modal keeps the photo and remark for review.
    onError: (error, { loanId }) => {
      if (isStaleLendingConflict(error) || answerLost(error) || isOldReturnNumbers(error)) void queryClient.invalidateQueries({ queryKey: ["direct-loans", makerspace.id] });
      // The form showed old numbers: reload this loan into it, keeping the photo and remark (decision 2434).
      if (isOldReturnNumbers(error)) void staffRequest<PaginatedDirectLoanList>(`/admin/makerspace/${makerspace.id}/direct-loans?id=${loanId}`)
        .then(page => { const fresh = page.results[0]; if (fresh) setReturningLoan(current => current?.id === loanId ? fresh : current); });
    },
  });
  const resetReturnState = () => {
    setReturningLoan(null);
    setReturnEvidenceId(null);
    setReturnNotes("");
    setReturnQrPayload("");
  };
  const openReturnModal = (loan: DirectLoan) => {
    returnLoan.reset();
    setReturningLoan(loan);
    setCaptureSource("manual");
    setReturnEvidenceId(null);
    setReturnNotes("");
    setReturnQrPayload("");
  };
  const closeReturnModal = () => {
    if (returnLoan.isPending) return;
    returnLoan.reset();
    resetReturnState();
  };
  const submitReturn = (resolutions: DirectLoanResolution[], kitChecklist?: KitCount[], allowPartial = false) => {
    if (!returningLoan || returnEvidenceId === null || !returnNotes.trim()) return;
    if (returningLoan.return_scan_required && !returnQrPayload.trim()) return;
    returnLoan.mutate({
      key: directReturnKey(returningLoan),
      loanId: returningLoan.id,
      evidenceId: returnEvidenceId,
      notes: returnNotes.trim(),
      qrPayload: returnQrPayload,
      captureSource,
      allowPartial,
      resolutions,
      kitChecklist,
      seenOutstanding: returningLoan.return_items?.reduce((sum, item) => sum + item.remaining_quantity, 0),
    });
  };
  // Sends the same return again under its key: the server answers with what it recorded, or records it now (decision 2282).
  const sent = returnLoan.variables;
  const checkLostReturn = answerLost(returnLoan.error) && sent ? () => returnLoan.mutate(sent) : undefined;
  return {
    checkLostReturn,
    returningLoan,
    returnEvidenceId,
    returnNotes,
    returnQrPayload,
    pending: returnLoan.isPending,
    error: returnLoan.error ? lendingRefusalText(returnLoan.error) : "",
    setReturnEvidenceId,
    setReturnNotes,
    setReturnQrPayload: (payload: string, source: "manual" | "camera") => {
      setReturnQrPayload(payload);
      setCaptureSource(source);
    },
    openReturnModal,
    closeReturnModal,
    submitReturn,
    chargeRequestId,
    closeChargeStep: () => setChargeRequestId(null),
  };
}
