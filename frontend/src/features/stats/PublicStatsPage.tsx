import { ph, t } from "@lingui/core/macro";
import { useParams } from "react-router-dom";
import { PublicLayout } from "../../components/layouts";
import { blockingError, refreshFailedCallout } from "../../components/layouts/refreshFailure";
import { Callout } from "../../components/ui";
import { PageMetadata } from "../../components/PageMetadata";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { publicErrorState } from "../inventory/publicErrorState";
import { usePublicStats } from "./api";
import { StatsBody, isEmptyStats } from "./StatsBody";

export function PublicStatsPage() {
  const { slug } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const bootstrapQuery = useTenantBootstrap(
    makerspaceSlug,
    tenant.mode === "central",
  );
  const statsQuery = usePublicStats(makerspaceSlug);
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const brandStyle = useTenantBranding(bootstrap);
  const displayName =
    bootstrap?.branding.display_name ||
    bootstrap?.makerspace.name ||
    formatSlug(makerspaceSlug) ||
    t`Makerspace`;
  const stats = statsQuery.data;
  const stale = refreshFailedCallout(statsQuery) ?? refreshFailedCallout(bootstrapQuery);

  return <div style={brandStyle}>
    <PageMetadata title={t`${displayName} in numbers`} description={t`Live public stats for ${displayName}.`} path={tenantPath("stats")}
      image={bootstrap?.makerspace.cover_image_url || bootstrap?.makerspace.logo_url} siteName={displayName} />
    <PublicLayout {...publicPageChrome(makerspaceSlug, displayName, tenantPath, bootstrap)}
    header={{ eyebrow: stats ? t`Live stats · ${ph({ periodLabel: stats.period.label })}` : t`Live stats`, title: t`${displayName} in numbers`,
      subtitle: t`Event and community counts below 3 show as “fewer than 3”.`,
      primary: { label: t`Browse inventory`, href: tenantPath("inventory") },
      secondary: stats?.tv.enabled ? { label: t`Open TV mode`, href: tenantPath("stats/tv") } : undefined }}
    state={blockingError(bootstrapQuery) ? publicErrorState(bootstrapQuery.error, { surface: "makerspace" }, () => { void bootstrapQuery.refetch(); }) : statsQuery.isLoading ? { status: "loading" } : blockingError(statsQuery) ? publicErrorState(statsQuery.error, { surface: "stats", missing: t`Stats not available. This makerspace has its public stats page turned off, or it may not exist.` }, () => { void statsQuery.refetch(); }) : { status: "ready" }}
    isEmpty={Boolean(stats && isEmptyStats(stats))} empty={{ message: t`Nothing to show yet. Stats fill in as people borrow, print and visit.` }}>
    {stale ? <Callout {...stale} /> : null}
    {stats ? <StatsBody stats={stats} eventHref={token => tenantPath(`events/${token}`)} timeZone={bootstrapQuery.data?.makerspace.timezone} /> : null}
  </PublicLayout></div>;
}
