import { t } from "@lingui/core/macro";
import { useCallback, useState } from "react";

import type { MachineServiceRequest } from "../../../../generated/api";

export type ServiceActionName =
  | "accept"
  | "reject"
  | "start"
  | "complete"
  | "fail"
  | "collect"
  | "reprint"
  | "cancel";

/** Translated name of a job step, for the step's dialog title and heading (DEEP-UX-4: was the raw key). */
export function serviceActionLabel(action: ServiceActionName): string {
  return ({ accept: t`Accept job`, reject: t`Reject job`, start: t`Start job`, complete: t`Complete job`, fail: t`Mark job failed`,
    collect: t`Hand over job`, reprint: t`Reprint job`, cancel: t`Cancel job` })[action];
}

export type ServiceDraft = {
  /** The open step. What is typed in it lives in the dialog, never here, so it cannot reach the next job. */
  action: { id: number; name: ServiceActionName; request?: MachineServiceRequest } | null;
  manual: {
    member?: string;
    started_at?: string;
    price?: string;
    machine_id: string;
    consumable_pool_id: string;
    duration_minutes: string;
    quantity: string;
    outcome: string;
    percent_complete: string;
    reason: string;
    note: string;
  };
};

export function blankServiceDraft(): ServiceDraft {
  return {
    action: null,
    manual: {
      machine_id: "",
      consumable_pool_id: "",
      duration_minutes: "",
      quantity: "",
      outcome: "success",
      percent_complete: "100",
      reason: "",
      note: "",
    },
  };
}

export function useServiceDrafts() {
  const [drafts, setDrafts] = useState<Record<number, ServiceDraft>>({});

  const draftFor = useCallback(
    (machineTypeId: number) => drafts[machineTypeId] ?? blankServiceDraft(),
    [drafts],
  );
  const setDraft = useCallback(
    (machineTypeId: number, update: (draft: ServiceDraft) => ServiceDraft) => {
      setDrafts((current) => {
        const previous = current[machineTypeId] ?? blankServiceDraft();
        return { ...current, [machineTypeId]: update(previous) };
      });
    },
    [],
  );

  return { draftFor, setDraft };
}
