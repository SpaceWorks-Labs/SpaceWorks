import { ph, plural, t } from "@lingui/core/macro";
import { AvailabilityCalendar } from "./AvailabilityCalendar";
import { PublicLayout, PublicDetailLayout } from "../../components/layouts";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { PageMetadata } from "../../components/PageMetadata";
import { DiscoveryControls } from "../discovery/DiscoveryControls";
import { useDiscoveryState } from "../discovery/useDiscoveryState";
import { SpaceDiscoveryCalendar } from "./SpaceDiscoveryCalendar";
import { useLocation, useParams, useSearchParams } from "react-router-dom";

import { EmptyState, ListRow, StatusPill } from "../../components/ui";
import { photosSection } from "./spacePhotosSection";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { RouteLink } from "../../components/ui/RouteLink";
import { publicErrorState } from "../inventory/publicErrorState";
import { BookingConfirmation } from "./BookingConfirmation";
import { LogoLoader } from "../../components/LogoLoader";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { useMemberSession } from "../shop/useShopSpace";
import { PublicBookingForm } from "./PublicBookingForm";
import { spaceKindLabel } from "./bookingStatusLabel";
import { usePublicSpaces, type PublicBookableSpace } from "./publicBookingsApi";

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
  const [session, setSession] = useMemberSession();
  const bookingForm = (space: PublicBookableSpace, showCalendar: boolean) => session === "restoring"
    ? <LogoLoader label={t`Restoring your session…`} size={48} />
    : session === "anonymous" ? <MemberAuthPanel embedded context={<p className="text-sm text-muted">{t`Sign in to submit a booking.`}</p>}
      makerspaceSlug={makerspaceSlug} onAuthenticated={() => setSession("authenticated")} />
    : <PublicBookingForm key={space.public_token} makerspaceSlug={makerspaceSlug} space={space} showCalendar={showCalendar} timeZone={bootstrap?.makerspace.timezone} />;
  const discovery = useDiscoveryState(bootstrap?.makerspace.timezone);
  const visibleSpaces = (spaces.error ? [] : spaces.data ?? []).filter((space) =>
    `${space.name} ${space.description} ${space.location}`.toLowerCase().includes(discovery.query.trim().toLowerCase())
    && (!KINDS.includes(discovery.facet) || space.kind === discovery.facet));
  const [params, setParams] = useSearchParams();
  const activeToken = params.get("space");
  const setActiveToken = (token: string | null) => { const next = new URLSearchParams(params); if (token) next.set("space", token); else next.delete("space"); setParams(next); };
  const selectedSpace = (spaces.error ? [] : spaces.data ?? []).find(space => space.public_token === activeToken);
  const confirmationToken = params.get("confirmation");
  const displayName = bootstrap?.branding.display_name || bootstrap?.makerspace.name || formatSlug(makerspaceSlug) || t`Makerspace`;

  if (selectedSpace) return <div style={brandStyle}><PageMetadata title={`${selectedSpace.name} · ${displayName}`} description={selectedSpace.description} path={canonicalPath} image={selectedSpace.image_url || bootstrap?.makerspace.logo_url} siteName={displayName} /><PublicLayout {...publicPageChrome(makerspaceSlug, displayName, tenantPath, bootstrap)} state={{ status: "ready" }}
    breadcrumb={[{ label: t`All spaces`, href: tenantPath("bookings") }, { label: selectedSpace.name }]}>
    <PublicDetailLayout title={selectedSpace.name} state={{ status: "ready" }}
      cover={selectedSpace.image_url ? { src: selectedSpace.image_url, alt: "" } : undefined}
      chips={[{ label: spaceKindLabel(selectedSpace.kind) }, { label: selectedSpace.approval_mode === "approve" ? t`Needs approval` : t`Instant when available`, tone: selectedSpace.approval_mode === "approve" ? "warn" : "success" }]}
      facts={selectedSpace.location ? [{ identity: { kind: "icon", icon: "Info", tone: "neutral" }, primary: selectedSpace.location, secondary: selectedSpace.capacity ? t`Capacity ${ph({ capacity: selectedSpace.capacity })}` : t`Capacity not specified` }] : []}
      sections={[...photosSection(selectedSpace), { id: "about", label: t`About this space`, content: <p className="whitespace-pre-wrap leading-7">{selectedSpace.description}</p> },
        { id: "availability", label: t`Availability`, content: <AvailabilityCalendar makerspaceSlug={makerspaceSlug} publicToken={selectedSpace.public_token} /> }]}
      actionCard={{ title: t`Choose a time`, state: "open", form: bookingForm(selectedSpace, false),
        note: selectedSpace.approval_mode === "approve" ? t`Your request stays pending until makerspace staff review it.` : t`A non-overlapping slot is confirmed immediately.`,
        secondary: [{ label: t`Close booking form`, onClick: () => setActiveToken(null) }], mobileBar: { summary: selectedSpace.name, label: t`Choose a time` } }} />
  </PublicLayout></div>;
  return <div style={brandStyle}>
    <PageMetadata title={t`Bookings · ${displayName}`} description={t`Discover public bookable rooms and benches at ${displayName}.`} path={canonicalPath} image={bootstrap?.makerspace.cover_image_url || bootstrap?.makerspace.logo_url} siteName={displayName} />
    <PublicLayout {...publicPageChrome(makerspaceSlug, displayName, tenantPath, bootstrap)}
      header={{ title: t`Book a makerspace`, subtitle: t`Book a space at ${displayName}`, primary: { label: t`My bookings`, href: tenantPath("member/bookings") } }}
      state={spaces.isLoading ? { status: "loading" } : spaces.error ? publicErrorState(spaces.error, { surface: "bookings" }, () => { void spaces.refetch(); }) : { status: "ready" }}>
      {confirmationToken ? <BookingConfirmation slug={makerspaceSlug} token={confirmationToken} /> : null}
      <DiscoveryControls state={discovery} searchLabel={t`Search spaces`} filters={KINDS.map(value => ({ value, label: spaceKindLabel(value) }))} />
      <p role="status" className="mb-4 text-sm text-muted">{plural(ph({ visibleSpacesCount: visibleSpaces.length }), { one: "# matching space", other: "# matching spaces" })}</p>
      {!visibleSpaces.length ? <EmptyState message={spaces.data?.length ? t`No spaces match these filters. Try another search.` : t`No bookable spaces yet. Check back soon.`} /> : null}
      <div className="grid gap-4">{visibleSpaces.map(space => {
        const open = activeToken === space.public_token;
        return <article key={space.public_token}>
          <ListRow title={space.name} onClick={() => setActiveToken(space.public_token)} identity={space.image_url ? { kind: "image", src: space.image_url } : { kind: "icon", icon: "Calendar", tone: "neutral" }}
            meta={<>{space.location}<span className="mt-1 block">{space.description}</span><span className="mt-2 block">{space.capacity === 0 ? t`Capacity not specified` : t`Capacity ${ph({ capacity: space.capacity })}`} · {spaceKindLabel(space.kind)}</span></>}
            right={<div className="grid justify-items-end gap-3"><StatusPill label={space.approval_mode === "approve" ? t`Needs approval` : t`Instant when available`} tone={space.approval_mode === "approve" ? "warn" : "success"} />
              <div className="flex flex-wrap justify-end gap-2"><RouteLink className="desk-button-ghost" href={tenantPath(`bookings/${space.public_token}`)}>{t`Resource details`}</RouteLink>
              <button className="desk-button" type="button" aria-expanded={open} onClick={() => setActiveToken(open ? null : space.public_token)}>{open ? t`Close booking form` : t`Choose a time`}</button></div></div>} />
          {discovery.view === "calendar" && discovery.month ? <SpaceDiscoveryCalendar slug={makerspaceSlug} space={space} month={discovery.month} timeZone={discovery.timeZone} /> : null}
          {open ? <div className="mt-4">{bookingForm(space, true)}</div> : null}
        </article>;
      })}</div>
    </PublicLayout>
  </div>;
}
