import { t } from "@lingui/core/macro";

import { useContext } from "react";
import { formatZonedDateTime } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";
import { bookingStatusLabel } from "../../bookings/bookingStatusLabel";
import { useCrossLink } from "../crossLinks/staffHref";
import type { ServiceStateResult } from "./repairsApi";

type Row = ServiceStateResult["affected_bookings"][number];

export function AffectedBookingRow({ row }: { row: Pick<Row, "id" | "starts_at" | "status"> }) {
  const zone = useContext(StaffListContext).makerspace?.timezone; // the space's clock (decision 2306)
  return <p className="text-sm">#{row.id} · {formatZonedDateTime(row.starts_at, zone)} ({bookingStatusLabel(row.status)})</p>;
}

/** What an outage just met: staff cancel or keep each booking themselves, from the Bookings tab. */
export function AffectedBookings({ bookings }: { bookings: Row[] }) {
  const href = useCrossLink()("bookings");
  if (!bookings.length) return null;
  return <div className="grid gap-1"><p className="font-semibold">{t`Bookings inside the outage`}</p>
    {bookings.map(row => <AffectedBookingRow key={row.id} row={row} />)}
    <p className="text-sm text-muted">{t`Their bookers were emailed. Cancel or keep each one from the Bookings tab.`}</p>
    {href ? <p><a className="text-sm text-accent-ink underline underline-offset-4" href={href}>{t`Open bookings`}</a></p> : null}
  </div>;
}
