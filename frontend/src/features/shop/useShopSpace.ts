import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { getAccessToken } from "../../lib/api";
import { checkSession } from "../auth/sessionCheck";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { publicErrorState } from "../inventory/publicErrorState";
import { useTenantBootstrap } from "../inventory/usePublicInventory";

/** "unknown": an outage kept us from asking; setting "restoring" asks again. Never treat it as signed out. */
export type MemberSession = "restoring" | "authenticated" | "anonymous" | "unknown";

/** Restores a member session once so checkout knows whether to ask a guest for an email code. */
export function useMemberSession() {
  const [session, setSession] = useState<MemberSession>(() => getAccessToken() ? "authenticated" : "restoring");
  useEffect(() => {
    if (session !== "restoring") return;
    let active = true;
    void checkSession().then(answer => { if (active) setSession(answer === "in" ? "authenticated" : answer === "out" ? "anonymous" : "unknown"); });
    return () => { active = false; };
  }, [session]);
  return [session, setSession] as const;
}

/** The space a shop page belongs to, its public chrome and its brand, on central and single-site installs. */
export function useShopSpace() {
  const { slug = "" } = useParams();
  const tenant = useTenant();
  const tenantSlug = tenant.mode === "single" ? tenant.slug : slug;
  const path = useTenantPath(tenantSlug);
  const bootstrapQuery = useTenantBootstrap(tenantSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const brandStyle = useTenantBranding(bootstrap);
  const name = bootstrap?.branding.display_name || bootstrap?.makerspace.name || formatSlug(tenantSlug) || "Makerspace";
  // A tenant-prefixed link on a single-site install must name this site.
  const valid = tenant.mode !== "single" || !slug || slug === tenant.slug;
  // line-web-03-r3 F7: a central `/m/:slug` bootstrap that failed is the page's error, with Retry (single mode's
  // query is resolved by the App gate before any route renders, so it never errors here).
  const refetch = () => { void bootstrapQuery.refetch(); };
  const failure = bootstrapQuery.error && !bootstrap ? publicErrorState(bootstrapQuery.error, { surface: "makerspace" }, refetch) : null;
  return { slug: valid ? tenantSlug : "", path, bootstrap, brandStyle, name, error: bootstrapQuery.error, refetch, failure,
    chrome: publicPageChrome(tenantSlug, name, path, bootstrap) };
}
