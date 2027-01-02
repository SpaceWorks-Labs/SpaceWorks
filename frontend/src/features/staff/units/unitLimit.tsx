import { useQuery } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";
import { t } from "@lingui/core/macro";

import { staffRequest } from "../../../lib/api";
import { useMemberUnits } from "./unitsApi";

/** This staff member's role covers one unit or group only, so whole-space actions answer 403 (decision 2242).
 * The server says so on the space itself (`staff_limited`, which also covers grouping limits and a space with units
 * off); the unit list is asked only when that row is not loaded. `enabled` false (screen switched off) never asks. */
export function useUnitLimited(makerspaceId: number, enabled = true) {
  // An observer of the console's own list (it never starts the first read), so a new answer redraws this screen.
  const spaces = useQuery({ queryKey: ["staff", "makerspaces"],
    queryFn: () => staffRequest<{ id: number; staff_limited?: boolean }[]>("/admin/makerspaces"), enabled: false });
  const flag = Array.isArray(spaces.data) ? spaces.data.find(row => row.id === makerspaceId)?.staff_limited : undefined;
  // A limit may have been lifted since sign-in: a screen that opens locked asks again once the list is not fresh.
  const { dataUpdatedAt, refetch } = spaces;
  useEffect(() => {
    if (enabled && flag && Date.now() - dataUpdatedAt > 30_000) void refetch();
  }, [makerspaceId]); // eslint-disable-line react-hooks/exhaustive-deps -- only when a screen opens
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
