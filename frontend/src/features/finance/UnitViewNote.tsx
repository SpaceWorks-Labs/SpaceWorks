import { t } from "@lingui/core/macro";

import { useUnitLimited } from "../staff/units/unitLimit";

/** Money screens for staff limited to one unit show that unit's figures only; say what is left out. */
export function UnitViewNote({ makerspaceId }: { makerspaceId: number }) {
  if (!useUnitLimited(makerspaceId)) return null;
  return <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
    {t`These figures are your unit's only. Expenses and other receipts of the whole space are not included.`}</p>;
}
