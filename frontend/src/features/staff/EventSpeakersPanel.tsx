import { useEventDateTime } from "../events/EventTimeInput";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog, StatusPill } from "../../components/ui";
import type { Tone } from "../../components/ui/types";
import { EventPanelPager } from "./EventPanelPager";
import { useUnitLimited } from "./units/unitLimit";
import { AssignSpeakerForm, InviteSpeakerForm, type SpeakerSection } from "./EventSpeakerForms";
import { useEventSpeakers, useRemoveSpeaker, type EventSpeaker } from "./eventSpeakersApi";
import { useEventWebsite } from "./eventWebsiteApi";
import { panelEmpty, panelRow } from "./eventPanelStyles";
import { eventErrorText } from "./eventUi";
import { LogoLoader } from "../../components/LogoLoader";
import { useStepBackPage } from "../../lib/useStepBackPage";

const speakerStatus = (): Record<EventSpeaker["status"], { label: string; tone: Tone }> => ({
  linked: { label: t`Linked`, tone: "success" },
  invited: { label: t`Invited`, tone: "warn" },
  removed: { label: t`Removed`, tone: "neutral" },
});

/** The server hides the account of a linked speaker outside a unit-limited reader's unit; the public credit stays. */
const outsideUnit = (row: EventSpeaker) => !row.user && Boolean(row.linked_via);

function speakerMeta(row: EventSpeaker, dateTime: (value: string) => string) {
  const parts = [row.user ? t`Account: ${ph({ userDisplayName: row.user.display_name })}` : outsideUnit(row) ? t({ id: "events.speakers.outsideUnit", message: "Not in your unit. Ask staff of the whole space to change this." }) : row.claim_expires_at ? t`Claim link expires ${ph({ claimExpiresAt: dateTime(row.claim_expires_at) })}` : t`Not yet claimed`];
  if (row.linked_via === "claimed") parts.push(t`Claimed the link`);
  if (row.section_slug) parts.push(t`Website profile: ${ph({ sectionSlug: row.section_slug })}`);
  if (row.grants_check_in && row.status !== "removed") parts.push(t`Can check people in`);
  return parts.join(" · ");
}

/** The website's speaker sections, so a speaker can be tied to their public profile. */
function useSpeakerSections(eventId: number, makerspaceId: number, websiteEnabled: boolean): SpeakerSection[] {
  const website = useEventWebsite({ kind: "events", id: eventId, makerspaceId }, websiteEnabled);
  return (website.data?.sections ?? []).filter((row) => row.kind === "speaker").map((row) => ({ slug: row.slug, title: row.title }));
}

/** Who speaks at this event. A linked speaker shows the event on their history; check-in is an opt-in extra. */
export function EventSpeakersPanel({ eventId, makerspaceId, websiteEnabled, disabled = false }: {
  eventId: number; makerspaceId: number; websiteEnabled: boolean; disabled?: boolean;
}) {
  const [page, setPage] = useState(1);
  const dateTime = useEventDateTime();
  const unitLimited = useUnitLimited(makerspaceId, !disabled);
  const speakers = useEventSpeakers(eventId, page);
  useStepBackPage(speakers, page, setPage);
  const remove = useRemoveSpeaker(eventId);
  const sections = useSpeakerSections(eventId, makerspaceId, websiteEnabled);
  const [removing, setRemoving] = useState<EventSpeaker | null>(null);
  const rows = speakers.data?.results ?? [];
  return <section className="grid gap-4" aria-label={t`Event speakers`}>
    <div><h3 className="title-section">{t`Speakers`}</h3>
      <p className="mt-1 text-sm text-muted">{t({ id: "events.speakers.intro", message: "Link speakers to their accounts so the talk appears in their event history. Removing a speaker ends the check-in access their speaker role gave. Access granted on the Team tab stays." })}</p></div>
    {!disabled ? <div className="grid gap-4 lg:grid-cols-2">
      <AssignSpeakerForm eventId={eventId} sections={sections} disabled={disabled} unitLimited={unitLimited} />
      <InviteSpeakerForm eventId={eventId} sections={sections} disabled={disabled} unitLimited={unitLimited} />
    </div> : null}
    {speakers.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(speakers.error)}</p> : null}
    {remove.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(remove.error)}</p> : null}
    {speakers.isLoading ? <LogoLoader label={t`Loading speakers…`} size={48} className="min-h-16 py-3" /> : null}
    {speakers.isSuccess && !rows.length ? <p className={panelEmpty}>{t`No speakers yet. Assign an account or create a claim link.`}</p> : null}
    {rows.length ? <ul className="grid gap-3" aria-label={t`Speakers`}>{rows.map((row) => <li key={row.id} className={panelRow}>
      <div className="min-w-0"><p className="title-section break-words">{row.display_name}</p>
        <p className="mt-1 text-sm text-muted [overflow-wrap:anywhere]">{speakerMeta(row, dateTime)}</p></div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill label={speakerStatus()[row.status]?.label ?? row.status} tone={speakerStatus()[row.status]?.tone ?? "neutral"} />
        {row.status !== "removed" && !disabled && !outsideUnit(row) ? <button className="desk-button-danger-outline" type="button" disabled={remove.isPending} onClick={() => { remove.reset(); setRemoving(row); }}>{t`Remove ${ph({ displayName: row.display_name })}`}</button> : null}
      </div>
    </li>)}</ul> : null}
    <EventPanelPager page={page} setPage={setPage} count={speakers.data?.count} previous={speakers.data?.previous} next={speakers.data?.next} />
    <ConfirmDialog open={removing !== null} title={t`Remove speaker`} tone="danger" confirmLabel={t`Remove speaker`} pending={remove.isPending}
      message={removing?.display_name
        ? t({ id: "events.speakers.removeNamed", message: `Remove ${ph({ removingDisplayName: removing.display_name })} from the event? An unclaimed link stops working. Check-in access from the speaker role ends; access granted on the Team tab stays.` })
        : t({ id: "events.speakers.removeUnnamed", message: "Remove this speaker from the event? An unclaimed link stops working. Check-in access from the speaker role ends; access granted on the Team tab stays." })}
      onCancel={() => setRemoving(null)} onConfirm={() => { if (removing) remove.mutate(removing.id, { onSettled: () => setRemoving(null) }); }} />
  </section>;
}
