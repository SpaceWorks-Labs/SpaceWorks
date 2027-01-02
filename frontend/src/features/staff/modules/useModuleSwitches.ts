import { ph, t } from "@lingui/core/macro";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { toast, invalidateToastUndo, toastSession } from "../../../components/ui/toastStore";
import { StructuredApiError, staffRequest } from "../../../lib/api";

import { agreementBody, type LimitAgreement } from "../units/limitRelease";
import { inverse, type Plan, type Step } from "./modulePlans";

export async function changeFeatures(spaceId: number, { add = [], remove = [], confirmStaffLimits }: {
  add?: readonly string[]; remove?: readonly string[];
  /** The person agreed that staff limited to a unit or grouping will see every member; without it the server refuses. */
  confirmStaffLimits?: LimitAgreement;
}) {
  const path = `/admin/makerspaces/${spaceId}`;
  const settings = await staffRequest<{ features_version?: string }>(path, { cache: "no-store" });
  if (!settings.features_version) {
    throw new StructuredApiError(409, { code: "feature_delta_unavailable",
      detail: t`Feature changes are unavailable until the server supports versioned updates.` });
  }
  return staffRequest(path, { method: "PATCH", body: JSON.stringify({
    expected_features_version: settings.features_version, enabled_features_add: add, enabled_features_remove: remove,
    ...agreementBody(confirmStaffLimits),
  }) });
}

const errorText = (error: unknown) => error instanceof StructuredApiError ? error.detail ?? error.message : t`Couldn't change this switch. Try again.`;

/**
 * Module and feature switches save immediately, and the toast offers Undo. A plan is a few ordered calls, all
 * through the audited services; a refused call stops the run and the screen reloads what actually changed.
 */
export function useModuleSwitches(makerspaceId: number) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  const refresh = useCallback(() => Promise.all([
    ["modules", makerspaceId], ["makerspace-settings", makerspaceId], ["staff", "makerspaces"], ["makerspaces"], ["report-catalog"],
    ["operations-report"], ["platform-overview"], ["platform-dashboard"],
  ].map(queryKey => client.invalidateQueries({ queryKey }))), [client, makerspaceId]);

  // `done` is the caller's array, so a run refused part-way still reports the steps that were already saved.
  const run = useCallback(async (steps: Step[], done: Step[] = []) => {
    try {
      for (const step of steps) {
        if (step.kind === "module") {
          if (step.action === "uninstall") {
            await staffRequest(`/admin/makerspace/${makerspaceId}/modules/uninstall?key=${encodeURIComponent(step.key)}`, { cache: "no-store" });
          }
          await staffRequest(`/admin/makerspace/${makerspaceId}/modules/${step.action}`, { method: "POST", body: JSON.stringify({ key: step.key, ...agreementBody(step.confirmStaffLimits) }) });
        } else {
          await changeFeatures(makerspaceId, step);
        }
        done.push(step);
      }
    } finally { await refresh(); }
    return done;
  }, [makerspaceId, refresh]);

  const apply = useCallback(async (plan: Plan) => {
    if (!plan.steps.length) { toast(t`Nothing to change.`); return false; }
    setBusy(true); setError(""); invalidateToastUndo(`modules:${makerspaceId}`);
    const session = toastSession();
    const done: Step[] = [];
    try {
      await run(plan.steps, done);
    } catch (failure) {
      // UX-B: earlier steps of a multi-step plan stay applied; say so and keep them undoable.
      if (!done.length) { setError(errorText(failure)); return false; }
      setError(t`${ph({ errorText: errorText(failure) })} Part of this change was already saved (${ph({ doneCount: done.length })} of ${ph({ stepsCount: plan.steps.length })} steps); use Undo to put it back.`);
      setTouched(current => new Set([...current, ...plan.touched]));
      if (session === toastSession()) toast(t`Part of the change was saved.`, { tone: "error", undoKey: `modules:${makerspaceId}`, undo: async () => { await run(inverse(done)); } });
      return false;
    } finally { setBusy(false); }
    setTouched(current => new Set([...current, ...plan.touched]));
    if (session === toastSession()) toast(plan.summary, { undoKey: `modules:${makerspaceId}`, undo: async () => { await run(inverse(done)); setTouched(current => { const next = new Set(current); plan.touched.forEach(key => next.delete(key)); return next; }); } });
    return true;
  }, [makerspaceId, run]);

  return { apply, busy, error, touched, clearError: () => setError("") };
}
