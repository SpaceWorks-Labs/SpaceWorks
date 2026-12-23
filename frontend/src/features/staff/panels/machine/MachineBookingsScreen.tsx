import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ListLayout } from "../../../../components/layouts";
import { ListRow, Pagination, StatusPill } from "../../../../components/ui";
import { staffRequest } from "../../../../lib/api";
import { formatDateTime } from "../../../../lib/format";
import { bookingStatusLabel } from "../../../bookings/bookingStatusLabel";
import { opsQueryState } from "../../opsPresentation";

export type MachineBookingRow = { id: number; machine_id: number; machine_name: string; member_name: string;
  starts_at: string; ends_at: string; status: string };

const PAGE_SIZE = 50;

export function MachineBookingsScreen({ makerspaceId, onBack }: { makerspaceId: number; onBack: () => void }) {
  const [page, setPage] = useState(1);
  const bookings = useQuery({ queryKey: ["machine-bookings", makerspaceId, page], retry: false,
    placeholderData: keepPreviousData,
    queryFn: ({ signal }) => staffRequest<{ count: number; results: MachineBookingRow[] }>(
      `/admin/makerspaces/${makerspaceId}/machine-bookings?page=${page}`, { signal }) });
  const rows = bookings.data?.results ?? [];
  return <ListLayout header={{ title: t`Machine-time bookings`, secondary: { label: t`All machines`, onClick: onBack } }}
    state={opsQueryState(bookings, "bookings")} isEmpty={!rows.length} empty={{ message: t`No machine-time bookings.` }}
    body={{ kind: "rows", rows: <>
      {rows.map(row => <ListRow key={row.id} title={row.machine_name}
        meta={[row.member_name || t`Booking #${ph({ id: row.id })}`, formatDateTime(row.starts_at), formatDateTime(row.ends_at)].join(" · ")}
        right={<StatusPill tone={row.status === "confirmed" ? "success" : "neutral"} label={bookingStatusLabel(row.status)} />} />)}
      {bookings.data ? <Pagination page={page} onChange={setPage} count={bookings.data.count} pageSize={PAGE_SIZE}
        totalPages={Math.ceil(bookings.data.count / PAGE_SIZE)} disabled={bookings.isFetching} /> : null}
    </> }} />;
}
