import { t } from "@lingui/core/macro";
import { SelectedReportPanel as Panel } from "./OperationsReportSelection";
import { BarChart, DataState, ReportTable, StatCards } from "./OperationsReportsParts";

import { groupReportByMakerspace, sum, useFablabReport, type BookingUtilizationRow, type FablabPanelProps, type ReportResponse } from "./operationsReportsFablabApi";
import { isRetryable } from "../../../lib/api/errors";

export function OperationsReportsBookings(props: FablabPanelProps) {
  const query = useFablabReport<BookingUtilizationRow>("booking-utilization", props);
  if (!props.enabled) return <Panel title={t`Bookings`}><p className="text-sm text-muted">{t`Module disabled`}</p></Panel>;
  const rows = query.data?.typed_rows ?? [];
  const groups = groupReportByMakerspace(query.data);
  return (
    <Panel title={t`Bookable Space utilization`}>
      <p className="text-xs text-muted">{t`Utilization requires both date bounds and measures calendar reservation occupancy, not physical presence.`}</p>
      <DataState loading={query.isLoading} error={query.error} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} empty={!rows.length}>
        {props.aggregate ? <div className="mt-4 space-y-6">{groups.map((group) => (
          <section key={group.makerspaceId} className="rounded-md border border-line p-4">
            <h4 className="eyebrow">{props.makerspaceName(group.makerspaceId)}</h4>
            <BookingUtilizationSummary rows={group.rows} data={group.data} />
          </section>
        ))}</div> : <BookingUtilizationSummary rows={rows} data={query.data} />}
      </DataState>
    </Panel>
  );
}

export function BookingUtilizationSummary({ rows, data }: { rows: BookingUtilizationRow[]; data?: ReportResponse<BookingUtilizationRow> }) {
  return <>
    <StatCards stats={[["Reserved hours", sum(rows, "reserved_hours")], ["Completed hours", sum(rows, "completed_hours")], ["Upcoming", sum(rows, "upcoming")], ["No-shows", sum(rows, "no_show")]]} />
    <div className="mt-4 grid gap-4 lg:grid-cols-2">
      <BarChart rows={rows.filter((row) => row.reservation_utilization_percent !== null).map((row) => ({ label: row.space_name, value: row.reservation_utilization_percent ?? 0 }))} valueLabel={t`% reserved`} />
      <BarChart rows={rows.filter((row) => row.no_show_rate_percent !== null).map((row) => ({ label: row.space_name, value: row.no_show_rate_percent ?? 0 }))} valueLabel="% no-show" />
    </div>
    <ReportTable data={data} />
  </>;
}
