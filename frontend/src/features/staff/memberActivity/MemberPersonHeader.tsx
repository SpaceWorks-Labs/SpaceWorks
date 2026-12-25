import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { formatDate } from "../../../lib/format";
import { useCrossLink } from "../crossLinks/staffHref";
import { ActivityPage } from "../groupings/ActivityPage";
import type { MemberActivityPerson } from "./memberActivityApi";

const MEMBERSHIP_STATUS: Record<string, () => string> = {
  active: () => t`Active member`, revoked: () => t`Membership revoked`, pending: () => t`Membership pending`,
};

/**
 * DEEP-UX-3: the member 360 starts with WHO it is about -- name, membership, standing -- and the
 * next places a manager goes from here: the roster row and this member's history, which is every
 * entry about them (their membership charges too, not only edits of the row). Contact detail,
 * roles and the restriction reason arrive only for a viewer who manages members.
 */
export function MemberPersonHeader({ makerspaceId, person, userId, access, isMember }: {
  makerspaceId: number; person: MemberActivityPerson; userId: number; access?: string; isMember?: boolean;
}) {
  const link = useCrossLink();
  const membership = person.membership;
  const roster = membership?.roles ? link("members", { id: membership.id }) : undefined;
  const audit = membership ? undefined : link("audit", { targetType: "accounts.user", targetId: userId });
  const [historyOpen, setHistoryOpen] = useState(false);
  const status = membership ? (MEMBERSHIP_STATUS[membership.status]?.() ?? membership.status) : "";
  const facts = [
    person.display_name !== person.username ? `@${person.username}` : "",
    person.email ?? "",
    membership?.member_number ? t`Member no. ${ph({ memberNumber: membership.member_number })}` : "",
    membership?.joined_at ? t`Joined ${ph({ joinedAt: formatDate(membership.joined_at) })}` : "",
    membership?.roles?.length ? membership.roles.join(" + ") : "",
  ].filter(Boolean);
  return <header className="grid min-w-0 gap-2" aria-label={t`Person`}>
    <h2 className="title-panel [overflow-wrap:anywhere]">{person.display_name}</h2>
    {facts.length ? <p className="text-sm text-muted [overflow-wrap:anywhere]">{facts.join(" · ")}</p> : null}
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {membership ? <StatusPill tone={membership.status === "active" ? "success" : "neutral"} label={status} /> : null}
      {membership?.verified ? <StatusPill tone="success" label={t`Verified`} /> : null}
      {access === "restricted" ? <StatusPill tone="warn" label={t`Restricted: cannot borrow until cleared`} /> : null}
      {access === "suspended" ? <StatusPill tone="danger" label={t`Suspended`} /> : null}
      {isMember === false ? <span className="text-muted">{t`Account only, not a member of this space.`}</span> : null}
    </div>
    {person.restriction_reason ? <p className="text-sm text-warn-ink">{t`Reason: ${ph({ restrictionReason: person.restriction_reason })}`}</p> : null}
    {roster || audit ? <nav aria-label={t`About this person`} className="flex flex-wrap gap-3 text-sm font-semibold">
      {roster ? <RouteLink className="underline" href={roster}>{t`Open in member roster`}</RouteLink> : null}
      {audit ? <RouteLink className="underline" href={audit}>{t`Audit trail`}</RouteLink> : null}
    </nav> : null}
    {membership ? <div className="grid gap-3">
      <button type="button" className="desk-button w-fit" aria-expanded={historyOpen} onClick={() => setHistoryOpen(open => !open)}>
        {historyOpen ? t`Hide history` : t`Show history`}</button>
      {historyOpen ? <ActivityPage key={membership.id} makerspaceId={makerspaceId} membershipId={membership.id} /> : null}
    </div> : null}
  </header>;
}
