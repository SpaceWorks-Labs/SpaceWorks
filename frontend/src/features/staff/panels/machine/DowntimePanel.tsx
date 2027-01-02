import { formatDate, formatDateTime, formatZonedDateTime, isoToWallTime, knownZone, typedInstant } from "../../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../../StaffListContext";

import { ErrorBlock, StatCard, StatusPill } from "../../../../components/ui";
import { localInputValue, useMachineDowntime, useMachineLockout, useUpdateDowntime, type DowntimePeriod } from "./machineDowntimeApi";
import { LogoLoader } from "../../../../components/LogoLoader";
import { BoxArt } from "../../../../components/BoxSpinner";
import { isRetryable } from "../../../../lib/api/errors";
import { DateBox } from "../../../../components/ui/DateBox";
import { LiveStatus } from "../../../../components/ui/LiveStatus";
import { useUnsavedForm } from "../../../../lib/unsavedWork";

const when = (iso: string | null) => iso ? formatDateTime(iso) : "";

/** Header badge: shown only while overdue blocking maintenance locks the machine out. */
export function LockoutBadge({ machineId }: { machineId: number }) {
  const lockout = useMachineLockout(machineId);
  return lockout.data?.locked ? <StatusPill tone="danger" label={t`Locked out`} /> : null;
}

/** Why a machine is blocked: the overdue schedules that lock it out (`blocks_use`). */
export function LockoutNotice({ machineId }: { machineId: number }) {
  const lockout = useMachineLockout(machineId);
  if (!lockout.data?.locked) return lockout.error ? <ErrorBlock error={lockout.error} resource={t`lockout state`} /> : null;
  return <section className="grid gap-2 rounded-xl border border-line bg-surface p-3" aria-label={t`Lockout`}>
    <StatusPill tone="danger" label={t`Locked out`} />
    <p className="text-sm">{t`Jobs cannot start on this machine until this overdue maintenance is done:`}</p>
    <ul className="grid gap-1 text-sm">{lockout.data.schedules.map(row => <li key={row.id}>{t`${ph({ description: row.description })} · due ${ph({ nextDue: formatDate(new Date(`${row.next_due}T00:00:00`)) })}`}</li>)}</ul>
  </section>;
}

/** What held the machine; an open period says so ("now"), except a safety tag-out, which reads the same either way. */
function periodLabel({ kind, ended_at }: DowntimePeriod) {
  if (kind === "tagout") return t`Tagged out`;
  if (kind === "offline") return ended_at ? t`Offline` : t`Offline now`;
  return ended_at ? t`Maintenance` : t`Maintenance now`;
}

/** Uptime, mean time to repair and the downtime periods (maintenance, offline and safety tag-outs), with the open period editable. */
export function DowntimePanel({ machineId, canEdit }: { machineId: number; canEdit: boolean }) {
  const downtime = useMachineDowntime(machineId);
  if (downtime.error) return <ErrorBlock error={downtime.error} resource={t`downtime`} onRetry={isRetryable(downtime.error) ? () => { void downtime.refetch(); } : undefined} />;
  if (!downtime.data) return downtime.isLoading ? <LogoLoader label={t`Loading downtime…`} size={48} className="min-h-16 py-3" /> : null;
  const { summary, periods } = downtime.data;
  return <section className="grid gap-3" aria-labelledby={`downtime-${machineId}`}>
    <h3 id={`downtime-${machineId}`} className="title-section">{t`Downtime`}</h3>
    <div className="grid gap-3 sm:grid-cols-2">
      <StatCard label={t`Uptime, last ${ph({ days: summary.days })} days`} value={`${summary.uptime_percent.toFixed(1)}%`} />
      <StatCard label={t`Average time to repair`} value={summary.mean_hours_to_repair === null ? t`No repairs yet` : t`${ph({ meanHoursToRepair: summary.mean_hours_to_repair.toFixed(1) })} h`} />
    </div>
    {!periods.length ? <p className="text-sm text-muted">{t`No downtime recorded.`}</p> : <ul className="grid gap-2">{periods.map(period =>
      <li key={period.id} className="grid gap-2 rounded-xl border border-line p-3">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill tone={period.ended_at ? "neutral" : "warn"} label={periodLabel(period)} />
          <span className="text-sm text-muted">{period.ended_at ? t`${ph({ start: when(period.started_at) })} to ${ph({ end: when(period.ended_at) })}` : when(period.started_at)}</span>
        </div>
        {!period.ended_at && canEdit ? <OpenPeriodForm key={period.id} machineId={machineId} period={period} /> : <>
          {period.reason ? <p className="text-sm">{period.reason}</p> : null}
          {period.expected_back_at && !period.ended_at ? <ExpectedBack at={period.expected_back_at} /> : null}
        </>}
      </li>)}</ul>}
  </section>;
}

/** When the machine is expected back is a promise to the space's members: on its clock (decision 2306). */
function ExpectedBack({ at }: { at: string }) {
  const zone = useContext(StaffListContext).makerspace?.timezone;
  return <p className="text-sm text-muted">{t`Expected back ${ph({ when: formatZonedDateTime(at, zone) })}`}</p>;
}

function OpenPeriodForm({ machineId, period }: { machineId: number; period: DowntimePeriod }) {
  const update = useUpdateDowntime(machineId);
  const [reason, setReason] = useState(period.reason);
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [loaded] = useState(() => spaceZone ? isoToWallTime(period.expected_back_at, spaceZone) : localInputValue(period.expected_back_at));
  const [back, setBack] = useState(loaded);
  const sent = useUnsavedForm([reason, back]);
  // Untouched, the stored moment is sent back as it is (decision 2339).
  const backAt = () => back === loaded ? period.expected_back_at ?? null : typedInstant(back, spaceZone);
  return <form className="grid gap-2 sm:grid-cols-2" onSubmit={event => { event.preventDefault();
    update.mutate({ reason: reason.trim(), expected_back_at: backAt() }, { onSuccess: sent }); }}>
    <label className="eyebrow grid gap-1">{t`Reason`}<input className="desk-input" maxLength={300} value={reason} onChange={event => { update.reset(); setReason(event.target.value); }} /></label>
    <label className="eyebrow grid gap-1">{spaceZone ? t`Expected back (space time, ${ph({ spaceZone })})` : t`Expected back`}<DateBox className="desk-input w-full min-w-0" type="datetime-local" value={back} onChange={event => { update.reset(); setBack(event.target.value); }} /></label>
    <button className="desk-button-primary w-fit" disabled={update.isPending}>{update.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save downtime`}</button>
    {update.isSuccess ? <LiveStatus className="self-center text-sm">{t`Saved.`}</LiveStatus> : null}
    {update.error ? <p role="alert" className="text-sm text-danger sm:col-span-2">{update.error.message}</p> : null}
  </form>;
}
