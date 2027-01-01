import { t } from "@lingui/core/macro";
import { refusalText } from "../inventory/publicErrorState";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { EmptyState, ErrorText } from "../../components/ui";
import { getAccessToken, memberRequest, refreshAccessToken, StructuredApiError } from "../../lib/api";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { EventHistoryLists } from "./EventHistoryLists";
import { useMemberEventHistoryPage, type HistoryCursor } from "./eventHistoryApi";
import { JoinButton } from "../community/member/JoinButton";
import { isRetryable, isSurfaceOff } from "../../lib/api/errors";
import { MyCertificates } from "../members/certificates/MyCertificates";
import { WokuPose } from "../../components/delight/WokuPose";

/**
 * `member/events/history`: the events this account registered for or spoke at here. It sits
 * beside the ticket page rather than inside the membership dashboard, because an account-only
 * attendee — no membership, possibly no membership module — must be able to reach it too.
 */
export function MemberEventHistoryPage() {
  const { slug } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const bootstrap = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const makerspaceId = tenant.mode === "single" ? tenant.makerspaceId : bootstrap.data?.makerspace.id;
  const space = tenant.mode === "single" ? tenant.bootstrap : bootstrap.data;
  const spaceName = space?.branding?.display_name || space?.makerspace.name || t`Makerspace`;
  const [restoring, setRestoring] = useState(!getAccessToken());
  // eslint-disable-next-line react-hooks/exhaustive-deps -- restoring is read only as its mount-time value: one token restore per mount, and re-running after setRestoring(false) would refresh the token again
  useEffect(() => { if (restoring) refreshAccessToken().finally(() => setRestoring(false)); }, []);
  const identity = useQuery({ queryKey: ["member", "history-account"], queryFn: () => memberRequest<{ id: number }>("/auth/me"),
    enabled: !restoring, retry: false, staleTime: 0, gcTime: 0, refetchOnMount: "always" });
  // line-web-02-r3 F3: page through each list instead of stopping at the newest 50.
  const [cursor, setCursor] = useState<HistoryCursor>({ list: "registrations", page: 1 });
  const history = useMemberEventHistoryPage(makerspaceId ?? undefined, identity.data?.id, !restoring && Boolean(identity.data?.id), cursor);
  const attended = history.data?.registrations.results?.find((row) => row.status === "attended");
  const error = identity.error || history.error;
  const status = error instanceof StructuredApiError ? error.status : undefined;
  // 403: known here, but no registration or talk yet. 404 on the list: nothing to do with this space so far.
  const nothingYet = status === 403 || (status === 404 && !identity.error && !isSurfaceOff(error));
  if (status === 401) return <MemberAuthPanel makerspaceSlug={makerspaceSlug}
    tenantBrand={space ? { name: spaceName, logo: space.branding?.logo_url || space.makerspace.logo_url || undefined } : undefined}
    onAuthenticated={() => { void identity.refetch(); }} />;
  return <CenteredCardLayout width="wide" eyebrow={spaceName} title={t`Your event history`}
    state={restoring || identity.isLoading || history.isLoading || bootstrap.isLoading ? { status: "loading" } : { status: "ready" }}
    body={t`Events you registered for or spoke at in this space.`}
    content={<div className="grid gap-4">
      {nothingYet ? <EmptyState mascot={<WokuPose pose="nothing-here" />} message={t`No event history here yet. Events you register for or speak at will appear here.`} /> : null}
      {error && !nothingYet ? <ErrorText message={isRetryable(error) ? t`Couldn't load your event history. Try again.`
        : isSurfaceOff(error) ? t`Events aren't turned on at this makerspace.` : refusalText(error)} onRetry={[identity.error, history.error].filter(Boolean).some(isRetryable) ? () => { void (identity.error ? identity.refetch() : history.refetch()); } : undefined} /> : null}
      {bootstrap.error ? <ErrorText message={isRetryable(bootstrap.error) ? (t`Unable to load this makerspace.`) : refusalText(bootstrap.error)} onRetry={isRetryable(bootstrap.error) ? () => { void bootstrap.refetch(); } : undefined} /> : null}
      {/* Decision 223 join funnel: an attendee who is not a member is offered a pre-filled membership request. */}
      {makerspaceId && attended && space?.features?.includes("membership.join_funnel") ? <section className="desk-panel grid gap-2 p-5" aria-label={t`Become a member`}>
        <h2 className="title-panel">{t`Become a member`}</h2><p className="text-sm text-muted">{t`Enjoyed the event? Join to use the space and borrow between events.`}</p>
        <JoinButton makerspaceId={makerspaceId} source={{ registration_id: attended.registration_id }} memberHref={tenantPath("member")} /></section> : null}
      {history.data ? <EventHistoryLists history={history.data} ticketHref={id => tenantPath(`member/events/${id}/ticket`)} paging={history.isFetching}
        pages={{ registrations: cursor.list === "registrations" ? cursor.page : 1, speaking: cursor.list === "speaking" ? cursor.page : 1 }}
        onPage={(list, page) => setCursor({ list, page })} emptyMessage={t`No event history here yet. Events you register for or speak at will appear here.`} /> : null}
      {/* persona-fx-public F3: an account-only guest's certificates live here, not only in the membership dashboard. */}
      {makerspaceId && identity.data?.id ? <section className="grid gap-3" aria-labelledby="history-certificates"><h2 id="history-certificates" className="title-panel">{t`Certificates`}</h2>
        <MyCertificates makerspaceId={makerspaceId} /></section> : null}
    </div>}
    primary={{ label: t`See events`, href: tenantPath("events") }} />;
}
