import { t } from "@lingui/core/macro";
import { RouteLink } from "../../components/ui/RouteLink";
import { lendingOn } from "./MemberPortalTabs";

/** Owner history destinations; the core money ledger never depends on membership or the rail. */
/** `eventRoles` comes from the member activity payload: the review / speaker links show only when the member has such rows here. */
export function MemberHistoryLinks({ slug, modules = [], features = [], eventRoles, holding = false }: {
  /** Something is still out: the way to it stays while lending is off (decision 2403). */
  holding?: boolean;
  slug: string; modules?: string[]; features?: string[]; eventRoles?: { application_review_stages: number; speaker_slots: number };
}) {
  const base = `${slug ? `/m/${slug}` : ""}/member`;
  const links = [
    ...(holding || lendingOn(modules, features) ? [{ label: t`Borrowing history`, href: `${base}/loans/history` }] : []),
    ...(modules.includes("events") ? [{ label: t`Event history`, href: `${base}/events/history` }] : []),
    ...(modules.includes("events") && features.includes("events.orders") ? [{ label: t`Ticket orders`, href: `${base}/orders` }] : []),
    ...(modules.includes("bookings") ? [{ label: t`Booking history`, href: `${base}/bookings?period=past` }] : []),
    ...(modules.includes("shop") ? [{ label: t`Shop orders`, href: `${base}/shop-orders` }] : []),
    ...(modules.includes("machine_service") ? [{ label: t`Machine jobs`, href: `${base}/machine-jobs` }] : []),
    ...(modules.includes("machines") && features.includes("machines.supervised_sessions") ? [{ label: t`Supervised sessions`, href: `${base}/supervised-sessions` }] : []),
    ...(modules.includes("events") && eventRoles?.application_review_stages ? [{ label: t`Application reviews`, href: `${base}/application-reviews` }] : []),
    ...(modules.includes("events") && eventRoles?.speaker_slots ? [{ label: t`Speaker slots`, href: `${base}/speaker-claim` }] : []),
    { label: t`Payments & receipts`, href: `${base}/payments` },
  ];
  return <section className="desk-panel grid gap-3 p-4 sm:p-5" aria-labelledby="own-history-heading">
    <h2 className="title-panel" id="own-history-heading">{t`Your history`}</h2>
    <p className="text-sm text-muted">{t`Open your own activity, orders, payments and receipts in this space.`}</p>
    <nav aria-label={t`Your activity history`} className="flex flex-wrap gap-3">{links.map(link =>
      <RouteLink key={link.href} className="desk-button" href={link.href}>{link.label}</RouteLink>)}</nav>
  </section>;
}
