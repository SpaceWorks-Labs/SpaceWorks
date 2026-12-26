import { t } from "@lingui/core/macro";
import { RouteLink } from "../../components/ui/RouteLink";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";

/** Above the charges of somebody whose membership has ended: what still works here, and what does not (decision 2382).
 *  Without a charge it never says "all settled": the space may still be ending one that nobody can pay any more. */
export function FormerMemberCharges({ slug, empty = false }: { slug: string; empty?: boolean }) {
  return <section className="desk-panel grid justify-items-start gap-3 p-5">
    <p className="text-sm text-muted">{empty
      ? t`Your membership here has ended. There is nothing for you to pay here now. If you have a question about money, contact the space.`
      : t`Your membership here has ended. You can still see and pay your own charges. To ask for a refund, contact the space.`}</p>
    <RouteLink className="desk-button" href={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/#contact`}>{t`Contact the space`}</RouteLink>
  </section>;
}

type OwnMembership = { makerspace: { slug: string; name: string }; membership_status: string };

/** The way back to the charges of spaces this person has left. A space's own domain shows that space only, so not there. */
export function LeftSpacePayments({ currentSlug, memberships }: { currentSlug: string; memberships: OwnMembership[] }) {
  const central = useOptionalTenant()?.mode === "central";
  const left = memberships.filter(row => row.membership_status === "revoked" && row.makerspace.slug !== currentSlug);
  if (!central || !left.length) return null;
  return <section className="desk-panel p-5" aria-labelledby="left-spaces-title">
    <h2 id="left-spaces-title" className="title-panel">{t`Payments at spaces you have left`}</h2>
    <p className="mt-1 text-sm text-muted">{t`You can still see and pay your own charges there.`}</p>
    <ul className="mt-4 flex flex-wrap gap-3">{left.map(({ makerspace: { slug, name } }) => <li key={slug}>
      <RouteLink className="desk-button" href={`${tenantPath("central", slug, "member")}/payments`}>{t`Payments at ${name}`}</RouteLink></li>)}</ul>
  </section>;
}
