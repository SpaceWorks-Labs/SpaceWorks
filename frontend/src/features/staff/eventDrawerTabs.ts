import { t } from "@lingui/core/macro";
import { useOpsTabs } from "./opsPresentation";
import type { StaffEvent } from "./eventsApi";
import type { eventAccess } from "./eventStaffPermissions";

/**
 * Everything past the day-of-event work, grouped into the event's sub-areas. `?eventTab=more`
 * opens the hub (EventMoreHub) listing each group; a section's sub-navigation shows only its group.
 */
export const MORE_GROUPS = ["guests", "programme", "people", "setup"] as const;
export type MoreGroup = typeof MORE_GROUPS[number];
export const MORE_SECTIONS = [
  { key: "tickets", group: "guests" },
  { key: "broadcasts", group: "guests" },
  { key: "feedback", group: "guests" },
  // Lane L21a: extra check-in lists (swag, meals, workshops).
  { key: "checkin-lists", group: "guests" },
  { key: "applications", group: "programme" },
  { key: "programme-teams", group: "programme" },
  { key: "judging", group: "programme" },
  { key: "mentor-desk", group: "programme" },
  { key: "stage-forms", group: "programme" },
  { key: "programme-setup", group: "programme" },
  { key: "team", group: "people" },
  // Lane L21a: the event crew.
  { key: "crew", group: "people" },
  { key: "volunteers", group: "people" },
  { key: "speakers", group: "people" },
  { key: "reimbursements", group: "people" },
  { key: "settings", group: "setup" },
  { key: "website", group: "setup" },
  { key: "certificates", group: "setup" },
  { key: "analytics", group: "setup" },
] as const;
export type MoreSection = typeof MORE_SECTIONS[number]["key"];

/** Labels are built at render time so a language switch re-translates them. */
export function moreSectionLabel(key: MoreSection): string {
  switch (key) {
    case "tickets": return t`Tickets & invites`;
    case "broadcasts": return t`Broadcasts`;
    case "feedback": return t`Feedback`;
    case "checkin-lists": return t`Check-in lists`;
    case "applications": return t`Applications`;
    case "programme-teams": return t`Teams and projects`;
    case "judging": return t`Judging`;
    case "mentor-desk": return t`Mentor Desk`;
    case "stage-forms": return t`Stage forms`;
    case "programme-setup": return t`Programme setup`;
    case "team": return t`Team`;
    case "crew": return t`Crew`;
    case "volunteers": return t`Volunteers`;
    case "speakers": return t`Speakers`;
    case "reimbursements": return t`Travel support`;
    case "settings": return t`Settings`;
    case "website": return t`Website`;
    case "certificates": return t`Certificates and ID cards`;
    case "analytics": return t`Analytics`;
  }
}

export function moreGroupLabel(group: MoreGroup): string {
  switch (group) {
    case "guests": return t`Guests and tickets`;
    case "programme": return t`Programme`;
    case "people": return t`People`;
    case "setup": return t`Setup and results`;
  }
}

export const moreGroupOf = (key: MoreSection): MoreGroup => MORE_SECTIONS.find(section => section.key === key)!.group;

/** Credential tools keep their independent switches and the existing event grants. */
export function eventCredentialTools(event: StaffEvent | undefined, access: ReturnType<typeof eventAccess>, features: readonly string[]) {
  const certificates = Boolean(event?.ticketing_features?.includes("events.certificate_designer"))
    && (access.edit || access.manager || access.checkIn);
  const cards = access.edit && features.includes("events.id_cards");
  const tickets = access.edit && features.includes("events.ticket_designs");
  const label = certificates
    ? cards && tickets ? t`Certificates, cards and tickets` : cards ? t`Certificates and ID cards`
      : tickets ? t`Certificates and tickets` : t`Certificates`
    : cards && tickets ? t`Cards and tickets` : cards ? t`ID cards` : t`Ticket design`;
  return { certificates, cards, tickets, label };
}

/**
 * Which drawer surfaces this viewer may open. Every gate mirrors the event staff grant the API
 * enforces, so a grant-only staffer sees exactly the sections whose actions they hold.
 */
export function eventDrawerSurfaces(event: StaffEvent | undefined, access: ReturnType<typeof eventAccess>, enabledFeatures: readonly string[] = [],
  enabledModules: readonly string[] = []) {
  const ticketing = event?.ticketing_features ?? [];
  const credentials = eventCredentialTools(event, access, enabledFeatures);
  const checkable = event?.status === "published" || event?.status === "completed";
  const invites = access.invitations && ticketing.includes("events.invites");
  // A21: manage_registrations may read ticket types (the list route allows it); only managers change them.
  const ticketTypes = (access.manager || access.registrations) && ticketing.includes("events.ticket_types");
  const ticketTypesReadOnly = !access.manager;
  const promos = access.manager && ticketing.includes("events.promo_codes");
  // Applications run on hackathons and, with events.applications, on any one-off event (#128 C-32).
  const admission = enabledFeatures.includes("events.hackathons") || enabledFeatures.includes("events.applications");
  const attendance = enabledFeatures.includes("events.attendance_confirmation") && access.registrations;
  const sections: Record<MoreSection, boolean> = {
    tickets: invites || ticketTypes || promos,
    speakers: access.edit || access.manager,
    feedback: access.edit || access.registrations,
    broadcasts: (access.registrations && Boolean(event?.broadcasts_enabled)) || attendance,
    analytics: Boolean(event?.report_features?.includes("analytics")),
    website: ticketing.includes("events.website") && (access.edit || access.publish),
    // Decision 15: a co-organizer holding manage_team reaches Team for helper invitations only.
    team: access.manager || access.teams,
    settings: access.edit || access.publish,
    applications: admission && (access.applications || access.hackathon),
    "programme-teams": enabledFeatures.includes("events.hackathons") && (access.teams || access.hackathon),
    judging: enabledFeatures.includes("events.hackathons") && (access.hackathon || access.judge || access.sponsor),
    "mentor-desk": enabledFeatures.includes("events.mentoring") && access.mentors,
    volunteers: enabledFeatures.includes("events.volunteering") && access.volunteers,
    certificates: credentials.certificates || credentials.cards || credentials.tickets,
    "programme-setup": admission && access.hackathon,
    // Stage forms are Events core; travel support needs its own module and the screening grant.
    "stage-forms": access.edit || access.registrations,
    reimbursements: enabledModules.includes("event_reimbursements") && (access.manager || access.reimbursements),
    crew: enabledFeatures.includes("events.crew") && access.volunteers,
    "checkin-lists": enabledFeatures.includes("events.checkin_lists") && access.checkIn,
  };
  return {
    ticketing, checkable, invites, ticketTypes, ticketTypesReadOnly, promos, sections, credentials,
    // Drafts keep the tab so check-in staff learn when it opens; cancelled events have no door.
    checkInTab: access.checkIn && (checkable || event?.status === "draft"),
  };
}

type Choice = { key: string; label: string; count?: number };
export type MoreSectionLink = { key: MoreSection; label: string; href: string; group: MoreGroup };

/**
 * Top tabs are Overview, Registrations, Check-in and More. Each More section keeps its own
 * `eventTab` value, so links written before the More tab existed (`?eventTab=tickets`,
 * `?eventTab=settings`, …) still open the right section. `?eventTab=more` opens the hub of
 * sub-areas, or the only section when the viewer holds just one. A section's sub-navigation
 * lists the sections of its own group, so the row stays short.
 */
export function useEventDrawerTabs(top: Choice[], sections: Record<MoreSection, boolean>, credentialsLabel?: string) {
  const available = MORE_SECTIONS.filter((section) => sections[section.key]).map((section) => ({
    key: section.key as MoreSection, group: section.group as MoreGroup,
    label: section.key === "certificates" && credentialsLabel ? credentialsLabel : moreSectionLabel(section.key) }));
  const more = available.length ? [{ key: "more", label: t`More` }] : [];
  const ops = useOpsTabs("eventTab", [...top, ...more, ...available], "overview");
  const section = ops.active === "more" ? available.length === 1 ? available[0].key : undefined
    : available.find((choice) => choice.key === ops.active)?.key;
  const group = section ? moreGroupOf(section) : undefined;
  const topKeys = new Set([...top, ...more].map((choice) => choice.key));
  const groupKeys = new Set<string>(available.filter((choice) => choice.group === group).map((choice) => choice.key));
  const links: MoreSectionLink[] = available.map((choice) => ({ ...choice, href: ops.href(choice.key) }));
  return {
    active: section || ops.active === "more" ? "more" : ops.active,
    section,
    group,
    tabs: ops.tabs.filter((tab) => topKeys.has(tab.key)),
    sectionTabs: ops.tabs.filter((tab) => groupKeys.has(tab.key)),
    /** Every held section with its link, for the More hub. */
    links,
    hubHref: ops.href("more"),
    select: ops.select,
    onClickCapture: ops.onClickCapture,
  };
}
