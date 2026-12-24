import type { ReactNode } from "react";
import { t } from "@lingui/core/macro";

import { useMemberUnits } from "./unitsApi";

/** This staff member's role covers one unit only, so whole-space actions answer 403 (decision 2242).
 * `enabled` false (the screen is switched off) never asks. */
export function useUnitLimited(makerspaceId: number, enabled = true) {
  return useMemberUnits(makerspaceId, { enabled }).data?.scoped === true;
}

/** Why something is missing or cannot be changed. */
export function UnitLimitNote() {
  return <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
    {t`Your role is limited to one unit, so you can't change this.`}</p>;
}

/** Whole-space settings: readable by everyone who opens them, but switched off for staff limited to one unit. */
export function WholeSpaceFieldset({ makerspaceId, children }: { makerspaceId: number; children: ReactNode }) {
  const limited = useUnitLimited(makerspaceId);
  // One element type in both states, so typed values survive the answer arriving.
  return <fieldset disabled={limited} className="m-0 grid min-w-0 border-0 p-0">
    {limited ? <UnitLimitNote /> : null}{children}</fieldset>;
}
