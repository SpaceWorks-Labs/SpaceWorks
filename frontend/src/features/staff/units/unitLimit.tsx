import { QueryClientContext } from "@tanstack/react-query";
import { useContext, type ReactNode } from "react";
import { t } from "@lingui/core/macro";

import { useMemberUnits } from "./unitsApi";

/** This staff member's role covers one unit or group only, so whole-space actions answer 403 (decision 2242).
 * The server says so on the space itself (`staff_limited`, which also covers grouping limits and a space with units
 * off); the unit list is asked only when that row is not loaded. `enabled` false (screen switched off) never asks. */
export function useUnitLimited(makerspaceId: number, enabled = true) {
  const spaces = useContext(QueryClientContext)?.getQueryData<{ id: number; staff_limited?: boolean }[]>(["staff", "makerspaces"]);
  const flag = Array.isArray(spaces) ? spaces.find(row => row.id === makerspaceId)?.staff_limited : undefined;
  const units = useMemberUnits(makerspaceId, { enabled: enabled && flag === undefined });
  return enabled && (flag ?? units.data?.scoped === true);
}

/** Why something is missing or cannot be changed. */
export function UnitLimitNote() {
  return <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
    {t`Your role is limited to one unit, so you can't change this.`}</p>;
}

/** Room, event and series access: a role limited to one unit takes access away but never gives any (decision 2301). */
export function AccessLimitNote() {
  return <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
    {t({ id: "staff.access.unitLimited", message: "Your role is limited to one unit. You see only people of your unit here, and you can take access away but not give it. Ask staff of the whole space to invite someone." })}</p>;
}

/** Whole-space settings: readable by everyone who opens them, but switched off for staff limited to one unit. */
export function WholeSpaceFieldset({ makerspaceId, children }: { makerspaceId: number; children: ReactNode }) {
  const limited = useUnitLimited(makerspaceId);
  // One element type in both states, so typed values survive the answer arriving.
  return <fieldset disabled={limited} className="m-0 grid min-w-0 border-0 p-0">
    {limited ? <UnitLimitNote /> : null}{children}</fieldset>;
}
