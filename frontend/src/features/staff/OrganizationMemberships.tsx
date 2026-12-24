import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";

import { EmptyState, ErrorBlock, ErrorText, ListRow, OverflowMenu, RelativeTime, StatusPill, PagePager } from "../../components/ui";
import { organizationActionLabel } from "./lifecycleLabels";
import type { OrganizationDetail } from "./organizationsApi";
import { useUpdateOrganizationMember } from "../organizations/organizationSelfServiceApi";
import { useOrganizationMemberships } from "./organizationsApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

const actionList = (actions: string[]) => actions.map(organizationActionLabel).join(", ") || t`none`;

export function OrganizationMemberships({ organization }: { organization: OrganizationDetail }) {
  const update = useUpdateOrganizationMember(organization.id);
  const [page, setPage] = useState(1);
  const enabled = organization.governance_actions.includes("manage_organization_members");
  const canGrant = organization.is_active && organization.review_status === "approved";
  const memberships = useOrganizationMemberships(organization.id, page, enabled);
  useStepBackPage(memberships, page, setPage);
  if (!enabled) return null;

  return (
    <section className="rounded-xl border border-line bg-bg p-4" aria-labelledby="organization-members-heading">
      <h3 className="title-section" id="organization-members-heading">{t`Memberships`}</h3>
      {memberships.isLoading ? <LogoLoader size={48} className="min-h-28 py-3" /> : null}
      {update.error ? <ErrorBlock className="mt-3" error={update.error} /> : null}
      <p className="mt-2 text-sm text-muted">{canGrant ? t`Invite another governor before removing the last governor. Changing authority requires recent identity verification.`
        : t`Only active, approved organizations can grant actions or reactivate members.`}</p>
      {memberships.error ? <ErrorText resource={t`organization members`} onRetry={isRetryable(memberships.error) ? () => { void memberships.refetch(); } : undefined} /> : null}
      {memberships.data && !memberships.data.results.length ? <EmptyState message={canGrant ? t`It's just you so far. Create an invitation to bring in your team.` : t`No organization members to show.`} /> : null}
      {memberships.data?.results.length ? (
        <div className="mt-3 grid gap-3">{memberships.data.results.map(member => <ListRow key={member.id}
          title={member.display_name || member.username}
          identity={{ kind: "avatar", name: member.display_name || member.username, seed: String(member.user_id) }}
          meta={<><span className="[overflow-wrap:anywhere]">{member.email}</span>{" · "}<Trans>Joined <RelativeTime date={member.created_at} inline /></Trans><br />{t`Governance: ${ph({ actionList: actionList(member.governance_actions) })}`}
            <br />{t`Makerspace actions: ${ph({ actionList: actionList(member.granted_actions) })}`}</>}
          right={<div className="flex flex-wrap items-center gap-2"><StatusPill label={member.status === "active" ? t`Active` : member.status === "suspended" ? t`Suspended` : member.status} tone={member.status === "active" ? "success" : "warn"} />
            {canGrant || member.status === "active" || member.governance_actions.length || member.granted_actions.length ? <OverflowMenu label={t`Manage ${ph({ memberDisplayName: member.display_name || member.username })}`} actions={[
              ...(member.status === "active" || canGrant ? [{ label: member.status === "active" ? t`Suspend` : t`Reactivate`, tone: member.status === "active" ? "danger" as const : "default" as const, pending: update.isPending,
                onClick: () => update.mutate({ memberId: member.id, status: member.status === "active" ? "suspended" : "active" }),
                ...(member.status === "active" ? { confirm: { title: t`Suspend this member?`, message: t`They lose this organization's authority until reactivated.`, confirmLabel: t`Suspend` } } : {}) }] : []),
              ...(["governance_actions", "granted_actions"] as const).flatMap(field =>
                [...new Set([...member[field], ...(canGrant ? organization[field] : [])])].map(action => ({
                  label: member[field].includes(action) ? t`Revoke: ${ph({ actionLabel: organizationActionLabel(action) })}` : t`Grant: ${ph({ actionLabel: organizationActionLabel(action) })}`,
                  pending: update.isPending,
                  confirm: member[field].includes(action)
                    ? { title: t`Take this away from ${ph({ memberDisplayName: member.display_name || member.username })}?`, message: t`They can no longer do this for ${ph({ organizationName: organization.name })}: ${ph({ actionLabel: organizationActionLabel(action) })}.`, confirmLabel: t`Take away` }
                    : { title: t`Give this to ${ph({ memberDisplayName: member.display_name || member.username })}?`, message: t`They will be able to do this for ${ph({ organizationName: organization.name })}: ${ph({ actionLabel: organizationActionLabel(action) })}.`, confirmLabel: t`Give` },
                  // Existing target actions stay revocable even when the actor
                  // lacks them; only held actions appear as possible additions.
                  onClick: () => update.mutate({ memberId: member.id, [field]: member[field].includes(action)
                    ? member[field].filter(value => value !== action) : [...member[field], action] }),
                }))),
            ]} /> : null}</div>} />)}</div>
      ) : null}
      {memberships.data ? (
        <div className="mt-3 grid gap-2">
          <p className="tabular-nums text-xs text-muted">{plural(ph({ count: memberships.data.count }), { one: "# member", other: "# members" })}</p>
          <PagePager page={page} setPage={setPage} count={memberships.data.count} next={memberships.data.next} />
        </div>
      ) : null}
    </section>
  );
}
