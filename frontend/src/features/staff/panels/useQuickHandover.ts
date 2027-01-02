import { t } from "@lingui/core/macro";
import { outstandingUnits } from "../returnNumbers";
import { useRef } from "react";

import { StructuredApiError } from "../../../lib/api/errors";
import { answerLost, isOutOnLoan, keyHeader, lostAnswerText, requestReturnKey } from "../handover/lostAnswer";
import { issueErrorMessage } from "../issueErrors";
import type { HardwareRequest } from "./Queues";
import type { AssignIssueValues, ReturnRequestValues } from "./QueuesModals";

type Send = (command: { path: string; body?: object; headers?: Record<string, string> }) => Promise<HardwareRequest>;

/** The two quick forms of the request queues: assign a box and issue, and record a return. */
export function useQuickHandover({ makerspaceId, send, setError, onIssued, onReturned }: {
  makerspaceId: number; send: Send; setError: (message: string) => void;
  onIssued: () => void; onReturned: (row: HardwareRequest, values: ReturnRequestValues) => void;
}) {
  // The request whose issue got no answer: the next press looks it up before it sends anything (decision 2282).
  const lostIssue = useRef<number | null>(null);

  const submitReturn = async (row: HardwareRequest, values: ReturnRequestValues) => {
    setError("");
    try {
      await send({ path: `/admin/requests/${row.id}/return`, headers: keyHeader(requestReturnKey(row)),
        body: { evidence_id: values.evidenceId, box_code: values.boxCode, capture_source: values.captureSource,
          remark: values.remark, resolutions: values.resolutions, kit_checklist: values.kitChecklist ?? [],
          seen_outstanding: outstandingUnits(row.items) } });
      onReturned(row, values);
    } catch (error) {
      setError(answerLost(error) ? lostAnswerText(t`Submit return`) : issueErrorMessage(error, t`Action failed.`));
    }
  };

  const submitAssignIssue = async (row: HardwareRequest, values: AssignIssueValues) => {
    setError("");
    let boxAssigned = false;
    try {
      if (lostIssue.current === row.id && await isOutOnLoan(makerspaceId, row.id)) {
        lostIssue.current = null;
        return onIssued();
      }
      const assigned = await send({ path: `/admin/requests/${row.id}/assign-box`, body: { box_code: values.boxCode } });
      boxAssigned = true;
      await send({
        path: `/admin/requests/${row.id}/issue`,
        body: { evidence_id: values.evidenceId, remark: values.remark, rejects: values.rejects,
          asset_qr_payloads: values.assetQrPayloads, kit_checklist: values.kitChecklist ?? [],
          expected_box_id: assigned?.assigned_box_id ?? undefined,
          issue_quantities: values.issueQuantities, short_reason: values.shortReason },
      });
      lostIssue.current = null;
      onIssued();
    } catch (error) {
      if (answerLost(error)) {
        lostIssue.current = row.id;
        return setError(lostAnswerText(t`Assign + issue`));
      }
      const message = (error instanceof StructuredApiError && error.code === "box_unavailable" && error.detail)
        || issueErrorMessage(error);
      setError(boxAssigned ? t`Box assigned, but issue failed: ${message} The request still needs the issue step; retry with the assigned box.` : message);
    }
  };

  return { submitReturn, submitAssignIssue };
}
