import { t } from "@lingui/core/macro";
import { Card } from "../../components/ui";
import { MORE_GROUPS, moreGroupLabel, type MoreGroup, type MoreSection, type MoreSectionLink } from "./eventDrawerTabs";

/** One line per section: what it holds, so staff can pick the right sub-area without opening each. */
function sectionPurpose(key: MoreSection): string {
  switch (key) {
    case "tickets": return t`Ticket types, invitations, promo codes and orders.`;
    case "broadcasts": return t`Email registrants and follow delivery.`;
    case "feedback": return t`Collect and read feedback after the event.`;
    case "checkin-lists": return t`Extra check-ins for swag, meals or workshops.`;
    case "applications": return t`Review applications and release decisions.`;
    case "programme-teams": return t`Teams, projects and submissions.`;
    case "judging": return t`Rounds, judges, scores, results and prizes.`;
    case "mentor-desk": return t`Mentors, help requests and assignments.`;
    case "stage-forms": return t`Forms participants complete at each stage.`;
    case "programme-setup": return t`Application form, stages and programme rules.`;
    case "team": return t`Organizers, collaborators and staff access.`;
    case "crew": return t`Who works the event and in which role.`;
    case "volunteers": return t`Volunteer postings, applications and shifts.`;
    case "speakers": return t`Invite speakers and keep their details current.`;
    case "reimbursements": return t`Travel support requests, claims and payouts.`;
    case "settings": return t`Registration, publishing and event rules.`;
    case "website": return t`The event's public page.`;
    case "certificates": return t`Certificates, ID cards and ticket designs.`;
    case "analytics": return t`Registration and attendance trends.`;
  }
}

const linkClass = "grid min-h-11 gap-0.5 rounded-lg border border-line px-3 py-2 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

/** The More tab's landing page: every section this viewer holds, grouped into the event's sub-areas. */
export function EventMoreHub({ links }: { links: MoreSectionLink[] }) {
  const groups = MORE_GROUPS.map(group => ({ group, links: links.filter(link => link.group === group) })).filter(row => row.links.length);
  return <div className="grid gap-4 md:grid-cols-2">
    {groups.map(({ group, links: rows }) => <Card key={group}>
      <section aria-labelledby={`event-more-${group}`} className="grid gap-3">
        <h2 id={`event-more-${group}`} className="title-panel">{moreGroupLabel(group)}</h2>
        <ul className="grid gap-2">{rows.map(link => <li key={link.key}>
          <a className={linkClass} href={link.href}><span className="font-semibold text-ink">{link.label}</span>
            <span className="text-sm text-muted">{sectionPurpose(link.key)}</span></a>
        </li>)}</ul>
      </section>
    </Card>)}
  </div>;
}

/** Above an open section: the way back to the hub, and which sub-area this section belongs to. */
export function EventMoreTrail({ group, hubHref }: { group: MoreGroup; hubHref: string }) {
  return <nav aria-label={t`Event sub-area`} className="flex flex-wrap items-center gap-2 text-sm">
    <a className="inline-flex min-h-11 items-center font-semibold text-accent-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" href={hubHref}>{t`All event tools`}</a>
    <span aria-hidden="true" className="text-muted">›</span><span className="text-ink">{moreGroupLabel(group)}</span>
  </nav>;
}
