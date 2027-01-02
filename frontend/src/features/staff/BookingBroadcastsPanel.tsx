import { formatZonedDateTime, isoToWallTime, knownZone, typedInstant } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "./StaffListContext";
import { Card, ConfirmDialog, ErrorText, StatusBadge, PagePager } from "../../components/ui";
import { useBookingBroadcasts, type BookingCampaign } from "./bookingBroadcastsApi";
import { useOperationId } from "./eventProgramme/useOperationId";
import { opsStatusLabel } from "./opsPresentation";
import { LogoLoader } from "../../components/LogoLoader";
import { DateBox } from "../../components/ui/DateBox";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnitLimited } from "./units/unitLimit";
import { useUnsavedForm, useUnsavedWork } from "../../lib/unsavedWork";
import { useStepBackPage } from "../../lib/useStepBackPage";

const fieldLabel = "grid gap-1 text-sm font-semibold text-ink";
const stateLabels = (): Record<BookingCampaign["statuses"][number], string> => ({ confirmed: t`Confirmed`, pending: t`Pending` });
type Pending = { row: BookingCampaign; action: "queue" | "cancel" };
// The window picks future bookings of the space, so it is typed and shown on its clock (space-clock-r2 F4).
const when = (value: string, zone?: string) => formatZonedDateTime(value, zone);

/** P4-F3: sending is an irreversible mass email, so both actions name the broadcast and ask first. */
function confirmCopy({ row, action }: Pending, limited: boolean, zone?: string) {
  const subject = row.subject;
  const states = row.statuses.map((status) => stateLabels()[status]).join(", ");
  const from = when(row.window_start, zone);
  const to = when(row.window_end, zone);
  return action === "queue"
    ? { title: t`Send this broadcast?`, confirm: t`Send broadcast`,
      message: limited
        ? t({ id: "bookings.broadcasts.confirmOwnUnit", message: `“${ph({ subject })}” goes by email to every account of your unit with a ${ph({ states })} reservation starting between ${ph({ from })} and ${ph({ to })}. Accepted emails cannot be recalled.` })
        : t`“${ph({ subject })}” goes by email to every account with a ${ph({ states })} reservation starting between ${ph({ from })} and ${ph({ to })}. Accepted emails cannot be recalled.` }
    : { title: t`Cancel this broadcast?`, confirm: t`Cancel broadcast`,
      message: t`“${ph({ subject })}” stops sending. Emails already accepted for delivery cannot be recalled.` };
}

function localInput(date: Date, zone?: string) {
  return isoToWallTime(date.toISOString(), zone);
}

export function BookingBroadcastsPanel({ makerspaceId, spaceId }: { makerspaceId: number; spaceId: number }) {
  const [page, setPage] = useState(1);
  const limited = useUnitLimited(makerspaceId);
  const zone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  useUnsavedWork([subject, body].some(Boolean));
  const [start, setStart] = useState("");
  const [end, setEnd] = useState(() => localInput(new Date(Date.now() + 7 * 86400000), zone));
  const windowSent = useUnsavedForm([start, end]);
  const [statuses, setStatuses] = useState<BookingCampaign["statuses"]>(["confirmed"]);
  const [preview, setPreview] = useState<number | null>(null);
  const [confirming, setConfirming] = useState<Pending | null>(null);
  const operationId = useOperationId();
  const { history, compose, action } = useBookingBroadcasts(makerspaceId, spaceId, page);
  useStepBackPage(history, page, setPage);
  const error = history.error || compose.error || (confirming ? null : action.error);
  const copy = confirming ? confirmCopy(confirming, limited, zone) : null;
  return <section className="grid gap-4" aria-label={t`Booker broadcasts`}>
    <div><h2 className="title-panel">{t`Email upcoming bookers`}</h2>
      <p className="mt-1 text-sm text-muted">{t`One email per account with a matching future reservation. Verified email, requester settings, preferences and quiet hours apply. Accepted emails cannot be recalled.`}</p></div>
    {limited ? <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
      {t({ id: "bookings.broadcasts.ownUnit", message: "Your role is limited to one unit. What you write goes to bookers of your unit only, and you can send only your own drafts." })}</p> : null}
    <Card><form className="grid gap-4" onSubmit={(event) => {
      event.preventDefault();
      compose.mutate({ subject, body, statuses, window_start: typedInstant(start, zone) ?? new Date().toISOString(), window_end: typedInstant(end, zone) ?? "" },
        { onSuccess: () => { windowSent(); setSubject(""); setBody(""); setPage(1); } });
    }}>
      <label className={fieldLabel}>{t`Subject`}<input required maxLength={200} className="desk-input w-full min-w-0 font-normal" value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
      <label className={fieldLabel}>{t`Message`}<textarea required maxLength={10000} className="desk-input min-h-28 w-full min-w-0 font-normal" value={body} onChange={(event) => setBody(event.target.value)} /></label>
      <p className="text-xs text-muted [overflow-wrap:anywhere]">{t`Placeholders: ${ph({ nameToken: "{{ name }}" })}, ${ph({ resourceNameToken: "{{ resource_name }}" })}, ${ph({ bookingStartToken: "{{ booking_start }}" })}, ${ph({ bookingEndToken: "{{ booking_end }}" })}, ${ph({ bookingUrlToken: "{{ booking_url }}" })}. Booking links require sign-in. Times refer to the earliest matching reservation.`}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className={fieldLabel}>{zone ? t`Booking starts from (space time, ${ph({ zone })}; blank means now)` : t`Booking starts from (blank means now)`}<DateBox type="datetime-local" className="desk-input w-full min-w-0 font-normal" value={start} onChange={(event) => setStart(event.target.value)} /></label>
        <label className={fieldLabel}>{zone ? t`Booking starts before (space time, ${ph({ zone })})` : t`Booking starts before`}<DateBox required type="datetime-local" className="desk-input w-full min-w-0 font-normal" value={end} onChange={(event) => setEnd(event.target.value)} /></label>
      </div>
      <p className="text-xs text-muted">{zone ? t`Choose a future window ending within 366 days.` : t`Dates use your device timezone. Choose a future window ending within 366 days.`}</p>
      <fieldset className="grid min-w-0 gap-x-4 sm:grid-cols-3"><legend className="mb-1 text-sm font-semibold text-ink">{t`Reservation states`}</legend>
        {(["confirmed", "pending"] as const).map((status) => <label key={status} className="flex min-h-11 items-center gap-3 text-sm text-ink">
          <input type="checkbox" checked={statuses.includes(status)} onChange={(event) => setStatuses(event.target.checked ? [...statuses, status] : statuses.filter((value) => value !== status))} />{stateLabels()[status]}
        </label>)}
      </fieldset>
      <div className="flex justify-end"><button className="desk-button-primary" type="submit" disabled={compose.isPending || !statuses.length}>{compose.isPending ? t`Saving…` : t`Save draft`}</button></div>
    </form></Card>
    {history.isLoading ? <LiveStatus as="div" className="grid gap-3"><span className="sr-only">{t`Loading broadcasts…`}</span><LogoLoader size={48} className="min-h-20 py-3" /><LogoLoader size={48} className="min-h-20 py-3" /></LiveStatus> : null}
    {error ? <ErrorText message={error.message} /> : null}
    {history.data?.results.length ? <ul className="grid gap-3" aria-label={t`Sent and draft broadcasts`}>{history.data.results.map((row) => <li key={row.id} className="grid min-w-0 gap-3 rounded-2xl border border-line bg-panel p-4">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2"><p className="title-section min-w-0 break-words">{row.subject}</p><StatusBadge status={row.status} label={opsStatusLabel(row.status)} /></div>
      <p className="text-xs text-muted">{when(row.window_start, zone)} – {when(row.window_end, zone)} · {row.statuses.map((status) => stateLabels()[status]).join(", ")}</p>
      <div className="flex flex-wrap gap-2"><button type="button" className="desk-button" aria-expanded={preview === row.id} onClick={() => setPreview(preview === row.id ? null : row.id)}>{t`Preview message`}</button>
        {row.status === "draft" ? <button type="button" className="desk-button-primary" disabled={action.isPending} onClick={() => { action.reset(); setConfirming({ row, action: "queue" }); }}>{t`Send broadcast`}</button> : null}
        {["draft", "queued", "sending"].includes(row.status) ? <button type="button" className="desk-button-danger-outline" disabled={action.isPending} onClick={() => { action.reset(); setConfirming({ row, action: "cancel" }); }}>{t`Cancel broadcast`}</button> : null}
      </div>
      {preview === row.id ? <div className="whitespace-pre-wrap rounded-control border border-line bg-surface p-3 text-sm text-ink [overflow-wrap:anywhere]"><p className="mb-2 text-muted">{t`Placeholders use current account and reservation data at delivery.`}</p>{row.body}</div> : null}
    </li>)}</ul> : null}
    {history.data?.count === 0 ? <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-muted">{t`No broadcasts yet.`}</p> : null}
    <PagePager page={page} setPage={setPage} count={history.data?.count} next={history.data?.next} />
    <ConfirmDialog open={confirming !== null} title={copy?.title ?? ""} message={copy?.message ?? ""} confirmLabel={copy?.confirm}
      cancelLabel={t`Keep it`} tone="danger" pending={action.isPending} error={action.error}
      onCancel={() => setConfirming(null)} onConfirm={() => {
        if (!confirming) return;
        const input = { id: confirming.row.id, action: confirming.action };
        action.mutate({ ...input, operation: operationId(input) }, { onSuccess: () => setConfirming(null) });
      }} />
  </section>;
}
