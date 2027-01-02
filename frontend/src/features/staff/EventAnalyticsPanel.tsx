import { t } from "@lingui/core/macro";
import { StatCard } from "../../components/ui";
import { useEventAnalytics } from "./eventCommunicationsApi";
import { eventErrorText } from "./eventUi";
import { EventProgrammeAnalytics } from "./eventProgramme/EventProgrammeAnalytics";
import { LogoLoader } from "../../components/LogoLoader";
import { useReportExportDialog } from "./panels/useReportExportDialog";

// Built per render so each label is translated in the current locale (a module constant would freeze English).
const metrics = () => [["registrations", t`Registrations`], ["registered", t`Registered`], ["attended", t`Attended`],
  ["waitlisted", t`Waitlisted`], ["cancelled", t`Cancelled`], ["feedback_responses", t`Feedback responses`],
  ["attendance_rate_percent", t`Completed-event attendance (%)`]] as const;

export function EventAnalyticsPanel({ makerspaceId, eventId, endsAt, features }: {
  makerspaceId: number; eventId: number; endsAt: string; features: string[];
}) {
  const { query, filters } = useEventAnalytics(makerspaceId, eventId);
  const reportExport = useReportExportDialog(makerspaceId);
  const row = query.data?.typed_rows[0];
  const exports = features.includes("exports");
  const pdf = features.includes("pdf");
  return <section className="grid gap-4" aria-label={t`Event analytics`}>
    <h3 className="title-section">{t`Analytics and exports`}</h3>
    <EventProgrammeAnalytics makerspaceId={makerspaceId} eventId={eventId} />
    {query.isLoading ? <LogoLoader label={t`Loading analytics…`} className="min-h-28 py-3" /> : null}
    {query.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(query.error)}</p> : null}
    {row ? <div className="sw-stats">{metrics().map(([key, label]) => <StatCard key={key} label={label} value={row[key] == null ? "—" : String(row[key])} />)}</div> : null}
    {exports || pdf ? <div className="grid gap-2">
      <p className="text-sm text-muted">{t`Download a report for this event.`}{pdf ? t` The post-event PDF is available once the event has ended.` : ""}</p>
      <div className="flex flex-wrap gap-2">
        {exports ? <>
          <button className="desk-button" type="button" onClick={() => reportExport.open("event-registrations", "csv", t`Event registrations`, filters)}>{t`Registration CSV`}</button>
          <button className="desk-button" type="button" onClick={() => reportExport.open("event-feedback", "csv", t`Event feedback`, filters)}>{t`Feedback CSV`}</button>
        </> : null}
        {pdf ? <button className="desk-button" type="button" disabled={new Date(endsAt).getTime() > Date.now()}
          onClick={() => reportExport.open("event-attendance-pdf", "pdf", t`Event attendance`, filters)}>{t`Post-event PDF`}</button> : null}
      </div>
    </div> : null}
    {reportExport.dialog}
  </section>;
}
