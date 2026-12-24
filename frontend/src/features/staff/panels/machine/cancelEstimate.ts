import type { MachineServiceRequest } from "../../../../generated/api";

/** The consumable still held by a RUNNING job, in the hold's own unit; 0 when nothing is held. */
export function runningHold(request: MachineServiceRequest): number {
  if (request.status !== "in_progress") return 0;
  const held = Number(request.reserved_quantity ?? request.reserved_grams ?? 0);
  return Number.isFinite(held) && held > 0 ? held : 0;
}

/** Decision 61a: elapsed ÷ estimated duration × planned quantity, capped at the hold. */
export function estimateConsumed(request: MachineServiceRequest, now = Date.now()): string {
  const hold = runningHold(request);
  const minutes = request.estimated_minutes;
  const planned = Number(request.planned_quantity ?? request.planned_grams ?? 0);
  if (!hold || !request.started_at || !minutes || !(planned > 0)) return "";
  const elapsed = Math.max(0, (now - new Date(request.started_at).getTime()) / 60000);
  return Math.min(hold, (elapsed / minutes) * planned).toFixed(2);
}

/** What the cancel form edits. `cancel_hold` is the held amount the confirmed amount may not exceed. */
export type CancelValues = { reason: string; consumed_quantity: string; cancel_hold: string };

/** Fresh values for one job's cancel; a running job is pre-filled with the estimate. */
export function cancelValues(request: MachineServiceRequest): CancelValues {
  const hold = runningHold(request);
  return { reason: "", cancel_hold: hold ? String(hold) : "", consumed_quantity: hold ? estimateConsumed(request) || "0" : "" };
}

/** Cancel body: a positive confirmed amount only when the job holds material. */
export function cancelBody(values: CancelValues) {
  const body: { reason?: string; consumed_quantity?: string } = values.reason ? { reason: values.reason } : {};
  if (values.cancel_hold && Number(values.consumed_quantity) > 0) body.consumed_quantity = values.consumed_quantity;
  return body;
}
