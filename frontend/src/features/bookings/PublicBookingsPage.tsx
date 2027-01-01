import { ph, plural, t } from "@lingui/core/macro";
import { PublicLayout } from "../../components/layouts";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { PageMetadata } from "../../components/PageMetadata";
import { DiscoveryControls } from "../discovery/DiscoveryControls";
import { useDiscoveryState } from "../discovery/useDiscoveryState";
import { SpaceDiscoveryCalendar } from "./SpaceDiscoveryCalendar";
import { Navigate, useLocation, useParams, useSearchParams } from "react-router-dom";

import { EmptyState, ListRow, StatusPill } from "../../components/ui";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { RouteLink } from "../../components/ui/RouteLink";
import { publicErrorState } from "../inventory/publicErrorState";
import { BookingConfirmation } from "./BookingConfirmation";
import { spaceKindLabel } from "./bookingStatusLabel";
import { usePublicSpaces } from "./publicBookingsApi";
import { WokuPose } from "../../components/delight/WokuPose";

const KINDS: readonly string[] = ["dev_room", "bench", "meeting", "other", "machine"];

export function PublicBookingsPage() {
  const { slug } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const location = useLocation();
  const canonicalPath = location.pathname.replace(/\/$/, "") === tenantPath().replace(/\/$/, "") ? tenantPath() : tenantPath("bookings");
  const bootstrapQuery = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const brandStyle = useTenantBranding(bootstrap);
  const spaces = usePublicSpaces(makerspaceSlug);
  const discovery = useDiscoveryState(bootstrap?.makerspace.timezone);
  const visibleSpaces = (spaces.error ? [] : spaces.data ?? []).filter((space) =>
    `${space.name} ${space.description} ${space.location}`.toLowerCase().includes(discovery.query.trim().toLowerCase())
    && (!KINDS.includes(discovery.facet) || space.kind === discovery.facet));
  const [params] = useSearchParams();
  const activeToken = params.get("space");
  const selectedSpace = (spaces.error ? [] : spaces.data ?? []).find(space => space.public_token === activeToken);
  const confirmationToken = params.get("confirmation");
  const displayName = bootstrap?.branding.display_name || bootstrap?.makerspace.name || formatSlug(makerspaceSlug) || t`Makerspace`;

  // One page per resource, the one that states its booking rules (screens-07 F5); older `?space=` links land there too.
  if (selectedSpace) return <Navigate replace to={tenantPath(`bookings/${encodeURIComponent(selectedSpace.public_token)}`)} />;
  return <div style={brandStyle}>
    <PageMetadata title={t`Bookings · ${displayName}`} description={t`Discover public bookable rooms and benches at ${displayName}.`} path={canonicalPath} image={bootstrap?.makerspace.cover_image_url || bootstrap?.makerspace.logo_url} siteName={displayName} />
    <PublicLayout {...publicPageChrome(makerspaceSlug, displayName, tenantPath, bootstrap)}
      header={{ title: t`Book a makerspace`, subtitle: t`Book a space at ${displayName}`, primary: { label: t`My bookings`, href: tenantPath("member/bookings") } }}
      state={spaces.isLoading ? { status: "loading" } : spaces.error ? publicErrorState(spaces.error, { surface: "bookings" }, () => { void spaces.refetch(); }) : { status: "ready" }}>
      {confirmationToken ? <BookingConfirmation slug={makerspaceSlug} token={confirmationToken} /> : null}
      <DiscoveryControls state={discovery} searchLabel={t`Search spaces`} filters={KINDS.map(value => ({ value, label: spaceKindLabel(value) }))} />
      <p role="status" className="mb-4 text-sm text-muted">{plural(ph({ visibleSpacesCount: visibleSpaces.length }), { one: "# matching space", other: "# matching spaces" })}</p>
      {!visibleSpaces.length ? <EmptyState mascot={<WokuPose pose={spaces.data?.length ? "lost-page" : "nothing-here"} />} message={spaces.data?.length ? t`No spaces match these filters. Try another search.` : t`No bookable spaces yet. Check back soon.`} /> : null}
      <div className="grid gap-4">{visibleSpaces.map(space => {
        const detail = tenantPath(`bookings/${space.public_token}`);
        return <article key={space.public_token}>
          <ListRow title={space.name} href={detail} identity={space.image_url ? { kind: "image", src: space.image_url } : { kind: "icon", icon: "Calendar", tone: "neutral" }}
            meta={<>{space.location}<span className="mt-1 block">{space.description}</span><span className="mt-2 block">{space.capacity === 0 ? t`Capacity not specified` : t`Capacity ${ph({ capacity: space.capacity })}`} · {spaceKindLabel(space.kind)}</span></>}
            right={<div className="grid justify-items-end gap-3"><StatusPill label={space.approval_mode === "approve" ? t`Needs approval` : t`Instant when available`} tone={space.approval_mode === "approve" ? "warn" : "success"} />
              <RouteLink className="desk-button" href={detail}>{t`Choose a time`}</RouteLink></div>} />
          {discovery.view === "calendar" && discovery.month ? <SpaceDiscoveryCalendar slug={makerspaceSlug} space={space} month={discovery.month} timeZone={discovery.timeZone} /> : null}
        </article>;
      })}</div>
    </PublicLayout>
  </div>;
}
