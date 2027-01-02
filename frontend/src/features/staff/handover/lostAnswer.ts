import { t } from "@lingui/core/macro";
import { useRef } from "react";

import type { CalloutProps } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { outcomeUnknown } from "../../../lib/api/errors";
import { refusalCode } from "../../../lib/eligibilityCopy";
import type { DirectLoan } from "../DirectLoanList";
import type { HardwareRequest } from "../panels/Queues";

/**
 * Decision 2282: every return and handout carries one `Idempotency-Key` per attempt, so a repeated click or a second
 * try after a lost answer is booked once. The server answers the same key with the result it recorded the first time.
 */
const returnKeys = new Map<string, string>();

/** A return is one attempt until the loan's counts change, also with a new photo or after closing and reopening. */
function returnKey(work: string) {
  const key = returnKeys.get(work) ?? crypto.randomUUID();
  returnKeys.set(work, key);
  return key;
}

export const requestReturnKey = (row: HardwareRequest) => returnKey(JSON.stringify(["request", row.id,
  row.items.map(item => [item.id, item.returned_quantity, item.damaged_quantity, item.missing_quantity])]));

export const directReturnKey = (loan: DirectLoan) => returnKey(JSON.stringify(["loan", loan.id,
  (loan.return_items ?? []).map(item => [item.item_id, item.remaining_quantity])]));

export const keyHeader = (key: string) => ({ "Idempotency-Key": key });

/** A handout has no earlier state to name it, so the form keeps its key until the server says what became of it. */
export function useHandoutKey() {
  const attempt = useRef<string | null>(null);
  return {
    current: () => attempt.current ??= crypto.randomUUID(),
    settle: (error?: unknown) => {
      if (!error || refusalCode(error) === "idempotency_key_reused") attempt.current = null;
    },
  };
}

/** No answer, or a failure that says nothing: the server may or may not have recorded it. */
export const answerLost = (error: unknown) => outcomeUnknown(error) && refusalCode(error) !== "evidence_storage_unavailable";

/** The issue has no key: its request can be issued only once, so the check is whether it is out on loan. */
export async function isOutOnLoan(makerspaceId: number, requestId: number) {
  const found = await staffRequest<{ results?: { id: number }[] }>(`/admin/makerspace/${makerspaceId}/active-loans?id=${requestId}`);
  return Boolean(found?.results?.some(row => row.id === requestId));
}

export const lostAnswerCallout = (onCheck: () => void): CalloutProps => ({
  size: "panel", tone: "warn", lead: t`The answer from the server was lost.`,
  body: t`This may already be recorded. Checking never records it twice.`,
  action: { label: t`Check what was recorded`, onClick: onCheck },
});

/** The quick forms have room for one line only; their own button does the check. */
export const lostAnswerText = (button: string) =>
  t`The answer from the server was lost, so this may already be recorded. Press "${button}" again to check: it is never recorded twice.`;

export const lostAnswerLeaveText = () =>
  t`Leave handover? The answer was lost, so this may already be recorded. Look for it in the list before you enter it again.`;
