import { ph, t } from "@lingui/core/macro";
import { RequestFlowDialog } from "./RequestFlowDialog";
import { useEffect, useState } from "react";

import { ErrorText, Field } from "../../../components/ui";
import { formatLocale, knownZone, typedInstant } from "../../../lib/format";
import { submitForm } from "./QueuesModalShared";
import type { FormModalProps, RejectRequestValues, ReturnDueValues } from "./QueuesModalTypes";
import { DateBox } from "../../../components/ui/DateBox";
import { LiveStatus } from "../../../components/ui/LiveStatus";

export type {
  AssignIssueValues,
  IssueReject,
  RejectRequestValues,
  ReturnDueValues,
  ReturnRequestValues,
} from "./QueuesModalTypes";
import { useUnsavedWork } from "../../../lib/unsavedWork";
export { AssignIssueModal } from "./QueuesAssignIssueModal";
export { ReturnRequestModal } from "./QueuesReturnRequestModal";

export type ReturnDueNotice = { code: "space_closed"; next_open_at: string | null };

/** The server's warning for a staff-entered due that falls while the space is closed. */
export function returnDueNoticeText(notice: ReturnDueNotice, timeZone?: string) {
  if (!notice.next_open_at) return t`Space is closed at this time and has no upcoming opening.`;
  const next = new Date(notice.next_open_at).toLocaleString(formatLocale(), { dateStyle: "medium", timeStyle: "short", timeZone });
  return t`Space is closed at this time — next open ${next}.`;
}

export function ReturnDueModal({
  row,
  open,
  pending,
  error,
  defaultValue,
  notice,
  timeZone,
  onClose,
  onSubmit,
}: FormModalProps<ReturnDueValues> & { defaultValue: string; notice?: ReturnDueNotice | null; timeZone?: string }) {
  const [returnDueAt, setReturnDueAt] = useState(defaultValue);
  // The notice describes the saved value; hide it once staff edit the field.
  const [edited, setEdited] = useState(false);

  useEffect(() => {
    if (open) setReturnDueAt(defaultValue);
  }, [defaultValue, open]);
  useEffect(() => setEdited(false), [notice, open]);
  // Saved unchanged, the stored moment is kept: on the clock-change night a time that comes twice would otherwise read
  // back as its first occurrence (decision 2339).
  const dueInstant = () => returnDueAt === defaultValue && row?.return_due_at ? row.return_due_at
    : typedInstant(returnDueAt, knownZone(timeZone)) ?? "";

  return (
    <RequestFlowDialog open={open} onClose={onClose} title={row ? t`Set due for request #${ph({ id: row.id })}` : t`Set due`} formId="return-due-form" pending={pending} submitLabel={t`Save due date`}>
      <form id="return-due-form" className="grid gap-3" onSubmit={(event) => submitForm(event, () => onSubmit({ returnDueAt: dueInstant() }))}>
        <label className="grid gap-1 text-sm">
          <span className="font-medium text-ink">{timeZone && knownZone(timeZone) ? t`Return due date and time (space time, ${ph({ timeZone })})` : t`Return due date and time`}</span>
          <DateBox className="desk-input" type="datetime-local" value={returnDueAt} disabled={pending} onChange={(event) => { setReturnDueAt(event.target.value); setEdited(true); }} />
        </label>
        {notice && !edited ? <LiveStatus className="text-sm text-warn-ink">{returnDueNoticeText(notice, timeZone)}</LiveStatus> : null}
        <ErrorText message={error} />
      </form>
    </RequestFlowDialog>
  );
}

export function RejectRequestModal({ row, open, pending, error, onClose, onSubmit }: FormModalProps<RejectRequestValues>) {
  const [reason, setReason] = useState("");
  useUnsavedWork(open && reason !== "");
  const [validationError, setValidationError] = useState("");

  useEffect(() => {
    if (open) {
      setReason("");
      setValidationError("");
    }
  }, [open]);

  return (
    <RequestFlowDialog open={open} onClose={onClose} title={row ? t`Reject request #${ph({ id: row.id })}` : t`Reject request`} formId="reject-request-form" pending={pending} submitLabel={t`Reject request`} danger>
      <form id="reject-request-form" className="grid gap-3" onSubmit={(event) => submitForm(event, submitReject)}>
        <Field label={t`Reason`} hint={t`The person who asked sees this.`}>
          <textarea className="desk-input min-h-24 w-full resize-y" value={reason} disabled={pending} onChange={(event) => setReason(event.target.value)} />
        </Field>
        <ErrorText message={validationError || error} />
      </form>
    </RequestFlowDialog>
  );

  function submitReject() {
    if (!reason.trim()) return setValidationError(t`Reason is required.`);
    onSubmit({ reason: reason.trim() });
  }
}
