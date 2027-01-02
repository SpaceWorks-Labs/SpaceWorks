import { QueryErrors } from "../../components/ui/QueryErrors";
import { formatZonedDateTime, knownZone } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";

import { ConfirmDialog, ErrorBlock, ListRow, OverflowMenu, Pagination, SearchField, SegmentedControl, StatusBadge, Tabs } from "../../components/ui";
import { QueryContent } from "../../components/layouts/LayoutFrame";
import { opsQueryState, opsStatusLabel } from "./opsPresentation";
import type { PickerOption } from "./AsyncSearchPicker";
import { BookableSpacePicker } from "./BookableSpacePicker";
import { BookingDecisionDialog } from "./BookingDecisionDialog";
import { useBookingQueue, type QueuePage, type QueueStatus, type QueueWindow } from "./bookingQueueApi";
import { useBookableSpaces, useBookingAction, type Booking, type BookingAction } from "./bookingsApi";
import { RequestedPrice } from "./pricing/RequestedPrice";
import { linkedEventText } from "./BookingAgenda";
import { BulkDecisionBar } from "./bulk/BulkDecisionBar";
import { useCrossLink } from "./crossLinks/staffHref";
import { StaffListContext } from "./StaffListContext";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useQueryClient } from "@tanstack/react-query";
import { bookingRefusalError } from "../bookings/bookingRefusals";
import { bookingReasonText } from "../bookings/bookingReasons";
import { useStepBackPage } from "../../lib/useStepBackPage";

const statusOptions = (): { value: QueueStatus; label: string }[] => [
  { value: "pending", label: t`Awaiting review` }, { value: "confirmed", label: t`Confirmed` },
  { value: "rejected", label: t`Rejected` }, { value: "cancelled", label: t`Cancelled` },
  // BK1: finished and missed bookings were reachable only per room.
  { value: "completed", label: t`Completed` }, { value: "no_show", label: t`No-show` }, { value: "all", label: t`All` },
];
const windowOptions = (): { value: QueueWindow; label: string }[] => [
  { value: "", label: t`Any time` }, { value: "today", label: t`Today` }, { value: "upcoming", label: t`Upcoming` }, { value: "past", label: t`Past` },
];

/** Tab badges from the server's per-status counts; `all` is their sum. Missing counts show no badge. */
export function queueTabs(counts: QueuePage["status_counts"]) {
  const total = counts ? Object.values(counts).reduce((sum, value) => sum + (value ?? 0), 0) : undefined;
  return statusOptions().map(option => ({ key: option.value, label: option.label,
    count: option.value === "all" ? total : counts?.[option.value] }));
}

/** On the space's clock, named when it is not the reader's (decision 2306). */
function when(booking: Booking, zone?: string) {
  return `${formatZonedDateTime(booking.starts_at, zone)} – ${formatZonedDateTime(booking.ends_at, zone)}`;
}

type Finish = { booking: Booking; action: Extract<BookingAction, "complete" | "no-show"> };

/**
 * The Requests queue (DEEP-UX-4): status queues with counts, a time window (confirmed bookings
 * open on Upcoming, soonest first), search by booking number or member, and a room filter. Each
 * row carries its next action: approve/reject a request, complete or mark a no-show once over.
 */
export function BookingQueuePanel({ makerspaceId, status, onStatus, onOpenBooking }: {
  makerspaceId: number; status: QueueStatus; onStatus: (status: QueueStatus) => void;
  onOpenBooking: (booking: Booking) => void;
}) {
  const [page, setPage] = useState(1);
  const zone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [spaceChoice, setSpaceChoice] = useState<PickerOption | null>(null);
  const space = spaceChoice?.id ?? 0;
  const [search, setSearch] = useState("");
  // Until someone picks a window, confirmed bookings open on what is still to come.
  const [chosenWindow, setChosenWindow] = useState<QueueWindow | null>(null);
  const timeWindow = chosenWindow ?? (status === "confirmed" ? "upcoming" : "");
  const q = useDebouncedValue(search.trim(), 300);
  const queue = useBookingQueue(makerspaceId, { status, page, space: space || undefined, window: timeWindow, q });
  useStepBackPage(queue, page, setPage);
  const spaces = useBookableSpaces(makerspaceId);
  const action = useBookingAction(makerspaceId);
  const link = useCrossLink();
  const [rejecting, setRejecting] = useState<Booking | null>(null);
  const [finishing, setFinishing] = useState<Finish | null>(null);
  const [actingOn, setActingOn] = useState<number | null>(null);
  const approve = (booking: Booking) => { setActingOn(booking.id); action.mutate({ bookingId: booking.id, action: "approve" }, { onSettled: () => setActingOn(null) }); };
  const data = queue.data;
  const queryClient = useQueryClient();
  const narrowed = Boolean(search.trim() || space || chosenWindow);
  const over = (booking: Booking) => new Date(booking.ends_at).getTime() < Date.now();
  return <><QueryErrors queries={[spaces]} />{(
    <section aria-labelledby="booking-queue-title" className="grid gap-4">
      <div>
        <h2 id="booking-queue-title" className="title-panel">{t`Requests `}<span className="tabular-nums">({data?.count ?? 0})</span></h2>
        <p className="mt-1 text-sm text-muted">{t`Approve or decline booking requests across all your spaces. Requesters are notified either way.`}</p>
      </div>
      <Tabs label={t`Request status`} tabs={queueTabs(data?.status_counts)} activeKey={status}
        onChange={value => { onStatus(value as QueueStatus); setPage(1); }}>
      <div className="grid gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <SegmentedControl label={t`When`} value={timeWindow} options={windowOptions()} onChange={value => { setChosenWindow(value as QueueWindow); setPage(1); }} />
        <label className="grid min-w-0 flex-1 gap-1 text-sm sm:max-w-xs">{t`Booking number or member`}
          <SearchField className="desk-input w-full min-w-0" value={search} maxLength={80} onChange={event => { setSearch(event.target.value); setPage(1); }} /></label>
        {spaceChoice || (spaces.data?.count ?? 0) > 1 ? <div className="min-w-0 flex-1 text-sm sm:max-w-xs">
          <BookableSpacePicker makerspaceId={makerspaceId} label={t`Space`} placeholder={t`All your spaces`}
            value={spaceChoice} onChange={next => { setSpaceChoice(next); setPage(1); }} /></div> : null}
        {narrowed ? <button type="button" className="desk-button-ghost min-h-11" onClick={() => { setSearch(""); setSpaceChoice(null); setChosenWindow(null); setPage(1); }}>{t`Clear filters`}</button> : null}
      </div>
      {action.error && !rejecting && !finishing ? <ErrorBlock error={bookingRefusalError(action.error) ?? action.error} /> : null}
      {/* Decision 242 / U5: approve or reject this page's waiting requests together (all or nothing). */}
      {status === "pending" ? <BulkDecisionBar title={t`Decide several booking requests`}
        rows={(data?.results ?? []).filter(booking => booking.status === "pending").map(booking => ({ id: booking.id, label: `${booking.name} · ${booking.space_name ?? t`Space`} · ${when(booking, zone)}` }))}
        decisions={[{ key: "approve", label: t`Approve` }, { key: "reject", label: t`Reject`, needsReason: true, danger: true }]}
        path={decision => `/admin/bulk/bookings/${decision}`}
        onDone={() => { void queryClient.invalidateQueries({ queryKey: ["booking-queue"] }); void queryClient.invalidateQueries({ queryKey: ["booking-space"] }); void queryClient.invalidateQueries({ queryKey: ["dashboard", makerspaceId] }); }} /> : null}
      <QueryContent state={opsQueryState(queue, "booking requests")} isEmpty={data?.results.length === 0}
        empty={{ message: status === "pending" && !narrowed ? t`Nothing to review. New booking requests appear here.` : t`No bookings match this filter.` }}>
        <ul className="grid gap-3">
          {data?.results.map(booking => {
            const memberHref = booking.member_id ? link("members", { member: booking.member_id }) : undefined;
            return <li key={booking.id}>
              <ListRow title={booking.name} identity={{ kind: "date", date: booking.starts_at, timeZone: zone }}
                meta={<>{booking.space_name ?? t`Space`} · {when(booking, zone)} · <span className="tabular-nums">#{booking.id}</span>
                  {booking.linked_event ? <span className="mt-1 block font-medium text-ink">{linkedEventText(booking.linked_event)}</span> : null}
                  {booking.is_house ? <span className="mt-1 block">{t`House booking (no member, no charge)`}</span> : null}
                  {booking.organization_name ? <span className="mt-1 block">{t`For organization: ${ph({ organizationName: booking.organization_name })}`}</span> : null}
                  {booking.decision_reason ? <span className="mt-1 block">{t`Reason: ${ph({ decisionReason: bookingReasonText(booking.decision_reason) })}`}</span> : null}
                  {booking.open_issue_id ? <span className="mt-1 block font-medium text-danger">{t`Issue reported at check-out`}</span> : null}
                  <RequestedPrice booking={booking} /></>}
                onClick={() => onOpenBooking(booking)}
                right={<div className="flex flex-wrap items-center justify-end gap-2">
                  <StatusBadge status={booking.status} label={opsStatusLabel(booking.status)} />
                  {booking.status === "pending" ? <>
                    <button type="button" className="desk-button-brand min-h-11" disabled={action.isPending /* P4-F10: one approval at a time */}
                      onClick={() => approve(booking)}>{action.isPending && actingOn === booking.id ? t`Approving…` : t`Approve`}</button>
                    <OverflowMenu label={t`More actions for ${ph({ bookingName: booking.name })}`} actions={[
                      { label: t`Reject with reason`, tone: "danger", onClick: () => setRejecting(booking) },
                      { label: t`Open in space`, onClick: () => onOpenBooking(booking) },
                      ...(memberHref ? [{ label: t`Member activity`, href: memberHref }] : []),
                    ]} />
                  </> : <>
                    <button type="button" className="desk-button-ghost min-h-11" onClick={() => onOpenBooking(booking)}>{t`Open`}</button>
                    {booking.status === "confirmed" && over(booking) || memberHref ? <OverflowMenu label={t`More actions for ${ph({ bookingName: booking.name })}`} actions={[
                      ...(booking.status === "confirmed" && over(booking) ? [
                        { label: t`Mark completed`, onClick: () => setFinishing({ booking, action: "complete" }) },
                        { label: t`Mark no-show`, tone: "danger" as const, onClick: () => setFinishing({ booking, action: "no-show" }) },
                      ] : []),
                      ...(memberHref ? [{ label: t`Member activity`, href: memberHref }] : []),
                    ]} /> : null}
                  </>}
                </div>} />
            </li>;
          })}
        </ul>
        {data && data.count > 24 ? <Pagination page={page} pageSize={24} count={data.count} totalPages={Math.ceil(data.count / 24)} onChange={setPage} /> : null}
      </QueryContent>
      </div>
      </Tabs>
      <BookingDecisionDialog key={rejecting?.id ?? "none"} open={rejecting !== null} action="reject" bookerName={rejecting?.name ?? ""}
        // UI-EDIT-A: a refused decision stays open with its reason and the refusal inside the dialog.
        pending={action.isPending} error={action.error} onCancel={() => { setRejecting(null); action.reset(); }}
        onConfirm={reason => rejecting && action.mutate({ bookingId: rejecting.id, action: "reject", reason }, { onSuccess: () => setRejecting(null) })} />
      <ConfirmDialog open={finishing !== null} pending={action.isPending} tone={finishing?.action === "no-show" ? "danger" : undefined}
        title={finishing?.action === "no-show" ? t`Mark ${ph({ bookingName: finishing.booking.name })} as a no-show?` : t`Mark this booking completed?`}
        message={finishing?.action === "no-show" ? t`Use this when the booker never arrived.` : t`Closes the booking as used.`}
        confirmLabel={finishing?.action === "no-show" ? t`Mark no-show` : t`Mark completed`} error={action.error} onCancel={() => { setFinishing(null); action.reset(); }}
        onConfirm={() => finishing && action.mutate({ bookingId: finishing.booking.id, action: finishing.action }, { onSuccess: () => setFinishing(null) })} />
    </section>
  )}</>;
}
