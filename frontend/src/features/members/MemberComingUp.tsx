import { ph, plural, t } from "@lingui/core/macro";
import { useSearchParams } from "react-router-dom";
import { EmptyState, ListRow, SegmentedControl, StatusPill } from "../../components/ui";
import { formatZonedDateTime } from "../../lib/format";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { bookingStatusLabel } from "../bookings/bookingStatusLabel";
import type { MemberActivity } from "./MemberActivity";
import { registrationStatusLabel } from "./registrationLabels";
import { WokuPose } from "../../components/delight/WokuPose";

type Kind = "loans" | "bookings" | "events";
type Entry = { kind: Kind; key: string; title: string; at: string; /** An event's own zone; loans and bookings use the space's. */ timeZone?: string; status: { label: string; tone: "danger" | "warn" | "info" | "success" } };

const SHOWN = 8;
/** Registrations that still mean "you are going" (or may be: a waitlist place or a pending approval). */
const GOING = new Set(["registered", "waitlisted", "pending_approval"]);

/**
 * DEEP-UX-6: one "Coming up" list on the member Home. A member's loans due back, upcoming bookings and
 * event registrations used to live on three tabs, so "what do I have on?" meant visiting each. This merges
 * them by date from the activity payload Home already loads (no extra request). Each kind appears only
 * when its module is on; the kind filter is kept in the URL (`?coming=`) so a refresh or back keeps it.
 */
export function MemberComingUp({ activity, modules, memberBase, now = Date.now(), timeZone }: {
  activity: MemberActivity; modules: string[]; memberBase: string; now?: number;
  /** The space's zone: due times and bookings read on its clock, named when it is not the reader's (decision 2306).
   *  An event reads on its own clock, always named (screens-01a-r4 F1). */
  timeZone?: string;
}) {
  const [params, setParams] = useSearchParams();
  const entries = comingUp(activity, modules, now);
  const kinds = (["loans", "bookings", "events"] as const).filter(kind => entries.some(entry => entry.kind === kind));
  const requested = params.get("coming");
  const filter = kinds.some(kind => kind === requested) ? requested as Kind : "all";
  const shown = entries.filter(entry => filter === "all" || entry.kind === filter);
  const labels: Record<Kind, string> = { loans: t`Loans`, bookings: t`Bookings`, events: t`Events` };
  const choose = (value: string) => setParams(current => {
    const next = new URLSearchParams(current);
    if (value === "all") next.delete("coming"); else next.set("coming", value);
    return next;
  }, { replace: true });
  return <section aria-labelledby="member-coming-up" className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 id="member-coming-up" className="title-panel">{t`Coming up`}</h2>
      {kinds.length > 1 ? <SegmentedControl label={t`Show in Coming up`} value={filter} onChange={choose}
        options={[{ value: "all", label: t`All` }, ...kinds.map(kind => ({ value: kind, label: labels[kind] }))]} /> : null}
    </div>
    {/* The borrower's own page: the only place "overdue" may show. */}
    {activity.active_hardware_loans.some(loan => loan.overdue) && entries.some(entry => entry.kind === "loans") ? <WokuPose pose="overdue" size={96} /> : null}
    {shown.length ? <ul className="grid gap-2">{shown.slice(0, SHOWN).map(entry => <li key={entry.key}>
      <ListRow title={entry.title} identity={{ kind: "date", date: entry.at, timeZone: entry.timeZone ?? timeZone }} href={`${memberBase}/${entry.kind}`}
        meta={`${labels[entry.kind]} · ${entry.timeZone ? formatEventDateTime(entry.at, entry.timeZone) : formatZonedDateTime(entry.at, timeZone)}`}
        right={<StatusPill label={entry.status.label} tone={entry.status.tone} />} />
    </li>)}</ul> : <EmptyState mascot={<WokuPose pose="nothing-here" />} message={t`Nothing coming up. Loans you borrow, rooms you book and events you register for will show here by date.`} />}
    {shown.length > SHOWN ? <p className="text-sm text-muted">{plural(ph({ shownCount: shown.length - SHOWN }), {
      one: "# more is on its own tab.", other: "# more are on their own tabs." })}</p> : null}
  </section>;
}

/** Date-ordered, overdue loans first by their (past) due date; ended or cancelled rows are left out. */
export function comingUp(activity: MemberActivity, modules: string[], now: number): Entry[] {
  const out: Entry[] = [];
  // Every loan here is still out, so its due date stays even while lending is switched off (decision 2403).
  for (const loan of activity.active_hardware_loans) {
    if (!loan.due_at) continue;
    out.push({ kind: "loans", key: `loan:${loan.request_id ?? loan.label}:${loan.checked_out_at}`, title: t`Return ${ph({ loanLabel: loan.label })}`, at: loan.due_at,
      status: loan.overdue ? { label: t`Overdue`, tone: "danger" } : { label: t`Due back`, tone: "info" } });
  }
  if (modules.includes("bookings")) for (const [index, booking] of (activity.bookings?.upcoming ?? []).entries()) {
    if (new Date(booking.ends_at).getTime() < now) continue;
    out.push({ kind: "bookings", key: `booking:${index}:${booking.starts_at}`, title: booking.space_name, at: booking.starts_at,
      status: { label: bookingStatusLabel(booking.status), tone: booking.status === "confirmed" ? "success" : "warn" } });
  }
  if (modules.includes("events")) for (const row of activity.event_registrations ?? []) {
    if (!GOING.has(row.status) || new Date(row.ends_at ?? row.starts_at).getTime() < now) continue;
    out.push({ kind: "events", key: `event:${row.registration_id}`, title: row.event_title, at: row.starts_at, timeZone: row.timezone_name || undefined,
      status: { label: registrationStatusLabel(row.status), tone: row.status === "registered" ? "success" : "warn" } });
  }
  return out.sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
}
