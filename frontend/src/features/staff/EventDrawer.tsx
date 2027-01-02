import { EventTimeZone } from "../events/EventTimeInput";
import { ph, t } from "@lingui/core/macro";
import { EventReadinessPanel, EventDayPanel } from "./eventProgramme";
import { useEffect, useState } from "react";

import { ConfirmDialog, StatusBadge } from "../../components/ui";
import { DetailLayout } from "../../components/layouts";
import { EventAtAGlance, EventOverview } from "./EventOverview";
import { opsQueryState, opsStatusLabel } from "./opsPresentation";
import { EventOrganizationAudience } from "./EventOrganizationAudience";
import { emptyEventForm, payloadFor, valuesFor } from "./EventFormFields";
import { EquipmentSubjectReport } from "./EquipmentSubjectReport";
import { EventEquipmentDesk } from "./EventEquipmentDesk";
import { RelatedFactsPanel } from "./RelatedFactsPanel";
import { EventCrossLinks } from "./eventLinks/EventCrossLinks";
import { EventRegistrationRoster } from "./EventRegistrationRoster";
import { usePriceDropCheck } from "./priceDrop/usePriceDropCheck";
import { EventCheckInTab } from "./EventCheckInTab";
import { EventMachineUsePanel } from "../machine-event-use/EventMachineUsePanel";
import { EventVenueBookingPanel } from "./EventVenueBookingPanel";
import { EventVenueSummary } from "./EventVenueSummary";
import { EventPublishDialog } from "./EventPublishDialog";
import { EventVenueOffersDialog } from "./EventVenueOffersDialog";
import type { VenueOffer } from "./eventVenueApi";
import { EventDrawerMore } from "./EventDrawerMore";
import { EventEssentialsEditor } from "./EventEssentialsEditor";
import { eventDrawerSurfaces, useEventDrawerTabs } from "./eventDrawerTabs";
import { eventAccess } from "./eventStaffPermissions";
import {
  useCancelEvent,
  useCompleteEvent,
  useEvent,
  useEventInvalidation,
  usePublishEvent,
  useUpdateEvent,
} from "./eventsApi";
import type { EventPatch } from "./eventsApi";
import { fieldErrors } from "../../lib/api/errors";
import { eventErrorText } from "./eventUi";
import { ChangedElsewhereNote, useServerDraft } from "./useServerDraft";
import { EventProgrammePanel } from "./eventProgramme/EventProgrammePanel";
import { EventStaffLists } from "./eventProgramme/EventStaffLists";
import { EventDisclosure } from "./EventDisclosure";
import { EventAddonPanel } from "./eventProgramme/EventAddonPanel";
import { EventParticipationSection } from "./eventParticipation/EventParticipationSection";
import { ProgrammeSessionBoundary } from "./eventProgramme/sessionScope";
import { ScreenHelp } from "../help/HelpLink";
import { EventRefundsLink } from "./refunds/EventRefundsLink";
import { guestCounts } from "./guestCounts";

type Action = "publish" | "cancel" | "complete";

function confirmCopy(action: Action | null) {
  if (action === "publish") return { title: t`Publish event`, message: t`Are you sure you want to publish this event?`, label: t`Publish` };
  if (action === "complete") return { title: t`Complete event`, message: t`Completing closes the event. The event cannot be edited afterwards.`, label: t`Complete` };
  if (action === "cancel") return { title: t`Cancel event`, message: t`Cancelling closes registration, notifies registrants, cancels admissions, revokes QR passes and certificates, closes the feedback survey, voids pending charges, and opens refund cases for paid tickets. This cannot be undone.`, label: t`Cancel event` };
  return { title: t`Change event`, message: t`Are you sure you want to change this event?`, label: t`Confirm` };
}

export function EventDrawer({ eventId, makerspaceId, onClose, onOpenSeries, enabledFeatures = [], enabledModules = [] }: {
  eventId: number;
  makerspaceId: number;
  onClose: () => void;
  /** Opens the occurrence's recurring series (the "Recurring · <series>" badge links there when set). */
  onOpenSeries?: (seriesId: number) => void;
  enabledFeatures?: string[];
  enabledModules?: string[];
}) {
  const eventQuery = useEvent(eventId);
  const event = eventQuery.data;
  const access = eventAccess(event ?? { staff_permissions: [], can_manage_staff: false });
  // Untouched fields follow the server; typed ones survive a photo upload or another person's save (screens-01a F4).
  const { values, setValues, changedElsewhere, reseed } = useServerDraft(event ? valuesFor(event) : undefined, event?.updated_at, emptyEventForm);
  const [websitePublication, setWebsitePublication] = useState<{ publish_website: boolean; website_revision?: number } | undefined>();
  const [confirm, setConfirm] = useState<Action | null>(null);
  const update = useUpdateEvent(makerspaceId, eventId);
  const publish = usePublishEvent(makerspaceId, eventId);
  const cancel = useCancelEvent(makerspaceId, eventId);
  const complete = useCompleteEvent(makerspaceId, eventId);
  const invalidateEvent = useEventInvalidation(makerspaceId, eventId);
  // Decision 223 (m): a cancel or a schedule change answers with room offers; staff choose, nothing runs itself.
  const [offers, setOffers] = useState<VenueOffer[]>([]);
  useEffect(() => { if (cancel.data?.venue_offers?.length) setOffers(cancel.data.venue_offers); }, [cancel.data]);
  useEffect(() => { if (update.data?.venue_offers?.length) setOffers(update.data.venue_offers); }, [update.data]);
  const bookingsOn = enabledModules.includes("bookings");
  const machinesOn = enabledModules.includes("machines");

  useEffect(() => setWebsitePublication(undefined), [eventId]);
  const lifecycle = confirm === "cancel" ? cancel : complete;
  const readOnly = event?.status === "cancelled" || event?.status === "completed";
  // screens-01a F3, F13: publish, cancel and complete show their refusal inside their own dialog.
  const actionError = update.error;
  // Lane L24: a cheaper event price may owe paid seats without a ticket type a refund.
  const drop = usePriceDropCheck(makerspaceId);
  // Sends only the fields that changed, so a grant-limited editor never sends what they may not touch.
  const saveOccurrence = async (onSaved?: () => void) => {
    if (!event) return;
    const next = payloadFor(values);
    const current = payloadFor(valuesFor(event));
    const changed = Object.fromEntries(
      Object.entries(next).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(current[key as keyof typeof current])),
    ) as EventPatch;
    if (!Object.keys(changed).length) { onSaved?.(); return; }
    const cheaper = changed.payment_amount !== undefined && Number(changed.payment_amount) < Number(event.payment_amount);
    if (cheaper && !(await drop.check(`/admin/events/${event.id}/`, "PATCH", changed))) return;
    update.mutate(changed, { onSuccess: () => { reseed(); onSaved?.(); } });
  };

  const series = event?.series_summary;
  const seriesId = series?.id;
  const recurring = series ? onOpenSeries && seriesId ? <button type="button" className="relative rounded-full border border-info px-2 py-0.5 text-xs font-semibold text-info-ink before:absolute before:-inset-x-1 before:-inset-y-3 hover:bg-info-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" onClick={() => onOpenSeries(seriesId)}>{t`Recurring · ${ph({ seriesTitle: series.title })}`}</button>
    : <span className="rounded-full border border-info px-2 py-0.5 text-xs font-semibold text-info-ink">{t`Recurring · ${ph({ seriesTitle: series.title })}`}</span> : null;
  // Every tab and section is gated on the same event staff grant the API enforces (eventDrawerSurfaces).
  const surfaces = eventDrawerSurfaces(event, access, enabledFeatures, enabledModules);
  const { checkable, sections } = surfaces;
  const tabs = useEventDrawerTabs([
    { key: "overview", label: t`Overview` },
    ...(access.registrations ? [{ key: "registrations", label: t`Registrations`, count: event ? Object.values(event.registration_counts).reduce((sum, count) => sum + count, 0) : undefined }] : []),
    ...(surfaces.checkInTab ? [{ key: "checkin", label: t`Check-in` }] : []),
  ], sections, surfaces.credentials.label);
  const canSaveEssentials = (access.edit || access.publish) && !readOnly;
  return <EventTimeZone.Provider value={event?.timezone_name || undefined}><ProgrammeSessionBoundary error={eventQuery.error}>
    <div onClickCapture={tabs.onClickCapture}>
      <DetailLayout title={event?.title ?? t`Event details`} back={{ label: t`All events`, onClick: onClose }}
        identity={event ? { kind: "date", date: event.starts_at, timeZone: event.timezone_name || undefined } : undefined}
        status={event ? <StatusBadge domain="event" status={event.status} label={opsStatusLabel(event.status)} /> : undefined}
        meta={event ? [...(recurring ? [recurring] : []), event.is_public ? t`Public` : t`Private`, event.location, (event.capacity ? t`${ph({ registered: guestCounts(event).going })} / ${ph({ capacity: event.capacity })} going` : t`${ph({ registered: guestCounts(event).going })} / unlimited going`)] : undefined}
        state={opsQueryState(eventQuery, t`this event`)} tabs={tabs.tabs} activeTab={tabs.active}
        actions={{ primary: event?.status === "draft" && access.publish ? { label: t`Publish`, confirms: true, onClick: () => setConfirm("publish") }
          : event?.status === "published" && access.checkIn ? { label: t`Open check-in`, targetsTab: "checkin", onClick: () => tabs.select("checkin") }
          : event?.status === "completed" && sections.feedback && tabs.section !== "feedback" ? { label: t`View feedback`, onClick: () => tabs.select("feedback") } : undefined,
          // Ending an event is routine on event day, so it sits one click away in the header, not only in Settings.
          overflow: event?.status === "published" && access.publish ? [{ label: t`Complete event`, confirms: true, onClick: () => setConfirm("complete") },
            { label: t`Cancel event`, confirms: true, tone: "danger", onClick: () => setConfirm("cancel") }] : undefined }}
        banner={readOnly ? { size: "banner", tone: "warn", lead: event?.status === "cancelled" ? t`This event was cancelled. It can’t be edited.`
          : event?.status === "completed" ? t`This event is completed. It can’t be edited.` : t`This event can’t be edited now.` } : undefined}
        danger={tabs.section === "settings" && event?.status === "published" && access.publish ? [{ title: t`Cancel event`, consequence: t`Registrants are notified and registration closes.`, action: { label: t`Cancel event`, onClick: () => setConfirm("cancel") } }] : []}
        aside={event && tabs.active === "overview" ? <EventAtAGlance event={event} onCheckIn={checkable && access.checkIn ? () => tabs.select("checkin") : undefined} /> : undefined}
        main={event ? <div className="grid gap-6">
          {tabs.section && sections[tabs.section] ? <ScreenHelp screen={`events.${tabs.section}`} /> : null}
          {/* Event home: what needs doing first, then the numbers, then the details and linked records. */}
          {tabs.active === "overview" ? <>
            {/* F10: the cancel confirmation promises refund cases; once cancelled, link straight to them. */}
            {event.status === "cancelled" ? <EventRefundsLink eventId={event.id} /> : null}
            {event.custom_form_notice ? <p role="note" className="text-sm text-warn">{event.custom_form_notice}</p> : null}
            <EventReadinessPanel eventId={eventId} />
            {access.checkIn ? <EventDayPanel eventId={eventId} /> : null}
            <EventOverview event={event} onRegistrations={access.registrations ? () => tabs.select("registrations") : undefined} />
            {canSaveEssentials ? <EventEssentialsEditor event={event} access={access} values={values} setValues={setValues} save={saveOccurrence} pending={update.isPending} /> : null}
            <EventOrganizationAudience event={event} pending={update.isPending} onReconfigure={access.edit ? () => update.mutate({ registration_audience: "participating_organizations" }) : undefined} />
            <EventCrossLinks makerspaceId={makerspaceId} eventId={event.id} />
            <EventEquipmentDesk makerspaceId={makerspaceId} eventId={event.id} canEditWindow={access.edit && !readOnly} />
            <EquipmentSubjectReport tenant={makerspaceId} kind="event" id={event.id} />
            <RelatedFactsPanel tenant={makerspaceId} kind="event" id={event.id} />
          </> : null}
          <div hidden={tabs.active !== "overview"} className="grid gap-4">
            {access.publish && bookingsOn ? <EventVenueSummary makerspaceId={makerspaceId} eventId={event.id} active={tabs.active === "overview"} /> : null}
            <EventVenueBookingPanel makerspaceId={makerspaceId} eventId={event.id} readOnly={readOnly} active={tabs.active === "overview"} />
            {access.registrations && machinesOn ? <EventMachineUsePanel makerspaceId={makerspaceId} eventId={event.id} /> : null}
          </div>
          {access.registrations ? <EventRegistrationRoster key={eventId} visible={tabs.active === "registrations"} event={event} makerspaceId={makerspaceId} offlineCheckInEnabled={event.offline_checkin_enabled} showCheckIn={false} /> : null}
          {/* Parity E-F3 (B25, C16): the filtered guest list with counted presets, reply filter and per-event views. */}
          {access.registrations && tabs.active === "registrations" && enabledFeatures.includes("events.saved_views") ? <EventDisclosure title={t`Guest list views and exports`}>
            <EventStaffLists eventId={event.id} makerspaceId={makerspaceId} canSaveViews={access.manager} features={enabledFeatures} lists={["guests"]} /></EventDisclosure> : null}
          {surfaces.checkInTab ? <EventCheckInTab event={event} makerspaceId={makerspaceId} active={tabs.active === "checkin"} checkable={checkable} canManageStation={access.manager} /> : null}
          <EventDrawerMore event={event} makerspaceId={makerspaceId} access={access} surfaces={surfaces} section={tabs.section} sectionTabs={tabs.sectionTabs}
            hub={{ open: tabs.active === "more" && !tabs.section, links: tabs.links, group: tabs.group, href: tabs.hubHref }} readOnly={readOnly} onWebsitePublication={setWebsitePublication} onDeleted={onClose}
            settings={{ values, setValues, formError: fieldErrors(update.error).custom_form, save: () => { void saveOccurrence(); }, pending: update.isPending, invalidate: invalidateEvent, resetField: field => update.mutate({ inherit_fields: [field] }), complete: () => setConfirm("complete") }} />
          {tabs.section && sections[tabs.section] ? <EventProgrammePanel event={event} makerspaceId={makerspaceId} section={tabs.section} access={access} features={enabledFeatures} /> : null}
          {(tabs.section === "stage-forms" || tabs.section === "reimbursements") && sections[tabs.section]
            ? <EventAddonPanel key={`${event.id}:${tabs.section}`} event={event} makerspaceId={makerspaceId} section={tabs.section} access={access}
              staffClaims={(enabledFeatures ?? []).includes("events.staff_claims")} /> : null}
          {tabs.section && sections[tabs.section] ? <EventParticipationSection key={`${event.id}:l21a:${tabs.section}`} event={event} section={tabs.section} access={access} features={enabledFeatures} /> : null}
          <ChangedElsewhereNote show={changedElsewhere && !update.isPending} />
          {actionError ? <p role="alert" className="text-sm text-danger">{eventErrorText(actionError)}</p> : null}
        </div> : null} />
    </div>
    {drop.dialog}
    <EventPublishDialog open={confirm === "publish"} makerspaceId={makerspaceId} eventId={eventId} pending={publish.isPending} error={publish.error}
      onCancel={() => { publish.reset(); setConfirm(null); }}
      onPublish={options => publish.mutate({ ...websitePublication, ...options }, { onSuccess: () => setConfirm(null) })} />
    <EventVenueOffersDialog makerspaceId={makerspaceId} eventId={eventId} offers={offers} onClose={() => setOffers([])}
      onReviewFee={sections.tickets ? () => { setOffers([]); tabs.select("tickets"); } : undefined} />
    <ConfirmDialog open={confirm !== null && confirm !== "publish"} title={confirmCopy(confirm).title} message={confirmCopy(confirm).message} confirmLabel={confirmCopy(confirm).label} tone={confirm === "cancel" ? "danger" : "default"} pending={lifecycle.isPending} error={lifecycle.error ? new Error(eventErrorText(lifecycle.error)) : undefined}
      onCancel={() => { lifecycle.reset(); setConfirm(null); }} onConfirm={() => lifecycle.mutate(undefined, { onSuccess: () => setConfirm(null) })} />
  </ProgrammeSessionBoundary></EventTimeZone.Provider>;
}
