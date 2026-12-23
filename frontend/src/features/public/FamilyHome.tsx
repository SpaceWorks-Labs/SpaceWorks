import { ph, t } from "@lingui/core/macro";
import { PatchWalkLoader } from "../../components/delight/PatchWalkLoader";
import { lazy } from "react";
import { Navigate, useParams, useSearchParams } from "react-router-dom";
import { PublicLayout } from "../../components/layouts";
import { useTenant } from "../../lib/tenant";
import { publicFamilies, publicHome } from "../../lib/publicHome";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { MakerspacePage } from "./MakerspacePage";
import { isRetryable } from "../../lib/api/errors";
import { publicErrorState } from "../inventory/publicErrorState";

const PublicBookingsPage = lazy(() => import("../bookings/PublicBookingsPage").then(m => ({ default: m.PublicBookingsPage })));

/** Tenant roots show an overview; retained legacy booking query links still open bookings. */
export function FamilyHome() {
  const tenant = useTenant();
  const { slug = "" } = useParams();
  const bootstrapQuery = useTenantBootstrap(slug, tenant.mode === "central" && Boolean(slug));
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const homeHref = tenant.mode === "single" ? "/" : `/m/${slug}`;
  const memberHref = tenant.mode === "single" ? "/member" : `/m/${slug}/member`;
  const [params] = useSearchParams();
  if (!bootstrap) {
    // persona-fx-public (decided class): typed, translated copy per failure, never the raw request error text.
    if (bootstrapQuery.error) return <PublicLayout state={publicErrorState(bootstrapQuery.error, { surface: "makerspace" }, () => void bootstrapQuery.refetch())}
      makerspace={{ name: "Space Works", slug, homeHref }} headerAction={{ label: t`Sign in`, href: memberHref }} nav={[]} header={{ title: isRetryable(bootstrapQuery.error) ? t`We couldn't load this space` : t`This space isn't available` }}
      footer={{ credit: "Powered by Space Works", links: [] }}><span /></PublicLayout>;
    return <RouteFallback />;
  }
  // Old home links that opened a space (?space=, ?confirmation=) still land on the bookings page.
  if ((params.has("space") || params.has("confirmation")) && publicFamilies(bootstrap).includes("bookings")) return <PublicBookingsPage />;
  // Decision 295: an organization workspace's home is its organization page while that page is public.
  const organizationPage = tenant.mode === "central" ? bootstrap.makerspace.organization_page_slug : null;
  if (bootstrap.makerspace.kind === "organization" && organizationPage) return <Navigate replace to={`/o/${encodeURIComponent(organizationPage)}`} />;
  if (publicHome(bootstrap) === "makerspace") return <MakerspacePage />;
  return <PublicLayout state={{ status: "ready" }} isEmpty empty={{ message: t`${ph({ brandingDisplayName: bootstrap.branding.display_name || bootstrap.makerspace.name })} hasn't published anything yet. Check back soon.` }}
    makerspace={{ name: bootstrap.branding.display_name || bootstrap.makerspace.name, slug, homeHref }} headerAction={{ label: t`Sign in`, href: memberHref }} nav={[]}
    header={{ title: bootstrap.branding.display_name || bootstrap.makerspace.name }} footer={{ credit: "Powered by Space Works", links: [] }}><span /></PublicLayout>;
}

export function RouteFallback() {
  return <PatchWalkLoader label={t`Opening Space Works…`} />;
}
