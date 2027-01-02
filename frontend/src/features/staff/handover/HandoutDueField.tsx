import { ph, t } from "@lingui/core/macro";
import type { DirectLoanDue } from "../../../generated/api";
import { Field } from "../../../components/ui";
import { formatZonedDateTime, isoToWallTime, knownZone, otherZone } from "../../../lib/format";
import { useStaffGet } from "../panels/shared";
import type { Makerspace } from "../panels/shared";

/** What the handout lends, as the due-time route reads it: `target` is "asset_id=5" or "product_id=2". */
export type DueQuery = { borrowerId: string; productIds: number[]; targets: string[]; containerId?: string | null };

function duePath(makerspaceId: number, { borrowerId, productIds, targets, containerId }: DueQuery) {
  const parts = [`borrower_id=${encodeURIComponent(borrowerId)}`, ...productIds.map(id => `product_id=${id}`), ...targets,
    ...(containerId ? [`box_id=${encodeURIComponent(containerId)}`] : [])];
  return `/admin/makerspace/${makerspaceId}/direct-loan-due?${[...new Set(parts)].sort().join("&")}`;
}

/** The due time before the handout is confirmed, and the box to choose another one (persona-fx-borrowers F2, F4). */
export function HandoutDueField({ makerspace, query, value, onChange }: { makerspace: Makerspace; query: DueQuery; value: string; onChange: (value: string) => void }) {
  const path = duePath(makerspace.id, query);
  const due = useStaffGet<DirectLoanDue>(["direct-loan-due", makerspace.id, path], path, Boolean(query.borrowerId));
  const zone = knownZone(makerspace.timezone);
  const planned = due.data?.due_at ? formatZonedDateTime(due.data.due_at, makerspace.timezone) : "";
  return <div className="grid gap-2">
    {planned && !value ? <p className="font-semibold">{t`Due back: ${ph({ planned })}`}</p> : null}
    {due.data?.on_site_only ? <p className="text-sm text-muted">{t`This guest pass covers using items at the space only, so the loan ends with the visit.`}</p> : null}
    <Field label={t`Another due time (optional)`} hint={otherZone(zone) ? t`Leave it empty to use the loan period. The time is in ${ph({ zone: zone ?? "" })}.` : t`Leave it empty to use the loan period.`}>
      <input className="desk-input w-full" type="datetime-local" value={value} min={isoToWallTime(new Date().toISOString(), zone)}
        onChange={event => onChange(event.target.value)} />
    </Field>
  </div>;
}
