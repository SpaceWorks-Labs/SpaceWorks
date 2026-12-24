import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useId, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { EventTicketTemplates } from "./EventTicketTemplates";
import { CustomFormBuilder } from "../forms/CustomFormBuilder";
import { AudienceOptions } from "./EventAudienceOptions";
import type { EventSeries, EventSeriesPayload } from "./eventSeriesApi";
import { useStaffChargesOn } from "./useStaffChargesOn";
import { fieldErrors } from "../../lib/api/errors";
import { WEEKDAYS, timeZoneChoices, toggleWeekday, untilLocalDate, untilValue, weekdayLabels } from "./eventSeriesRecurrence";
import { ConfirmDialog } from "../../components/ui";
import { isoToWallTime, wallTimeToIso } from "../../lib/format";
import { NumberInput } from "../../components/ui/NumberInput";

export type SeriesFormValues = EventSeriesPayload & {
  frequency: string;
  interval: number;
  byday: string;
  /** Persona F1: a series ends never, after `count` dates or on the local date `until`; unset keeps the rule's own COUNT/UNTIL. */
  ends?: "never" | "count" | "until";
  count: number;
  until: string;
};

const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** F8: the space's own zone from the session's cached makerspace list (never fetched here), else the browser's. */
export function useStaffSpaceZone(makerspaceId: number) {
  const spaces = useContext(QueryClientContext)?.getQueryData<{ id: number; timezone?: string }[]>(["staff", "makerspaces"]);
  return (Array.isArray(spaces) ? spaces.find(row => row.id === makerspaceId)?.timezone : undefined) || browserZone();
}

// An empty zone is filled by the caller with the space's zone (useStaffSpaceZone).
export const emptySeriesForm: SeriesFormValues = {
  title: "", description: "", location: "", location_kind: "other", custom_form: null,
  registration_audience: "members", ticket_types: [],
  capacity: 0, payment_amount: "0.00", registration_requires_approval: false,
  registration_cutoff_lead_minutes: null, is_public: false,
  cancellation_cutoff_hours: null,
  recurrence_timezone: "", dtstart_local_date: "", dtstart_local_time: "",
  recurrence_rule: "FREQ=WEEKLY;INTERVAL=1", duration_minutes: 60,
  frequency: "WEEKLY", interval: 1, byday: "", count: 4, until: "",
};

function recurrenceParts(rule: string) {
  return new Map(rule.trim().toUpperCase().replace(/^RRULE:/, "").split(";")
    .map(part => part.split("=", 2) as [string, string]));
}

export function valuesForSeries(series: EventSeries): SeriesFormValues {
  const parts = recurrenceParts(series.recurrence_rule);
  const until = parts.get("UNTIL");
  return {
    ...series, ticket_types: undefined,
    frequency: parts.get("FREQ") || "WEEKLY",
    interval: Number(parts.get("INTERVAL") || 1),
    byday: parts.get("BYDAY") || "",
    ends: parts.has("COUNT") ? "count" : until ? "until" : "never",
    count: Number(parts.get("COUNT")) || 4,
    until: until ? untilLocalDate(until, series.recurrence_timezone) : "",
  };
}

export function seriesPayload(values: SeriesFormValues): EventSeriesPayload {
  const rule = recurrenceParts(values.recurrence_rule);
  const zone = values.recurrence_timezone || browserZone();
  rule.set("FREQ", values.frequency);
  rule.set("INTERVAL", String(Math.max(1, values.interval)));
  if (values.frequency === "WEEKLY") {
    if (values.byday.trim()) rule.set("BYDAY", values.byday.trim().toUpperCase());
    else rule.delete("BYDAY");
  }
  // COUNT and UNTIL are exclusive (RFC 5545); a kept UNTIL is reused so an untouched end date is no change.
  if (values.ends && values.ends !== "count") rule.delete("COUNT");
  if (values.ends && (values.ends !== "until" || !values.until)) rule.delete("UNTIL");
  if (values.ends === "count") rule.set("COUNT", String(Math.max(1, Math.trunc(values.count) || 1)));
  if (values.ends === "until" && values.until) {
    const kept = rule.get("UNTIL");
    rule.set("UNTIL", kept && untilLocalDate(kept, zone) === values.until ? kept : untilValue(values.until, zone));
  }
  const { frequency: _frequency, interval: _interval, byday: _byday, ends: _ends, count: _count, until: _until, ...payload } = values;
  return { ...payload, ...(payload.ticket_types ? { ticket_types: payload.ticket_types.map((ticket) => ({ ...ticket, sales_start_at: ticket.sales_start_at ? new Date(ticket.sales_start_at).toISOString() : null, sales_end_at: ticket.sales_end_at ? new Date(ticket.sales_end_at).toISOString() : null })) } : {}), recurrence_rule: [...rule].map(([name, value]) => `${name}=${value}`).join(";"), title: payload.title.trim(), location: payload.location.trim() };
}

/** Another zone keeps the typed hours of the series and of its ticket sales, so every date is another moment. */
export function withSeriesZone(values: SeriesFormValues, next: string): SeriesFormValues {
  const move = (iso?: string | null) => iso ? wallTimeToIso(isoToWallTime(iso, values.recurrence_timezone), next) ?? null : null;
  return { ...values, recurrence_timezone: next, ...(values.ticket_types ? { ticket_types: values.ticket_types.map(ticket =>
    ({ ...ticket, sales_start_at: move(ticket.sales_start_at), sales_end_at: move(ticket.sales_end_at) })) } : {}) };
}

/** The schedule fields a series save can refuse; the form shows these on their own controls. */
export const SERIES_SCHEDULE_FIELDS = ["recurrence_rule", "recurrence_timezone", "dtstart_local_date", "dtstart_local_time", "duration_minutes"] as const;

export function EventSeriesFields({ values, setValues, disabled = false, canEditDetails = true, canEditSchedule = true, canEditPrice = true, organizationAudienceEnabled = false, error }: {
  values: SeriesFormValues; setValues: (values: SeriesFormValues) => void; disabled?: boolean;
  canEditDetails?: boolean; canEditSchedule?: boolean; canEditPrice?: boolean; organizationAudienceEnabled?: boolean;
  /** The last save's error: its schedule field messages are shown on the controls they belong to (F8). */
  error?: unknown;
}) {
  const set = <K extends keyof SeriesFormValues>(key: K, value: SeriesFormValues[K]) => setValues({ ...values, [key]: value });
  const [zoneAsked, setZoneAsked] = useState<string | null>(null);
  // A typed time means another moment in another zone, so staff confirm it first (screens-01a-r2 F1).
  const pickZone = (next: string) => {
    const timed = values.dtstart_local_time || values.ticket_types?.some(ticket => ticket.sales_start_at || ticket.sales_end_at);
    if (timed) setZoneAsked(next); else set("recurrence_timezone", next);
  };
  const ids = useId();
  const errors = fieldErrors(error);
  const fieldError = (name: string) => errors[name] ? <span id={`${ids}-${name}`} className="text-xs font-normal text-danger">{errors[name]}</span> : null;
  const invalid = (name: string) => errors[name] ? { "aria-invalid": true, "aria-describedby": `${ids}-${name}` } : {};
  const schedule = disabled || !canEditSchedule;
  const picked = values.byday.split(",").map(part => part.trim().toUpperCase());
  const chargesOn = useStaffChargesOn("events"); // #184: no price input while event charges are off
  const at = values.dtstart_local_time || t`the selected time`;
  const zone = values.recurrence_timezone;
  const customCadence = !["DAILY", "WEEKLY", "MONTHLY"].includes(values.frequency);
  const cadence = values.frequency === "DAILY"
    ? plural(ph({ interval: values.interval }), { one: `Every day at ${at} (${zone}).`, other: `Every # days at ${at} (${zone}).` })
    : values.frequency === "WEEKLY"
      ? plural(ph({ interval: values.interval }), { one: `Every week at ${at} (${zone}).`, other: `Every # weeks at ${at} (${zone}).` })
      : plural(ph({ interval: values.interval }), { one: `Every month at ${at} (${zone}).`, other: `Every # months at ${at} (${zone}).` });
  return <div className="grid gap-3 sm:grid-cols-2">
    <label className="grid gap-1 text-sm font-semibold text-ink sm:col-span-2">{t`Series title`}<input className="desk-input" required maxLength={200} disabled={disabled || !canEditDetails} value={values.title} onChange={(e) => set("title", e.target.value)} /></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`First local date`}<input className="desk-input w-full min-w-0" type="date" required disabled={schedule} value={values.dtstart_local_date} onChange={(e) => set("dtstart_local_date", e.target.value)} {...invalid("dtstart_local_date")} />{fieldError("dtstart_local_date")}</label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Local start time`}<input className="desk-input w-full min-w-0" type="time" required disabled={schedule} value={values.dtstart_local_time} onChange={(e) => set("dtstart_local_time", e.target.value)} {...invalid("dtstart_local_time")} />{fieldError("dtstart_local_time")}</label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Time zone`}<select className="desk-input w-full min-w-0" required disabled={schedule} value={values.recurrence_timezone} onChange={(e) => pickZone(e.target.value)} {...invalid("recurrence_timezone")}>{timeZoneChoices(values.recurrence_timezone).map(name => <option key={name} value={name}>{name}</option>)}</select><span className="text-xs font-normal text-muted">{t`Wall-clock time stays fixed across daylight-saving changes.`}</span>{fieldError("recurrence_timezone")}</label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Duration (minutes)`}<NumberInput className="desk-input" min="1" required disabled={schedule} value={values.duration_minutes} onChange={next => set("duration_minutes", next)} {...invalid("duration_minutes")} />{fieldError("duration_minutes")}</label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Repeats`}<select className="desk-input" disabled={schedule} value={values.frequency} onChange={(e) => set("frequency", e.target.value)} {...invalid("recurrence_rule")}>{customCadence ? <option value={values.frequency}>{t`Custom cadence`}</option> : null}<option value="DAILY">{t`Daily`}</option><option value="WEEKLY">{t`Weekly`}</option><option value="MONTHLY">{t`Monthly`}</option></select></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Every`}<NumberInput className="desk-input" min="1" disabled={schedule} value={values.interval} onChange={next => set("interval", next)} /></label>
    {values.frequency === "WEEKLY" ? <fieldset className="grid gap-1 sm:col-span-2" disabled={schedule}><legend className="text-sm font-semibold text-ink">{t`Weekdays (optional)`}</legend>
      <div className="flex flex-wrap gap-x-4">{WEEKDAYS.map(day => <label key={day} className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" checked={picked.includes(day)} onChange={(e) => set("byday", toggleWeekday(values.byday, day, e.target.checked))} />{weekdayLabels()[day]}</label>)}</div>
      <span className="text-xs text-muted">{t`With none ticked, the series repeats on the first date's weekday.`}</span></fieldset> : null}
    <fieldset className="grid gap-2 sm:col-span-2" disabled={schedule}><legend className="text-sm font-semibold text-ink">{t`Ends`}</legend>
      <div className="flex flex-wrap items-center gap-x-4">
        <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="radio" name={`${ids}-ends`} checked={(values.ends ?? "never") === "never"} onChange={() => set("ends", "never")} />{t`Never`}</label>
        <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="radio" name={`${ids}-ends`} checked={values.ends === "count"} onChange={() => set("ends", "count")} />{t`After a number of dates`}</label>
        <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="radio" name={`${ids}-ends`} checked={values.ends === "until"} onChange={() => set("ends", "until")} />{t`On a date`}</label>
      </div>
      {values.ends === "count" ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Number of dates`}<NumberInput className="desk-input w-full min-w-0 sm:max-w-40" min="1" required value={values.count} onChange={next => set("count", next)} /></label> : null}
      {values.ends === "until" ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Last date`}<input className="desk-input w-full min-w-0 sm:max-w-56" type="date" required min={values.dtstart_local_date || undefined} value={values.until} onChange={(e) => set("until", e.target.value)} /></label> : null}
      {(values.ends ?? "never") === "never" ? <span className="text-xs text-muted">{t`Dates keep being added up to a year ahead. Passes cover every upcoming public date.`}</span> : null}
    </fieldset>
    {!customCadence && !Number.isNaN(values.interval) ? <p className="rounded-lg border border-line bg-surface p-3 text-sm text-muted sm:col-span-2">{cadence}</p> : null}
    {errors.recurrence_rule ? <p id={`${ids}-recurrence_rule`} className="text-sm text-danger sm:col-span-2">{errors.recurrence_rule}</p> : null}
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Location`}<input className="desk-input" maxLength={255} disabled={disabled || !canEditDetails} value={values.location} onChange={(e) => set("location", e.target.value)} /></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Venue address`}<textarea className="desk-input min-h-11" maxLength={500} disabled={disabled || !canEditDetails} value={values.venue_address ?? ""} onChange={(e) => set("venue_address", e.target.value)} /><span className="text-xs font-normal text-muted">{t`For a venue outside your space.`}</span></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Map link`}<input className="desk-input" type="url" inputMode="url" pattern="https://.*" placeholder="https://" maxLength={500} disabled={disabled || !canEditDetails} value={values.venue_map_url ?? ""} onChange={(e) => set("venue_map_url", e.target.value)} /></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Capacity per occurrence`}<NumberInput className="desk-input" min="0" disabled={disabled || !canEditDetails} value={values.capacity} onChange={next => set("capacity", next)} /></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Registration audience`}<select className="desk-input" value={values.registration_audience ?? "members"} disabled={disabled || !canEditDetails} onChange={(e) => set("registration_audience", e.target.value as SeriesFormValues["registration_audience"])}><AudienceOptions value={values.registration_audience} organizationAudienceEnabled={organizationAudienceEnabled} /></select></label>
    {values.ticket_types ? <div className="sm:col-span-2"><EventTicketTemplates value={values.ticket_types} timeZone={zone} onChange={(tickets) => set("ticket_types", tickets)} disabled={disabled || !canEditDetails} /></div> : null}
    {chargesOn ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Price per occurrence`}<input className="desk-input" type="number" min="0" step="any" disabled={disabled || !canEditPrice} value={values.payment_amount} onChange={(e) => set("payment_amount", e.target.value)} /></label>
      : <p className="text-sm text-muted sm:col-span-2">{t`Event charges are off in this space, so events are free.`}</p>}
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Registration closes minutes before`}<input className="desk-input" type="number" min="0" disabled={disabled || !canEditDetails} value={values.registration_cutoff_lead_minutes ?? ""} onChange={(e) => set("registration_cutoff_lead_minutes", e.target.value === "" ? null : Number(e.target.value))} /></label>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Member cancellation closes hours before`}<input className="desk-input" type="number" min="0" disabled={disabled || !canEditDetails} value={values.cancellation_cutoff_hours ?? ""} onChange={(e) => set("cancellation_cutoff_hours", e.target.value === "" ? null : Number(e.target.value))} /><span className="text-xs font-normal text-muted">{t`Blank allows cancellation until each occurrence starts.`}</span></label>
    <label className="grid gap-1 text-sm font-semibold text-ink sm:col-span-2">{t`Description`}<textarea className="desk-input min-h-24" disabled={disabled || !canEditDetails} value={values.description} onChange={(e) => set("description", e.target.value)} /></label>
    <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" disabled={disabled || !canEditDetails} checked={values.registration_requires_approval} onChange={(e) => set("registration_requires_approval", e.target.checked)} />{t`Require approval`}</label>
    <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" disabled={disabled || !canEditDetails} checked={values.is_public} onChange={(e) => set("is_public", e.target.checked)} />{t`Public occurrences`}</label>
    <div className="sm:col-span-2"><CustomFormBuilder badge value={values.custom_form} onChange={(value) => set("custom_form", value)} disabled={disabled || !canEditDetails} /></div>
    <ConfirmDialog open={zoneAsked !== null} title={t`Change the series time zone?`} confirmLabel={t`Change time zone`} cancelLabel={t`Keep ${ph({ zone })}`}
      message={t`The hours stay as typed, so each date starts at ${at} on the ${ph({ zone: zoneAsked ?? zone })} clock instead of the ${ph({ oldZone: zone })} clock. That is another moment.`}
      onCancel={() => setZoneAsked(null)} onConfirm={() => { if (zoneAsked) setValues(withSeriesZone(values, zoneAsked)); setZoneAsked(null); }} />
  </div>;
}
