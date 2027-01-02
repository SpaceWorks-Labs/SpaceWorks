import { formatCalendarDate, knownZone, localDateIn } from "../../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { MaintenanceMeterFields } from "./MaintenanceMeterFields";
import { useContext, useId, useState } from "react";

import { placeFieldErrors } from "../../../../lib/api/errors";
import { wireFieldErrors } from "../../fieldErrorWiring";

import { ConfirmDialog, EmptyState, ListRow, StatusPill } from "../../../../components/ui";
import {
  useCreateMaintenanceSchedule,
  useDeactivateMaintenanceSchedule,
  useUpdateMaintenanceSchedule,
  type MaintenanceSchedule,
  type ScheduleInput,
} from "./maintenanceApi";
import { StaffListContext } from "../../StaffListContext";
import { BoxArt } from "../../../../components/BoxSpinner";
import { NumberInput } from "../../../../components/ui/NumberInput";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

const inputOf = (schedule: MaintenanceSchedule): ScheduleInput => ({
  description: schedule.description,
  trigger: schedule.trigger, usage_hours: schedule.usage_hours, job_count: schedule.job_count,
  interval_days: schedule.interval_days,
  anchor: schedule.anchor ?? "completion",
  next_due: schedule.next_due,
  blocks_use: schedule.blocks_use ?? false,
});
const emptySchedule = (timeZone?: string): ScheduleInput => ({
  description: "",
  interval_days: 30,
  anchor: "completion",
  next_due: localDateIn(timeZone), // today in the space, the day its reminders count from (space-clock-r6 F2)
});
/** What a trigger hides keeps its saved value, so text refused in a hidden box is never sent, nor saved as "none" (review B-1). */
const sendable = (draft: ScheduleInput, saved: ScheduleInput): ScheduleInput => ({ ...draft,
  ...(!draft.trigger || draft.trigger === "days" ? { usage_hours: saved.usage_hours, job_count: saved.job_count } : {}),
  ...(draft.trigger === "usage" && Number.isNaN(draft.interval_days) ? { interval_days: saved.interval_days } : {}),
});

export function MaintenanceSchedules({
  makerspaceId, machineId, schedules, canEdit, retired, onComplete, metersEnabled = false,
}: {
  makerspaceId: number;
  metersEnabled?: boolean;
  machineId: number;
  schedules: MaintenanceSchedule[];
  canEdit: boolean;
  retired: boolean;
  onComplete: (schedule: MaintenanceSchedule) => void;
}) {
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [draft, setDraft] = useState<ScheduleInput>(() => emptySchedule(spaceZone));
  const [editing, setEditing] = useState<number | null>(null);
  const [editDraft, setEditDraft] = useState<ScheduleInput>(() => emptySchedule(spaceZone));
  const edited = schedules.find(row => row.id === editing);
  useUnsavedWork(JSON.stringify(draft) !== JSON.stringify(emptySchedule(spaceZone)) || Boolean(edited && JSON.stringify(editDraft) !== JSON.stringify(inputOf(edited))));
  const [deactivateId, setDeactivateId] = useState<number | null>(null);
  const create = useCreateMaintenanceSchedule(makerspaceId, machineId);
  const update = useUpdateMaintenanceSchedule(makerspaceId, machineId);
  const deactivate = useDeactivateMaintenanceSchedule(makerspaceId, machineId);
  const active = schedules.filter((row) => row.is_active);
  const inactive = schedules.filter((row) => !row.is_active);
  // UX-B: a 400 sits on the field it names in the form that sent it; anything else stays in the alert below.
  const errorIds = useId();
  const shown = ["description", "interval_days", "anchor", "next_due", ...(metersEnabled ? ["trigger", "usage_hours", "job_count"] : [])];
  const createPlaced = placeFieldErrors(create.error, shown);
  const updatePlaced = placeFieldErrors(update.error, shown);

  const fields = (
    value: ScheduleInput,
    change: (value: ScheduleInput) => void,
    descriptionLabel: string,
    wire: ReturnType<typeof wireFieldErrors>,
  ) => (
    <>
      <label className="eyebrow grid gap-1">
        {t`Description`}<input
          className="desk-input"
          aria-label={descriptionLabel}
          value={value.description}
          onChange={(event) => change({ ...value, description: event.target.value })}
          required
          {...wire("description").control}
        />{wire("description").message}
      </label>
      {/* persona-fx-machines F9: a usage-only schedule is judged by its meter, so no date inputs. */}
      {value.trigger !== "usage" ? <label className="eyebrow grid gap-1">
        {t`Interval (days)`}<NumberInput
          className="desk-input"
         
          min={1}
          value={value.interval_days}
          onChange={next => change({ ...value, interval_days: next })}
          required
          {...wire("interval_days").control}
        />{wire("interval_days").message}
      </label> : null}
      {metersEnabled ? <MaintenanceMeterFields value={value} change={change} wire={wire} /> : null}
      {value.trigger !== "usage" ? <><label className="eyebrow grid gap-1">
        {t`Recurrence anchor`}<select className="desk-input" value={value.anchor ?? "completion"} onChange={(event) => change({ ...value, anchor: event.target.value as ScheduleInput["anchor"] })} {...wire("anchor").control}>
          <option value="completion">{t`From completion date`}</option>
          <option value="calendar">{t`Fixed calendar (skip missed dates)`}</option>
        </select>{wire("anchor").message}
      </label>
      <label className="eyebrow grid gap-1">
        {t`Next due`}<input
          className="desk-input"
          type="date"
          value={value.next_due}
          onChange={(event) => change({ ...value, next_due: event.target.value })}
          required
          {...wire("next_due").control}
        />{wire("next_due").message}
      </label></> : null}
      <label className="flex min-h-11 items-center gap-2 text-sm sm:col-span-3">
        <input type="checkbox" checked={value.blocks_use ?? false} onChange={(event) => change({ ...value, blocks_use: event.target.checked })} />
        {t`Lock the machine out when overdue`}</label>
    </>
  );

  return (
    <section className="grid gap-3" aria-labelledby="maintenance-schedules-title">
      <h3 id="maintenance-schedules-title" className="title-section">
        {t`Maintenance schedules`}</h3>
      {!schedules.length ? (
        <EmptyState
          message={t`No maintenance schedules yet. Create the first recurring schedule.`}
        />
      ) : null}
      {[...active, ...inactive].map((schedule) => (
        <article key={schedule.id} className="grid gap-3">
          {editing === schedule.id ? (
            <form
              className="grid gap-2 sm:grid-cols-3"
              onSubmit={(event) => {
                event.preventDefault();
                update.mutate(
                  { id: schedule.id, input: sendable(editDraft, inputOf(schedule)) },
                  { onSuccess: () => setEditing(null) },
                );
              }}
            >
              {fields(editDraft, setEditDraft, t`Edit schedule description`, wireFieldErrors(updatePlaced.on, `${errorIds}-edit`))}
              <div className="flex flex-wrap gap-2 sm:col-span-3">
                <button className="desk-button-primary" type="submit" disabled={update.isPending}>
                  {update.isPending ? <><BoxArt size={16} mono />{t`Saving...`}</> : t`Save schedule`}
                </button>
                <button className="desk-button-ghost" type="button" onClick={() => setEditing(null)}>
                  {t`Cancel`}</button>
              </div>
            </form>
          ) : (
            <ListRow title={schedule.description} meta={<span>
                  {schedule.trigger !== "days" && schedule.trigger ? `${usageText(schedule)} ` : ""}
                  {schedule.trigger !== "usage" ? (schedule.anchor === "calendar" ? t`${plural(ph({ intervalDays: schedule.interval_days }), { one: "Every day", other: "Every # days" })} (fixed calendar) · ${ph({ nextDue: formatDate(schedule.next_due) })}` : t`${plural(ph({ intervalDays: schedule.interval_days }), { one: "Every day", other: "Every # days" })} (from completion) · ${ph({ nextDue: formatDate(schedule.next_due) })}`) : t`Resets when maintenance is completed.`}
                  {schedule.blocks_use ? <>{" · "}{t`Locks the machine when overdue`}</> : ""}
                </span>}
              right={<div className="flex flex-wrap items-center gap-2"><StatusPill
                label={schedule.overdue ? t`Maintenance due` : schedule.is_active ? schedule.trigger === "usage" ? t`Within usage threshold` : t`Due as scheduled` : t`Inactive`}
                tone={schedule.overdue ? "danger" : schedule.is_active ? "accent" : "neutral"} />
              {canEdit && schedule.is_active && !retired ? (
                <div className="flex flex-wrap gap-2">
                  <button className="desk-button-success" type="button" onClick={() => onComplete(schedule)}>
                    {t`Complete`}</button>
                  <button
                    className="desk-button-ghost"
                    type="button"
                    onClick={() => {
                      setEditDraft(inputOf(schedule));
                      setEditing(schedule.id);
                    }}
                  >
                    {t`Edit`}</button>
                  <button
                    className="desk-button-danger"
                    type="button"
                    disabled={deactivate.isPending}
                    onClick={() => setDeactivateId(schedule.id)}
                  >
                    {t`Deactivate`}</button>
                </div>
              ) : null}</div>} />
          )}
        </article>
      ))}
      {canEdit && !retired ? (
        <form
          className="grid gap-2 rounded-lg border border-line bg-surface p-3 sm:grid-cols-3"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate(sendable(draft, emptySchedule(spaceZone)), { onSuccess: () => setDraft(emptySchedule(spaceZone)) });
          }}
        >
          <h4 className="title-section sm:col-span-3">{t`New schedule`}</h4>
          {fields(draft, setDraft, t`New schedule description`, wireFieldErrors(createPlaced.on, `${errorIds}-new`))}
          <button className="desk-button-primary sm:col-span-3 sm:w-fit" type="submit" disabled={create.isPending}>
            {create.isPending ? <><BoxArt size={16} mono />{t`Creating...`}</> : t`Create schedule`}
          </button>
        </form>
      ) : null}
      {[createPlaced.general, updatePlaced.general, deactivate.error instanceof Error ? deactivate.error.message : ""].map((message, index) =>
        message ? <p key={index} role={index < 2 ? "alert" : undefined} className="text-sm text-danger">{message}</p> : null,
      )}
      <ConfirmDialog
        open={deactivateId !== null}
        title={t`Deactivate maintenance schedule?`}
        message={t`It stops creating due dates and reminders for this machine. Past maintenance logs are kept.`}
        confirmLabel={t`Deactivate schedule`}
        tone="danger"
        pending={deactivate.isPending} error={deactivate.error}
        onConfirm={() => {
          if (deactivateId !== null) {
            deactivate.mutate(deactivateId, { onSuccess: () => setDeactivateId(null) });
          }
        }}
        onCancel={() => setDeactivateId(null)}
      />
    </section>
  );
}

/** A usage threshold as one sentence, so a translator can order the words. */
function usageText({ usage_hours, job_count }: MaintenanceSchedule) {
  const hours = Number(usage_hours ?? 0), jobs = job_count ?? 0;
  if (hours && jobs) return t`Usage: ${plural(ph({ hours }), { one: "# hour", other: "# hours" })} or ${plural(ph({ jobs }), { one: "# job", other: "# jobs" })}.`;
  return hours ? t`Usage: ${plural(ph({ hours }), { one: "# hour", other: "# hours" })}.` : t`Usage: ${plural(ph({ jobs }), { one: "# job", other: "# jobs" })}.`;
}

function formatDate(value: string) {
  return formatCalendarDate(value);
}
