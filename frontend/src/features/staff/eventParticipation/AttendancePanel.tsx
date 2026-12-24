import { useContext } from "react";
import { formatDateTime } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { ActionControl, Card, ErrorBlock, ErrorText, Metric } from "../../../components/ui";
import { EventTimeZone } from "../../events/EventTimeInput";
import { useStaffCommand, useStaffQuery, type AttendanceSummary, type Switches } from "./api";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnitLimited } from "../units/unitLimit";

/**
 * "Are you still coming?" (X43). Staff send it from here; nothing sends it automatically, and
 * the server asks nobody twice within 12 hours, and staff limited to one unit reach that unit only. With "free the place on No" on, a No on a
 * free place releases it to the waitlist; a paid place is cancelled under the refund policy and
 * any refund waits for staff approval. Seats from multi-ticket orders are left to staff.
 */
export function AttendancePanel({ eventId, makerspaceId, canConfigure }: { eventId: number; makerspaceId: number; canConfigure: boolean }) {
  const summary = useStaffQuery<AttendanceSummary>(eventId, "/attendance-confirmation/");
  const switches = useStaffQuery<Switches>(eventId, "/participation-settings/");
  const send = useStaffCommand<AttendanceSummary>(eventId), save = useStaffCommand<Switches>(eventId);
  const data = summary.data, nextAt = data?.next_send_at ? new Date(data.next_send_at) : null;
  const waiting = nextAt !== null && nextAt.getTime() > Date.now();
  const timeZone = useContext(EventTimeZone);
  const unitOnly = useUnitLimited(makerspaceId);
  const error = send.error ?? save.error;
  return <section className="grid gap-4" aria-labelledby="attendance-heading">
    <header className="grid gap-1">
      <h3 id="attendance-heading" className="text-lg font-semibold text-ink">{t`Are you still coming?`}</h3>
      <p className="text-sm text-muted">{t`Ask registered people to confirm. Replies show in the guest list, at the desk and in the export.`}</p>
      {unitOnly ? <p role="note" className="text-sm text-muted">{t({ id: "events.attendance.unitOnly", message: "Your role is limited to one unit, so the email goes to your unit's people only. The numbers below count everyone at the event." })}</p> : null}
    </header>
    {error ? <ErrorText message={error.message} /> : null}
    <ErrorBlock error={summary.error ?? switches.error} onRetry={() => { void summary.refetch(); void switches.refetch(); }} />
    {data ? <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Metric label={t`Asked`} value={data.asked} /><Metric label={t`Still coming`} value={data.yes} />
      <Metric label={t`Not coming`} value={data.no} /><Metric label={t`No answer yet`} value={data.pending} />
    </div> : summary.error ? null : <LogoLoader label={t`Loading replies…`} size={48} className="min-h-16 py-3" />}
    {data && (data.released || data.left_to_staff) ? <p className="text-sm text-muted">
      {data.left_to_staff
        ? plural(ph({ released: data.released }), { one: `# place released; ${ph({ leftToStaff: data.left_to_staff })} from group orders left for you to handle.`, other: `# places released; ${ph({ leftToStaff: data.left_to_staff })} from group orders left for you to handle.` })
        : plural(ph({ released: data.released }), { one: "# place released.", other: "# places released." })}</p> : null}
    <Card><div className="flex flex-wrap items-center gap-2">
      <ActionControl action={{ label: t`Ask everyone not yet asked`, disabled: !data || send.isPending || waiting,
        confirm: { title: t`Ask everyone who was not asked yet?`, message: t({ id: "events.attendance.askConfirm", message: "Each of them gets an email asking if they still come. It cannot be recalled, and nobody is asked again within 12 hours." }), confirmLabel: t`Send the question` },
        onClick: () => send.mutate({ suffix: "/attendance-confirmation/", body: { kind: "confirmation" } }) }} />
      <ActionControl action={{ label: t`Remind people who have not answered`, disabled: send.isPending || waiting || !data?.asked,
        confirm: { title: t`Send a reminder?`, message: unitOnly ? t({ id: "events.attendance.remindUnit", message: "People of your unit who have not answered get another email. It cannot be recalled." }) : plural(ph({ pending: data?.pending ?? 0 }), { one: "# person who has not answered gets another email. It cannot be recalled.", other: "# people who have not answered get another email. It cannot be recalled." }), confirmLabel: t`Send the reminder` },
        onClick: () => send.mutate({ suffix: "/attendance-confirmation/", body: { kind: "reminder" } }) }} />
      {waiting ? <LiveStatus className="text-sm text-muted">{t`The next email can go out after ${ph({ nextAt: formatDateTime(nextAt!, { dateStyle: "medium", timeStyle: "short", timeZone }) })}.`}</LiveStatus> : null}
    </div></Card>
    {canConfigure && switches.data ? <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={switches.data.attendance_free_on_no} disabled={save.isPending}
        onChange={e => save.mutate({ suffix: "/participation-settings/", method: "PATCH", body: { attendance_free_on_no: e.target.checked } })} />
      {t`Free the place when someone answers No (paid places open a refund case for you to approve)`}</label> : null}
  </section>;
}
