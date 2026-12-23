import { t } from "@lingui/core/macro";

import { StructuredApiError, staffRequest } from "../../../lib/api";
import { BULK_LIMIT } from "../bulk/BulkDecisionBar";
import { caseErrorMessage, listRefundCases, type RefundCase } from "./refundsApi";

/** The most cases one "decide all matching" run collects (about nine queue pages). */
export const MATCHING_LIMIT = 200;

export type MatchingDecision = "approve" | "decline";
export type Skipped = { id: number; label: string; why: string };
export type MatchingResult = { decided: number[]; skipped: Skipped[] };

export const caseLabel = (row: RefundCase) => `${row.payment.member_name || t`Member`} · ${row.payment.subject_label}`;

/** Every open case in the filtered view, page by page, up to MATCHING_LIMIT. */
export async function collectMatching(makerspaceId: number, eventId?: number) {
  const rows: RefundCase[] = [];
  let count = 0;
  for (let page = 1; rows.length < MATCHING_LIMIT; page += 1) {
    const data = await listRefundCases(makerspaceId, "open", page, eventId);
    count = data.count;
    rows.push(...data.results.filter(row => row.status === "open"));
    if (!data.next || !data.results.length) break;
  }
  return { rows: rows.slice(0, MATCHING_LIMIT), count };
}

/** Why the browser leaves a case for its own decision before asking the server (mirrors the page's bulk bar). */
export function localSkip(row: RefundCase, decision: MatchingDecision): string | null {
  if (decision === "decline") return null;
  if (row.payment.status === "paid_offline") return t`Paid in person: approve it on its own with a receipt.`;
  if (row.area === "membership" && row.reason_code !== "price_drop") return t`Affects a membership: approve it on its own.`;
  if (!(Number(row.due_amount) > 0 && Number(row.refundable_balance) > 0)) return t`Nothing left to refund on this charge.`;
  return null;
}

function refusalText(cause: unknown): string {
  if (cause === "not_found") return t`You can't decide this one, or it was decided already.`;
  if (cause && typeof cause === "object" && "code" in cause && typeof cause.code === "string") {
    return caseErrorMessage(new StructuredApiError(409, cause as Record<string, unknown>));
  }
  if (cause && typeof cause === "object" && "detail" in cause && typeof cause.detail === "string") return cause.detail;
  return typeof cause === "string" && cause ? cause : t`It could not be decided.`;
}

/**
 * Persona-fx-events F10: decide every open case of the filtered view, not just the page. Each batch of up
 * to 50 goes to the all-or-nothing bulk route, which re-checks per-case authority on the server; a case it
 * refuses (`409 failed_id`) is set aside as skipped and the rest of that batch is sent again.
 */
export async function decideMatching(makerspaceId: number, decision: MatchingDecision, reason: string,
  rows: RefundCase[]): Promise<MatchingResult> {
  const labels = new Map(rows.map(row => [row.id, caseLabel(row)]));
  const skipped: Skipped[] = [];
  const queue: number[] = [];
  for (const row of rows) {
    const why = localSkip(row, decision);
    if (why) skipped.push({ id: row.id, label: caseLabel(row), why }); else queue.push(row.id);
  }
  const decided: number[] = [];
  while (queue.length) {
    let batch = queue.splice(0, BULK_LIMIT);
    while (batch.length) {
      try {
        await staffRequest(`/admin/makerspaces/${makerspaceId}/refund-cases/bulk/${decision}`, {
          method: "POST", body: JSON.stringify({ ids: batch, reason }),
        });
        decided.push(...batch);
        batch = [];
      } catch (error) {
        const refusal = error instanceof StructuredApiError && error.status === 409 ? error.body : undefined;
        const failed = refusal?.failed_id;
        if (typeof failed !== "number" || !batch.includes(failed)) throw Object.assign(error as Error, { decided, skipped });
        skipped.push({ id: failed, label: labels.get(failed) ?? t`Case #${failed}`, why: refusalText(refusal?.cause) });
        batch = batch.filter(id => id !== failed);
      }
    }
  }
  return { decided, skipped };
}
