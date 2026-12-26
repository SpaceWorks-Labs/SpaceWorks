import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Field } from "../../../components/ui";
import { NumberTextInput, numberTextProblem } from "../../../components/ui/NumberTextInput";
import type { NotificationDestination } from "../notificationDestinationTypes";
import { reportFormats, type ReportCatalogItem } from "./operationsReportsConfig";
import {
  cadences, comparisonOptions,
  MAX_RECIPIENT_EMAILS,
  parseRecipientEmails,
  type ReportSchedule,
  type ReportScheduleInput,
} from "./reportSchedulesApi";
import { reportFieldLabel } from "./reportFieldLabels";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedForm } from "../../../lib/unsavedWork";

export type ScheduleFormValues = {
  report_key: string;
  grain: string;
  format: ReportSchedule["format"];
  cadence: ReportSchedule["cadence"];
  destination: string;
  recipients: string;
  window_days: string;
  period?: "" | "previous_month";
  role_slugs?: string;
  actions?: string;
  non_empty?: boolean;
  metric?: string;
  comparison?: string;
  threshold?: string;
  currency?: string;
  pinned_filters?: ReportSchedule["filters"];
};

export function emptyScheduleForm(reports: ReportCatalogItem[]): ScheduleFormValues {
  return {
    report_key: reports[0]?.key ?? "",
    grain: reports[0]?.grains?.[0] ?? "day",
    format: "csv",
    cadence: "weekly",
    destination: "",
    recipients: "",
    window_days: "7",
    role_slugs: "", actions: "", non_empty: false, metric: "", comparison: "gt", threshold: "0", currency: "",
  };
}

export function scheduleToForm(schedule: ReportSchedule): ScheduleFormValues {
  return {
    report_key: schedule.report_key,
    grain: schedule.grain,
    format: schedule.format,
    cadence: schedule.cadence,
    destination: schedule.destination == null ? "" : String(schedule.destination),
    recipients: schedule.recipient_emails.join(", "),
    window_days: schedule.filters?.window_days == null ? "" : String(schedule.filters.window_days),
    period: schedule.filters?.period ?? "",
    role_slugs: (schedule.recipient_roles ?? []).join(", "), actions: (schedule.recipient_actions ?? []).join(", "),
    non_empty: schedule.condition?.non_empty ?? false, metric: schedule.condition?.metric ?? "",
    comparison: schedule.condition?.operator ?? "gt", threshold: schedule.condition?.value ?? "0",
    currency: schedule.condition?.currency ?? "",
    pinned_filters: schedule.filters,
  };
}

/** A schedule needs a destination, an external email, or a live staff selector. */
export function validateScheduleForm(form: ScheduleFormValues): string | null {
  if (!form.report_key) return t`Choose a report.`;
  const emails = parseRecipientEmails(form.recipients);
  if (!form.destination && !emails.length && !form.role_slugs?.trim() && !form.actions?.trim()) return t`Choose a chat destination or add at least one email address.`;
  if (emails.length > MAX_RECIPIENT_EMAILS) return t`At most ${MAX_RECIPIENT_EMAILS} recipient emails are allowed.`;
  if (emails.some((email) => !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) return t`One of the recipient emails is not valid.`;
  if (!form.period && form.window_days.trim() && !/^\d+$/.test(form.window_days.trim())) return t`Window days must be a whole number.`;
  if (form.metric && (!form.threshold?.trim() || numberTextProblem(form.threshold, { decimals: 6 }))) return t`Enter a numeric threshold.`;
  if (form.currency && !/^[a-z]{3}$/.test(form.currency)) return t`Currency must be three lowercase letters.`;
  return null;
}

export function formToInput(form: ScheduleFormValues): ReportScheduleInput {
  const windowDays = form.window_days.trim();
  const { window_days: _oldWindow, period: _oldPeriod, start, end, ...otherFilters } = form.pinned_filters ?? {};
  return {
    report_key: form.report_key,
    grain: form.grain,
    format: form.format,
    cadence: form.cadence,
    destination: form.destination ? Number(form.destination) : null,
    recipient_emails: parseRecipientEmails(form.recipients),
    filters: form.period ? { ...otherFilters, period: form.period } : windowDays ? { ...otherFilters, window_days: Number(windowDays) } : { ...otherFilters, ...(start ? { start } : {}), ...(end ? { end } : {}) },
    recipient_roles: parseRecipientEmails(form.role_slugs ?? ""),
    recipient_actions: parseRecipientEmails(form.actions ?? ""),
    condition: {
      ...(form.non_empty ? { non_empty: true } : {}),
      ...(form.metric ? { metric: form.metric, operator: form.comparison ?? "gt", value: form.threshold ?? "0",
        ...(form.currency ? { currency: form.currency } : {}) } : {}),
    },
  };
}

export function ReportScheduleForm({
  reports,
  destinations,
  roomLimit = "",
  initial,
  editing,
  pending,
  onSubmit,
  onCancel,
}: {
  reports: ReportCatalogItem[];
  destinations: NotificationDestination[];
  /** Why this person may not choose a room; empty when they may. A room already chosen can stay or be taken out. */
  roomLimit?: string;
  initial: ScheduleFormValues;
  editing: boolean;
  pending: boolean;
  onSubmit: (input: ReportScheduleInput) => void;
  onCancel?: () => void;
}) {
  const [form, setForm] = useState(initial);
  useUnsavedForm(form);
  const [problem, setProblem] = useState<string | null>(null);
  const selected = reports.find((report) => report.key === form.report_key);
  const grains = selected?.grains ?? ["day"];
  const formats = selected ? reportFormats(selected) : (["csv", "xlsx"] as const);
  const set = <K extends keyof ScheduleFormValues>(key: K, value: ScheduleFormValues[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setProblem(null);
  };

  return (
    <form
      className="grid gap-2 sm:grid-cols-3"
      aria-label={editing ? t`Edit report schedule` : t`New report schedule`}
      onSubmit={(event) => {
        event.preventDefault();
        const next = validateScheduleForm(form);
        setProblem(next);
        if (!next) onSubmit(formToInput(form));
      }}
    >
      <Field label={t`Report`}>
        <select
          className="desk-input max-w-full"
          value={form.report_key}
          onChange={(event) => {
            const key = event.target.value;
            const next = reports.find((report) => report.key === key);
            const allowed = next?.grains ?? ["day"];
            const nextFormats = next ? reportFormats(next) : ["csv", "xlsx"];
            setForm((current) => ({
              ...current, report_key: key,
              metric: "",
              pinned_filters: current.pinned_filters ? {
                start: current.pinned_filters.start, end: current.pinned_filters.end,
              } : undefined,
              grain: allowed.includes(current.grain) ? current.grain : allowed[0],
              format: nextFormats.includes(current.format) ? current.format : (nextFormats[0] as ReportSchedule["format"]),
            }));
            setProblem(null);
          }}
        >
          {!reports.length ? <option value="">{t`No exportable reports`}</option> : null}
          {reports.map((report) => <option key={report.key} value={report.key}>{report.title}</option>)}
        </select>
      </Field>
      <Field label={t`Group by`}>
        <select className="desk-input max-w-full" value={form.grain} onChange={(event) => set("grain", event.target.value)}>
          {(grains.length ? grains : ["day"]).map((grain) => <option key={grain} value={grain}>{reportFieldLabel(grain)}</option>)}
        </select>
      </Field>
      <Field label={t`Format`}>
        <select className="desk-input max-w-full" value={form.format} onChange={(event) => set("format", event.target.value as ReportSchedule["format"])}>
          {formats.map((format) => <option key={format} value={format}>{format.toUpperCase()}</option>)}
        </select>
      </Field>
      <Field label={t`Cadence`}>
        <select className="desk-input max-w-full" value={form.cadence} onChange={(event) => set("cadence", event.target.value as ReportSchedule["cadence"])}>
          {cadences().map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <Field label={t`Chat destination`} hint={roomLimit ? roomLimit : destinations.length ? undefined : t`No chat destinations configured; email only.`}>
        <select className="desk-input max-w-full" value={form.destination} onChange={(event) => set("destination", event.target.value)}>
          <option value="">{t`Email only`}</option>
          {destinations.map((destination) => (
            <option key={destination.id} value={destination.id} disabled={Boolean(roomLimit) && String(destination.id) !== initial.destination}>{destination.label} ({destination.channel})</option>
          ))}
        </select>
      </Field>
      <Field label={t`Period`} hint={t`A calendar month is counted in your space's time zone.`}>
        <select className="desk-input max-w-full" value={form.period ?? ""} onChange={(event) => set("period", event.target.value as ScheduleFormValues["period"])}>
          <option value="">{t`A number of days before each run`}</option>
          <option value="previous_month">{t`The previous calendar month`}</option>
        </select>
      </Field>
      {form.period ? null : <Field label={t`Window (days)`} hint={t`How far back each run looks; blank keeps the report's default range.`}>
        <input className="desk-input" inputMode="numeric" value={form.window_days} onChange={(event) => set("window_days", event.target.value)} />
      </Field>}
      <Field label={t`Recipient emails`} hint={t`External recipients only, up to ${MAX_RECIPIENT_EMAILS}. Use roles or actions for staff.`} className="sm:col-span-3">
        <textarea className="desk-input min-h-16" value={form.recipients} onChange={(event) => set("recipients", event.target.value)} />
      </Field>
      <Field label={t`Recipient role slugs`} hint={t`Comma-separated role slugs from this makerspace's role settings. Resolved each run.`}>
        <input className="desk-input" value={form.role_slugs ?? ""} onChange={(event) => set("role_slugs", event.target.value)} />
      </Field>
      <Field label={t`Recipient actions`} hint={t`Comma-separated action keys, such as view_finance. Recipients must also be able to open this report.`}>
        <input className="desk-input" value={form.actions ?? ""} onChange={(event) => set("actions", event.target.value)} />
      </Field>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.non_empty ?? false} onChange={(event) => set("non_empty", event.target.checked)} />{t`Send only when non-empty`}</label>
      <Field label={t`Threshold metric`} hint={t`Sum this column across the matching rows.`}>
        <select className="desk-input max-w-full" value={form.metric ?? ""} onChange={(event) => set("metric", event.target.value)}>
          <option value="">{t`No threshold`}</option>{(selected?.condition_metrics ?? []).map((metric) => <option key={metric} value={metric}>{reportFieldLabel(metric)}</option>)}
        </select>
      </Field>
      <Field label={t`Comparison`}><select className="desk-input max-w-full" value={form.comparison ?? "gt"} onChange={(event) => set("comparison", event.target.value)}>
        {comparisonOptions.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></Field>
      <Field label={t`Threshold`}><NumberTextInput decimals={6} value={form.threshold ?? "0"} onChange={(text) => set("threshold", text)} /></Field>
      <Field label={t`Threshold currency`} hint={t`Choose one currency for a money report with several currencies.`}><input className="desk-input" maxLength={3} value={form.currency ?? ""} onChange={(event) => set("currency", event.target.value.toLowerCase())} /></Field>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-3">
        <button className="desk-button-primary" type="submit" disabled={pending || !reports.length}>
          {pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : editing ? t`Save schedule` : t`Create schedule`}
        </button>
        {onCancel ? <button className="desk-button" type="button" onClick={onCancel}>{t`Cancel`}</button> : null}
      </div>
      {problem ? <p className="text-sm text-danger sm:col-span-3" role="alert">{problem}</p> : null}
    </form>
  );
}
