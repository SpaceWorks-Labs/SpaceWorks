import { formatDateTime } from "../../lib/format";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { ph, plural, t } from "@lingui/core/macro";
import { SeriesGuestList } from "./eventProgramme/SeriesGuestList";
import { SeriesInvitesPanel } from "./eventProgramme/SeriesInvitesPanel";
import { useEffect, useState, type FormEvent } from "react";

import { ConfirmDialog, EmptyState, ErrorText, ListRow, Modal, Pagination, StatusBadge } from "../../components/ui";
import { DetailLayout } from "../../components/layouts";
import { opsQueryState, useOpsTabs, opsStatusLabel } from "./opsPresentation";
import { EventSeriesCollaborators } from "./EventSeriesCollaborators";
import { SeriesMoneyCard } from "./SeriesMoneyCard";
import { SeriesPassTypes, useStaffCapability } from "./eventTicketing/SeriesPassTypes";
import { EventWebsiteEditor } from "./EventWebsiteEditor";
import { EventOrganizationAudience } from "./EventOrganizationAudience";
import { EventStaffAccess } from "./EventStaffAccess";
import { eventAccess } from "./eventStaffPermissions";
import { EventCoverUploader } from "./eventProgramme/EventCoverUploader";
import { EventSeriesFields, SERIES_SCHEDULE_FIELDS, emptySeriesForm, seriesPayload, valuesForSeries } from "./EventSeriesForm";
import {
  EVENT_SERIES_PAGE_SIZE,
  useEventSeries,
  useEventSeriesAction,
  useEventSeriesOccurrences,
  usePreviewEventSeries,
  useUpdateEventSeries,
  type EventSeriesPayload,
  type EventSeriesPreview,
} from "./eventSeriesApi";
import { eventErrorText } from "./eventUi";
import { ChangedElsewhereNote, useServerDraft } from "./useServerDraft";
import { pageStickyActions } from "./stickyActions";
import { LogoLoader } from "../../components/LogoLoader";
import { EventTimeZone } from "../events/EventTimeInput";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

type Action = "publish" | "cancel" | "complete" | "extend";
const recurrenceFields = [
  "recurrence_rule", "recurrence_timezone", "dtstart_local_date", "dtstart_local_time", "duration_minutes",
] as const;

/** screens-01a F13: each confirmation says what happens and names its own action. */
function confirmCopy(action: Action | null, upcoming: number) {
  if (action === "publish") return { title: t`Publish recurring series`, message: t`This will publish the series and its applicable occurrences.`, label: t`Publish series` };
  if (action === "complete") return { title: t`Complete recurring series`, message: t`The series closes and creates no more occurrences. Every occurrence must already be completed or cancelled. This cannot be undone.`, label: t`Complete series` };
  if (action === "cancel") return { title: t`Cancel recurring series`, message: plural(ph({ upcomingCount: upcoming }), {
    one: "# upcoming occurrence will be cancelled. Its registrants are notified, their passes stop working, and paid tickets open refund cases. This cannot be undone.",
    other: "# upcoming occurrences will be cancelled. Their registrants are notified, their passes stop working, and paid tickets open refund cases. This cannot be undone.",
  }), label: t`Cancel series` };
  if (action === "extend") return { title: t`Extend recurring series`, message: t`This will extend the series and its applicable occurrences.`, label: t`Extend now` };
  return { title: t`Change recurring series`, message: t`This will change the series and its applicable occurrences.`, label: t`Confirm` };
}

export function EventSeriesDrawer({ seriesId, makerspaceId, onClose, onSelectOccurrence, enabledFeatures = [] }: {
  seriesId: number; makerspaceId: number; onClose: () => void;
  onSelectOccurrence: (eventId: number) => void;
  enabledFeatures?: readonly string[];
}) {
  const query = useEventSeries(seriesId);
  const access = eventAccess(query.data ?? { staff_permissions: [], can_manage_staff: false });
  const [occurrencePage, setOccurrencePage] = useState(1);
  const occurrences = useEventSeriesOccurrences(seriesId, occurrencePage);
  useStepBackPage(occurrences, occurrencePage, setOccurrencePage);
  useEffect(() => { setOccurrencePage(1); }, [seriesId]);
  const update = useUpdateEventSeries(makerspaceId, seriesId);
  const preview = usePreviewEventSeries(seriesId);
  const [schedule, setSchedule] = useState<{ payload: Partial<EventSeriesPayload>; plan: EventSeriesPreview; saved: () => void } | null>(null);
  const saving = preview.isPending || update.isPending;
  // Untouched fields follow the server; typed ones survive a photo upload or another person's save (screens-01a F4).
  const { values, setValues, changedElsewhere, reseed } = useServerDraft(query.data ? valuesForSeries(query.data) : undefined, query.data?.updated_at, emptySeriesForm);
  const [confirm, setConfirm] = useState<Action | null>(null);
  const publish = useEventSeriesAction(makerspaceId, seriesId, "publish");
  const cancel = useEventSeriesAction(makerspaceId, seriesId, "cancel");
  const complete = useEventSeriesAction(makerspaceId, seriesId, "complete");
  const extend = useEventSeriesAction(makerspaceId, seriesId, "extend");
  const action = confirm === "publish" ? publish : confirm === "cancel" ? cancel : confirm === "complete" ? complete : extend;
  const terminal = query.data?.status === "cancelled" || query.data?.status === "completed";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!query.data || saving || schedule) return;
    const payload = seriesPayload(values);
    const original = seriesPayload(valuesForSeries(query.data));
    const changed = Object.fromEntries(Object.entries(payload).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(original[key as keyof typeof original])));
    if (Object.keys(changed).length === 0) return;
    preview.reset();
    if (!recurrenceFields.some(field => field in changed)) {
      update.mutate(changed, { onSuccess: reseed });
      return;
    }
    const patch = { ...changed, effective_from: new Date().toISOString() };
    update.reset();
    preview.mutate(patch, { onSuccess: plan => {
      if (plan.cancelled_dates.length) setSchedule({ payload: patch, plan, saved: reseed });
      else update.mutate(patch, { onSuccess: reseed });
    } });
  };
  // r2 F10: a schedule refusal sits on its own control in EventSeriesFields; the alert carries only the rest,
  // as the create form does (EventsPanel).
  const formError = preview.error || (!schedule ? update.error : null);
  const alertText = formError ? placeFieldErrors(formError, SERIES_SCHEDULE_FIELDS, eventErrorText(formError)).general : "";
  // Tabs and lifecycle actions follow the series staff grant the API enforces (eventStaffPermissions).
  const showWebsite = Boolean(query.data?.website_enabled) && (access.edit || access.publish);
  const showSettings = access.edit || access.publish;
  const showPasses = useStaffCapability(makerspaceId, "events.series_passes") && access.manager;
  // Parity E-F3 (B12): the series allowlist, for invite-only series while events.series_invites is on.
  const showInvites = enabledFeatures.includes("events.series_invites") && access.invitations && query.data?.registration_audience === "invite";
  const tabs = useOpsTabs("seriesTab", [{ key: "occurrences", label: t`Occurrences`, count: occurrences.data?.count },
    ...(access.registrations ? [{ key: "guests", label: t`Guests` }] : []),
    ...(showWebsite ? [{ key: "website", label: t`Website` }] : []),
    ...(showPasses ? [{ key: "passes", label: t`Passes` }] : []),
    ...(showInvites ? [{ key: "invites", label: t`Invitations` }] : []),
    ...(access.manager ? [{ key: "team", label: t`Team` }] : []),
    ...(showSettings ? [{ key: "settings", label: t`Settings` }] : [])], "occurrences");
  const copy = confirmCopy(confirm, query.data?.future_occurrence_count ?? 0);
  return <EventTimeZone.Provider value={query.data?.recurrence_timezone || undefined}>
    <div onClickCapture={tabs.onClickCapture}><DetailLayout title={query.data?.title ?? t`Recurring series`} back={{ label: t`All events`, onClick: onClose }}
      identity={{ kind: "icon", icon: "Calendar", tone: "accent" }}
      status={query.data ? <StatusBadge domain="event" status={query.data.status} label={opsStatusLabel(query.data.status)} /> : undefined}
      meta={query.data ? [plural(ph({ occurrences: query.data.future_occurrence_count }), { one: "# active occurrence", other: "# active occurrences" }), t`Revision ${ph({ revision: query.data.revision })}`] : undefined}
      state={opsQueryState(query, t`this series`)} tabs={tabs.tabs} activeTab={tabs.active}
      actions={{ primary: !access.publish ? undefined : query.data?.status === "draft" ? { label: t`Publish series`, confirms: true, onClick: () => setConfirm("publish") } : query.data?.status === "published" ? { label: t`Extend now`, onClick: () => setConfirm("extend") } : undefined,
        overflow: query.data?.status === "published" && access.publish ? [{ label: t`Complete series`, confirms: true, onClick: () => setConfirm("complete") },
          { label: t`Cancel series`, confirms: true, tone: "danger", onClick: () => setConfirm("cancel") }] : undefined }}
      banner={query.data?.last_generation_error_code ? { size: "banner", tone: "danger", lead: t`The last automatic extension failed.`,
        body: t`Correct the schedule in Settings, then use Extend now.`, action: query.data.status === "published" && access.publish ? { label: t`Extend now`, onClick: () => setConfirm("extend") } : undefined } : undefined}
      danger={tabs.active === "settings" && query.data?.status === "published" && access.publish ? [{ title: t`Cancel series`, consequence: t`Future occurrences close and registrants are notified.`, action: { label: t`Cancel series`, onClick: () => setConfirm("cancel") } }] : []}
      main={query.data ? <div className="grid gap-5">
        {access.registrations && tabs.active === "guests" ? <SeriesGuestList seriesId={seriesId} /> : null}
        {showPasses && tabs.active === "passes" ? <SeriesPassTypes seriesId={seriesId} disabled={terminal} seriesPublic={query.data.is_public} /> : null}
        {showInvites && tabs.active === "invites" ? <SeriesInvitesPanel seriesId={seriesId} disabled={terminal} timeZone={query.data.recurrence_timezone} /> : null}
        {tabs.active === "occurrences" ? <SeriesMoneyCard money={query.data.money} /> : null}
        {tabs.active === "occurrences" ? <EventOrganizationAudience event={query.data} pending={update.isPending} onReconfigure={access.edit ? () => update.mutate({ registration_audience: "participating_organizations" }) : undefined} /> : null}
        {showSettings && tabs.active === "settings" ? <div className="grid gap-5">
        {access.edit ? <EventCoverUploader endpoint={`/admin/event-series/${seriesId}/image`} currentUrl={query.data.image_url} label={t`Series photo (inherited by occurrences)`} disabled={terminal} onChanged={() => { void query.refetch(); }} /> : null}
        <form onSubmit={submit}><h3 className="title-section mb-3">{t`Edit future occurrences`}</h3><EventSeriesFields organizationAudienceEnabled={query.data.organization_audience_enabled} values={values} setValues={setValues} error={preview.error || update.error} disabled={terminal || saving} canEditDetails={access.edit} canEditSchedule={access.publish} canEditPrice={access.manager} />{!terminal ? <div className={pageStickyActions}><button className="desk-button" type="button" disabled={saving} onClick={() => setValues(valuesForSeries(query.data!))}>{t`Discard`}</button><button className="desk-button-primary" type="submit" disabled={saving}>{t`Save future occurrences`}</button></div> : null}</form>
        {query.data.status === "published" && access.publish ? <button className="desk-button justify-self-start" type="button" onClick={() => setConfirm("complete")}>{t`Complete series`}</button> : null}
        </div> : null}
        {showWebsite && tabs.active === "website" ? <EventWebsiteEditor key={`series:${seriesId}`} target={{ kind: "event-series", id: seriesId, makerspaceId }} canEdit={access.edit} canPublish={access.publish} status={query.data.status} inheritedImage={{ url: query.data.image_url ?? null, alt: query.data.title }} /> : null}
        <ChangedElsewhereNote show={changedElsewhere && !saving} />
        {alertText ? <p className="text-sm text-danger" role="alert">{alertText}</p> : null}
        {tabs.active === "occurrences" ? <section><h2 className="title-panel">{t`Occurrences`}</h2><p className="mt-1 text-sm text-muted">{t`Choose a date to edit or cancel only that occurrence.`}</p>
          {occurrences.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
          {occurrences.error ? <ErrorText resource={t`occurrences`} onRetry={isRetryable(occurrences.error) ? () => { void occurrences.refetch(); } : undefined} /> : null}
          {occurrences.data && !occurrences.data.results.length ? <EmptyState message={t`No occurrences on this page.`} /> : null}
          <div className="mt-3 grid gap-3">{occurrences.data?.results.map(row => <ListRow key={row.id} title={formatEventDateTime(row.starts_at, row.timezone_name || query.data?.recurrence_timezone)} identity={{ kind: "date", date: row.starts_at, timeZone: row.timezone_name || query.data?.recurrence_timezone || undefined }} draft={row.status === "draft"} onClick={() => onSelectOccurrence(row.id)} right={<StatusBadge domain="event" status={row.status} label={opsStatusLabel(row.status)} />} />)}</div>
          {occurrences.data ? <Pagination page={occurrencePage} count={occurrences.data.count} pageSize={EVENT_SERIES_PAGE_SIZE} totalPages={Math.ceil(occurrences.data.count / EVENT_SERIES_PAGE_SIZE)} onChange={setOccurrencePage} disabled={occurrences.isFetching} /> : null}
        </section> : null}
        {access.manager ? <>
          <EventSeriesCollaborators visible={tabs.active === "team"} seriesId={seriesId} makerspaceId={makerspaceId} />
          {tabs.active === "team" ? <EventStaffAccess target={{ kind: "series", id: seriesId }} makerspaceId={makerspaceId} /> : null}
        </> : null}
      </div> : null} /></div>
    <ConfirmDialog open={confirm !== null} title={copy.title} message={copy.message} confirmLabel={copy.label} tone={confirm === "cancel" ? "danger" : "default"} pending={action.isPending} error={action.error ? new Error(eventErrorText(action.error)) : undefined}
      onCancel={() => { action.reset(); setConfirm(null); }} onConfirm={() => action.mutate(undefined, { onSuccess: () => setConfirm(null) })} />
    {schedule ? <Modal open title={t`Confirm schedule change`} busy={update.isPending} onClose={() => setSchedule(null)}
      footer={<div className="desk-actions">
        <button className="desk-button" type="button" disabled={update.isPending} onClick={() => setSchedule(null)}>{t`Keep current schedule`}</button>
        <button className="desk-button-danger" type="button" disabled={update.isPending}
          onClick={() => update.mutate(schedule.payload, { onSuccess: () => { schedule.saved(); setSchedule(null); } })}>{t`Save schedule change`}</button>
      </div>}>
      <p>{plural(ph({ cancelledDatesCount: schedule.plan.cancelled_dates.length }), { one: "# occurrence will be cancelled.", other: "# occurrences will be cancelled." })}
        {" "}{plural(ph({ liveRegistrationCount: schedule.plan.live_registration_count }), { one: "# active registration is affected.", other: "# active registrations are affected." })}</p>
      <ul className="mt-2 list-disc pl-5">
        {schedule.plan.cancelled_dates.map((date, index) => <li key={`${date}:${index}`}>{formatDateTime(date, {
          dateStyle: "medium", timeStyle: "short", timeZone: query.data?.recurrence_timezone,
        })}</li>)}
      </ul>
      {update.error ? <ErrorText message={eventErrorText(update.error)} /> : null}
    </Modal> : null}
  </EventTimeZone.Provider>;
}
