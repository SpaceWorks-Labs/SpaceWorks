import { t } from "@lingui/core/macro";
import { RouteLink } from "../../components/ui/RouteLink";
import { useProjectNoticeCount } from "../showcase/noticesApi";

/**
 * "You in this space": one row of links to everything the member holds here that is not an activity history
 * (those are `MemberHistoryLinks`): membership and plan, ID card and photo, profile with skills and projects, machine
 * access and certifications, notices. Each destination is an existing panel; this only routes to it, gated by the
 * same modules the panels themselves check. The profile link carries the count of unseen project notices.
 */
export function MemberProfileLinks({ slug, modules = [], features = [] }: { slug: string; modules?: string[]; features?: string[] }) {
  const base = `${slug ? `/m/${slug}` : ""}/member`;
  const portal = `${base}/account-portal`;
  const notices = useProjectNoticeCount(true);
  const links = [
    // The Membership section of the account page exists only with account self-service (same switches as MemberAccountPage).
    ...(modules.includes("membership") && modules.includes("member_accounts") && features.includes("membership.self_service")
      ? [{ label: t`Membership, plan and pauses`, href: `${base}/account?section=membership` }] : []),
    ...(modules.includes("membership") ? [
      { label: t`ID card and photo`, href: `${portal}?section=card` },
      { label: t`Profile, skills and projects`, href: `${portal}?section=profile`, badge: notices.data ?? 0 },
    ] : []),
    ...(modules.includes("machines") ? [{ label: t`Machine access and certifications`, href: `${portal}?section=machine-access` }] : []),
    ...(features.includes("membership.showcase") ? [{ label: t`Community and showcase`, href: `${portal}?section=community` }] : []),
    ...(modules.includes("notifications") ? [{ label: t`Notices`, href: `${base}/inbox?section=notices` }] : []),
  ];
  if (!links.length) return null; // never an empty panel
  return <section className="desk-panel grid gap-3 p-4 sm:p-5" aria-labelledby="own-profile-links-heading">
    <h2 className="title-panel" id="own-profile-links-heading">{t`You in this space`}</h2>
    <p className="text-sm text-muted">{t`Your membership, card, profile, skills, projects and machine access, in one place.`}</p>
    <nav aria-label={t`Your membership and profile`} className="flex flex-wrap gap-3">{links.map(link =>
      <RouteLink key={link.href} className="desk-button" href={link.href}>{link.label}{link.badge ? " " : ""}
        {link.badge ? <span className="ml-2 rounded-full bg-accent-soft px-2 text-xs tabular-nums text-accent-ink">{link.badge}
          <span className="sr-only">{t` new project notices`}</span></span> : null}</RouteLink>)}</nav>
  </section>;
}
