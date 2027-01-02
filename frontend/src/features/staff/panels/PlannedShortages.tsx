import { ph, t } from "@lingui/core/macro";
import { useContext } from "react";

import { RouteLink } from "../../../components/ui/RouteLink";
import { formatZonedDateTime } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";
import { staffTabPath } from "../staffTabs";
import { StaffHelpContext } from "../../help/staffHelpContext";
import { useStaffGet } from "./shared";
import { LogoLoader } from "../../../components/LogoLoader";

export type PlannedShortage = {
  subject_kind: "event" | "booking"; subject_id: number; subject_title: string; starts_at: string;
  product_id: number; product_name: string; remaining_planned: number; available_quantity: number;
  shortage_quantity: number; replenishment_quantity: number;
};

/** Open item C25: upcoming events and bookings whose planned consumables outrun stock. */
export function PlannedShortages({ makerspaceId, slug, enabledModules }: {
  makerspaceId: number; slug: string; enabledModules: readonly string[];
}) {
  const spaceZone = useContext(StaffListContext).makerspace?.timezone; // planned use is on the space's clock (decision 2306)
  const shortages = useStaffGet<PlannedShortage[]>(["consumables", makerspaceId, "planned-shortages"],
    `/admin/makerspace/${makerspaceId}/consumables/planned-shortages`);
  const singleTenant = useContext(StaffHelpContext)?.singleTenant;
  const href = (row: PlannedShortage) => row.subject_kind === "event"
    ? `${staffTabPath("events", false, slug, singleTenant)}?event=${row.subject_id}`
    : `${staffTabPath("bookings", false, slug, singleTenant)}?booking=${row.subject_id}`;
  return <section className="desk-panel grid gap-3 p-4" aria-labelledby="planned-shortages-title">
    <div>
      <h2 id="planned-shortages-title" className="title-panel">{t`Needed for upcoming activities`}</h2>
      <p className="text-sm text-muted">{t`Events and bookings in the next 30 days that plan to use more than is in stock.`}</p>
    </div>
    {shortages.isPending ? <LogoLoader label={t`Checking upcoming activities…`} size={48} className="min-h-16 py-3" /> : null}
    {shortages.isError ? <p role="alert" className="text-sm text-danger">{t`Upcoming activity needs could not be loaded. Try again later.`}</p> : null}
    {shortages.data && !shortages.data.length ? <p className="text-sm text-muted">{t`Nothing planned is short. Upcoming events and bookings have enough stock.`}</p> : null}
    {shortages.data?.length ? <ul className="grid gap-2 text-sm">
      {shortages.data.map(row => <li key={`${row.subject_kind}-${row.subject_id}-${row.product_id}`}
        className="grid gap-1 rounded-lg border border-line p-3">
        <span className="font-semibold text-ink break-words">{row.product_name}</span>
        <span className="text-muted">
          {row.subject_kind === "event" && enabledModules.includes("events")
            ? <RouteLink className="font-semibold text-accent-ink underline" href={href(row)}>{row.subject_title}</RouteLink>
            : row.subject_kind === "booking" && enabledModules.includes("bookings")
              ? <RouteLink className="font-semibold text-accent-ink underline" href={href(row)}>{t`Booking: ${ph({ subjectTitle: row.subject_title })}`}</RouteLink>
              : row.subject_title}
          {" · "}{formatZonedDateTime(row.starts_at, spaceZone)}
        </span>
        <span className="tabular-nums">
          {row.shortage_quantity > 0
            ? t`Short by ${ph({ shortageQuantity: row.shortage_quantity })} (needs ${ph({ remainingPlanned: row.remaining_planned })}, ${ph({ availableQuantity: row.available_quantity })} in stock)`
            : t`Enough for this activity, but stock falls to the reorder level`}
          {row.replenishment_quantity > 0 ? <> · {t`Suggested reorder: ${ph({ replenishmentQuantity: row.replenishment_quantity })}`}</> : null}
        </span>
      </li>)}
    </ul> : null}
  </section>;
}
