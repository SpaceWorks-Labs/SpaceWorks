// Event ID cards and ticket design, for every organiser who can edit the event. Cards go to
// confirmed registrants automatically once the card design is published (and every 15 min).
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { CardDesigner } from "../../../components/card-designer/CardDesigner";
import type { CardDesign } from "../../../components/card-designer/cardTypes";
import { useCardDesignQuery } from "../../../components/card-designer/designerApi";
import { Badge, ErrorBlock, OverflowMenu, SegmentedControl } from "../../../components/ui";
import { staffRequest, staffRequestBlob } from "../../../lib/api";
import { BulkPhotoUploadButton } from "../../cardEraser/BulkPhotoUploadButton";
import { CardJobList, JOB_LABELS, useStartCardJob } from "../../cards/cardJobs";
import { SheetPreviewDialog } from "../../cards/SheetPreviewDialog";
import { StaffPhotoDialog } from "../../cards/StaffPhotoDialog";
import { RoleBadgeTabs } from "../eventBadges/RoleBadgeTabs";
import { EventCardApproval } from "./EventCardApproval";
import { EventCardExtras } from "./EventCardExtras";
import { TicketTypeDesigns } from "./TicketTypeDesigns";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type EventCard = { id: number; registration: number | null; role: string; printed_name: string; status: "active" | "revoked";
  valid_until: string | null; issued_at: string; revoked_at: string | null; photo_set: boolean };
const ROLES = ["attendee", "speaker", "mentor", "judge", "volunteer", "crew"] as const;
const ROLE_LABELS: Record<typeof ROLES[number], () => { one: string; many: string }> = {
  attendee: () => ({ one: t`Attendee`, many: t`Attendees` }), speaker: () => ({ one: t`Speaker`, many: t`Speakers` }),
  mentor: () => ({ one: t`Mentor`, many: t`Mentors` }), judge: () => ({ one: t`Judge`, many: t`Judges` }),
  volunteer: () => ({ one: t`Volunteer`, many: t`Volunteers` }), crew: () => ({ one: t`Crew`, many: t`Crew` }) };

export function EventCardsPanel({ eventId, eventStatus, features, makerspaceId }: { eventId: number; eventStatus: string; features: readonly string[]; makerspaceId?: number }) {
  const designs = useQuery({ queryKey: ["event-card-designs", eventId],
    queryFn: () => staffRequest<Partial<Record<"event_card" | "event_ticket", CardDesign>>>(`/admin/events/${eventId}/card-designs`) });
  const cardsOn = features.includes("events.id_cards");
  const [view, setView] = useState<"cards" | "design" | "ticket">(cardsOn ? "cards" : "ticket");
  if (designs.isLoading) return <LogoLoader size={48} className="min-h-40 py-3" />;
  if (designs.isError || !designs.data) return <ErrorBlock error={designs.error} resource={t`event card designs`} onRetry={() => { void designs.refetch(); }} />;
  const options = [...(designs.data.event_card ? [{ value: "cards", label: t`ID cards` }, { value: "design", label: t`Card design` }] : []),
    ...(designs.data.event_ticket ? [{ value: "ticket", label: t`Ticket design` }] : [])];
  if (!options.length) return null;
  const card = designs.data.event_card;
  const ticket = designs.data.event_ticket;
  return <section className="grid gap-4" aria-label={t`Event cards and tickets`}>
    <h3 className="text-lg font-semibold text-ink">{t`Cards and tickets`}</h3>
    <SegmentedControl label={t`Cards and tickets`} value={view} options={options} onChange={(value) => setView(value as typeof view)} />
    {view === "cards" && card ? <><EventCardList eventId={eventId} eventStatus={eventStatus} designId={card.id} makerspaceId={makerspaceId} /><EventCardExtras eventId={eventId} /></> : null}
    {view === "design" && card ? <>
      <EventCardApproval eventId={eventId} />
      {features.includes("events.badge_designer") ? <RoleBadgeTabs eventId={eventId} makerspaceId={makerspaceId} />
        : <CardDesigner key={card.id} designId={card.id} makerspaceId={makerspaceId} canEdit={card.can_edit} title={t`Event card design`} />}
    </> : null}
    {view === "ticket" && ticket ? <>
      <EventCardApproval eventId={eventId} />
      <p className="text-sm text-muted">{t`The published ticket is attached as a PDF to each confirmation email.`}</p>
      {/* Parity D17 (E-F5): a design per ticket type, picked here; the event's design stays the default. */}
      <TicketTypeDesigns eventId={eventId} makerspaceId={makerspaceId} eventDesign={ticket} ticketTypesOn={features.includes("events.ticket_types")} />
    </> : null}
  </section>;
}

function EventCardList({ eventId, eventStatus, designId, makerspaceId }: { eventId: number; eventStatus: string; designId: number; makerspaceId?: number }) {
  const design = useCardDesignQuery(designId);
  const published = Boolean(design.data?.published_at);
  const canIssueOrPrint = eventStatus === "published" || eventStatus === "completed";
  const client = useQueryClient();
  const key = ["event-id-cards", eventId];
  const cards = useQuery({ queryKey: key, queryFn: () => staffRequest<EventCard[]>(`/admin/events/${eventId}/id-cards`) });
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const issue = useMutation({ mutationFn: () => staffRequest<{ issued: number; revoked: number }>(`/admin/events/${eventId}/id-cards`, { method: "POST" }), onSuccess: refresh });
  const revoke = useMutation({ mutationFn: ({ id, reason }: { id: number; reason: string }) =>
    staffRequest(`/admin/event-id-cards/${id}/revoke`, { method: "POST", body: JSON.stringify({ reason }) }), onSuccess: refresh });
  const role = useMutation({ mutationFn: ({ id, value }: { id: number; value: string }) =>
    staffRequest(`/admin/event-id-cards/${id}`, { method: "PATCH", body: JSON.stringify({ role: value }) }), onSuccess: refresh });
  // Decision 2197: a card someone revoked stays revoked until staff give it back here.
  const reissue = useMutation({ mutationFn: (id: number) => staffRequest(`/admin/event-id-cards/${id}/reissue`, { method: "POST" }), onSuccess: refresh });
  const jobsPath = `/admin/events/${eventId}/card-jobs`;
  const startJob = useStartCardJob(jobsPath);
  const [revoking, setRevoking] = useState<EventCard | null>(null);
  const [reason, setReason] = useState("");
  useUnsavedWork(Boolean(revoking) && reason !== "");
  const [photoFor, setPhotoFor] = useState<EventCard | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [printRole, setPrintRole] = useState("");
  const [printCheckIn, setPrintCheckIn] = useState<"" | "in" | "out">("");
  const printFilter = { status: "active" as const, ...(printRole ? { roles: [printRole] } : {}),
    ...(printCheckIn ? { checked_in: printCheckIn === "in" } : {}) };
  const download = useMutation({ mutationFn: async (row: EventCard) => {
    const url = URL.createObjectURL(await staffRequestBlob(`/admin/event-id-cards/${row.id}/download?format=pdf`));
    Object.assign(document.createElement("a"), { href: url, download: `event-card-${row.id}.pdf` }).click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } });
  const rows = cards.data ?? [];
  return <div className="grid gap-3">
    {!canIssueOrPrint ? <p className="text-sm text-warn-ink">{eventStatus === "cancelled" ? t`Card issuance and printing are closed because this event was cancelled.` : t`Publish the event to issue or print cards.`}</p>
      : !published ? <p className="text-sm text-warn-ink">{t`Publish the card design to start issuing cards.`}</p> : null}
    <div className="flex flex-wrap items-end gap-2">
      <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Print for`}</span>
        <select className="desk-input min-h-11" disabled={!canIssueOrPrint} value={printRole} onChange={(event) => setPrintRole(event.target.value)}>
          <option value="">{t`Every role`}</option>
          {ROLES.map((value) => <option key={value} value={value}>{ROLE_LABELS[value]().many}</option>)}
        </select></label>
      <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Check-in`}</span>
        <select className="desk-input min-h-11" disabled={!canIssueOrPrint} value={printCheckIn} onChange={(event) => setPrintCheckIn(event.target.value as typeof printCheckIn)}>
          <option value="">{t`Everyone`}</option><option value="in">{t`Checked in`}</option><option value="out">{t`Not checked in yet`}</option>
        </select></label>
    </div>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-primary min-h-11" disabled={!canIssueOrPrint || !published || issue.isPending} onClick={() => issue.mutate()}>
        {issue.isPending ? <><BoxArt size={16} mono />{t`Issuing…`}</> : t`Issue cards now`}</button>
      <button type="button" className="desk-button min-h-11" disabled={!canIssueOrPrint || !rows.length} onClick={() => setPreviewing(true)}>
        {JOB_LABELS.bulk_sheet}…</button>
      <button type="button" className="desk-button min-h-11" disabled={!canIssueOrPrint || !rows.length} onClick={() => startJob.mutate({ kind: "zip", ...printFilter })}>
        {JOB_LABELS.zip}</button>
      {makerspaceId && rows.length ? <BulkPhotoUploadButton makerspaceId={makerspaceId} kind="event_card" eventId={eventId} onDone={() => void refresh()} /> : null}
    </div>
    {issue.data ? <LiveStatus className="text-sm text-muted">{t`${ph({ issued: issue.data.issued })} issued, ${ph({ revoked: issue.data.revoked })} withdrawn.`}</LiveStatus> : null}
    <ErrorBlock error={issue.error ?? revoke.error ?? reissue.error ?? role.error ?? startJob.error ?? download.error} />
    <ErrorBlock error={cards.error} resource={t`event cards`} onRetry={() => { void cards.refetch(); }} />
    <CardJobList listPath={jobsPath} />
    <SheetPreviewDialog open={canIssueOrPrint && previewing} onClose={() => setPreviewing(false)} filter={printFilter} jobsPath={jobsPath}
      previewPath={`${jobsPath}/preview`} title={printRole || printCheckIn ? t`Print sheet: the chosen event cards` : t`Print sheet: all active event cards`} />
    <StaffPhotoDialog holderName={photoFor?.printed_name ?? null} photoPath={`/admin/event-id-cards/${photoFor?.id}/photo`} photoSet={photoFor?.photo_set}
      onClose={() => setPhotoFor(null)} onSaved={() => { setPhotoFor(null); void refresh(); }} />
    {revoking ? <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault();
      revoke.mutate({ id: revoking.id, reason: reason.trim() }, { onSuccess: () => { setRevoking(null); setReason(""); } }); }}>
      <label className="grid flex-1 gap-1 text-xs font-semibold text-muted"><span>{t`Why revoke ${ph({ printedName: revoking.printed_name })}'s card?`}</span>
        <input className="desk-input min-h-11" value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} /></label>
      <button type="submit" className="desk-button-danger min-h-11" disabled={reason.trim().length < 3 || revoke.isPending}>{t`Revoke card`}</button>
      <button type="button" className="desk-button min-h-11" onClick={() => setRevoking(null)}>{t`Cancel`}</button>
    </form> : null}
    <ul className="grid gap-2">
      {cards.isLoading ? <li><LogoLoader label={t`Loading event cards…`} size={48} className="min-h-16 py-3" /></li> : null}
      {cards.isSuccess && !rows.length ? <li className="text-sm text-muted">{t`No cards yet.`}</li> : null}
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-control border border-line bg-panel p-3">
        <span className="min-w-0 flex-1 text-sm text-ink">{row.printed_name}</span>
        <select className="desk-input min-h-11" aria-label={t`Role for ${ph({ printedName: row.printed_name })}`} value={row.role} disabled={row.status !== "active"}
          onChange={(event) => role.mutate({ id: row.id, value: event.target.value })}>
          {ROLES.map((value) => <option key={value} value={value}>{ROLE_LABELS[value]().one}</option>)}</select>
        <Badge tone={row.status === "active" ? "success" : "danger"}>{row.status === "active" ? t`Active` : t`Revoked`}</Badge>
        {row.status === "active" ? <OverflowMenu label={t`Actions for ${ph({ printedName: row.printed_name })}`} actions={[
          ...(canIssueOrPrint ? [{ label: t`Download PDF`, onClick: () => download.mutate(row) }] : []),
          { label: row.photo_set ? t`Replace photo` : t`Take or upload photo`, confirms: true, onClick: () => setPhotoFor(row) },
          { label: t`Revoke`, confirms: true, tone: "danger", onClick: () => { setReason(""); setRevoking(row); } }]} /> : null}
        {row.status === "revoked" && canIssueOrPrint && !rows.some((other) => other.status === "active" && other.registration === row.registration)
          ? <button type="button" className="desk-button min-h-11" disabled={reissue.isPending} onClick={() => reissue.mutate(row.id)}
            aria-label={t`Reissue card for ${ph({ printedName: row.printed_name })}`}>{t`Reissue`}</button> : null}
      </li>)}
    </ul>
  </div>;
}
