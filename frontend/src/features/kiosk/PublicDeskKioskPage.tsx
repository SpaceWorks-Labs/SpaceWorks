import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { KioskLayout } from "../../components/layouts";
import { MakerspaceMapLink } from "../../components/MakerspaceMapLink";
import { SupportContact } from "../../components/SupportContact";
import { ThemeToggle } from "../../components/ThemeToggle";
import { Card } from "../../components/ui";
import { RouteLink } from "../../components/ui/RouteLink";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { PublicInventoryPage } from "../inventory/PublicInventoryPage";
import { formatSlug } from "../inventory/PublicInventoryParts";
import { publicPageChrome } from "../inventory/PublicPageChrome";
import { useTenantBootstrap } from "../inventory/usePublicInventory";
import { publicErrorState } from "../inventory/publicErrorState";
import { useStationConnection } from "./useStationConnection";
import { useIdleReset } from "./kioskSession";
import { logout } from "../../lib/api";

/** Forget the last person at a shared screen: their sign-in, cart and half-typed request. */
export function resetPublicDesk() {
  return logout("person").catch(() => undefined).finally(() => {
    try { window.sessionStorage.clear(); } catch { /* storage blocked */ }
    window.location.reload();
  });
}

// The catalogue owns its data and cart; the desk supplies the makerspace identity, programme links,
// support contact and a two-column stage: products on the left, the request panel on the right.
export function PublicDeskKioskPage({ slug: slugProp }: { slug?: string } = {}) {
  const params = useParams();
  const slug = slugProp ?? params.slug ?? "";
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug;
  const online = useStationConnection();
  const path = useTenantPath(makerspaceSlug);
  const bootstrapQuery = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const name = bootstrap?.branding.display_name || bootstrap?.makerspace.name || formatSlug(makerspaceSlug) || "Makerspace";
  const logo = bootstrap?.branding.logo_url || bootstrap?.makerspace.logo_url;
  // Inventory is embedded here; Home and the other enabled destinations remain one tap away.
  const programme = publicPageChrome(makerspaceSlug, name, path, bootstrap).nav.filter(link => link.href !== path("inventory"));
  // UIUX-AUDIT-1.0.0 (UX-A, P1): this is a shared screen. Once someone has used it, a few idle minutes
  // (with a 10-second warning) sign them out and clear their cart and contact details for the next person.
  const [used, setUsed] = useState(false);
  useEffect(() => {
    const mark = () => setUsed(true);
    window.addEventListener("pointerdown", mark, { once: true });
    window.addEventListener("keydown", mark, { once: true });
    return () => { window.removeEventListener("pointerdown", mark); window.removeEventListener("keydown", mark); };
  }, []);
  const idle = useIdleReset(used, null, () => { void resetPublicDesk(); });
  // line-web-03-r3 F7: a central desk whose space did not load says so, with Retry, instead of generic chrome.
  const state = bootstrapQuery.error && !bootstrap
    ? publicErrorState(bootstrapQuery.error, { surface: "makerspace" }, () => { void bootstrapQuery.refetch(); }) : { status: "ready" as const };
  return <PublicInventoryPage resolvedSlug={makerspaceSlug} embedded={({ body, request }) => <KioskLayout
    context={{ identity: logo ? { kind: "image", src: logo } : undefined, title: name, subtitle: t`Public desk · Browse inventory and request what you need.` }}
    connection={{ online }} mode="work" state={state}
    idleCountdown={idle.seconds !== null ? { seconds: idle.seconds, onKeep: idle.onKeep } : undefined}
    headerActions={[...programme, { label: t`Open inventory`, href: path("inventory") }]}
    work={{ capture: <div className="text-lg [&_button]:min-h-12 [&_a]:min-h-12">{body}</div>,
      panel: <div className="grid gap-6"><Card>{request}</Card>
        <Card className="grid gap-4">
          <h2 className="title-panel">{t`Need a hand?`}</h2>
          <SupportContact branding={bootstrap?.branding} />
          <MakerspaceMapLink makerspace={bootstrap?.makerspace} />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <ThemeToggle />
            <RouteLink className="text-sm text-muted underline hover:text-ink" href={path("admin")}>{t`Staff sign-in`}</RouteLink>
          </div>
        </Card>
      </div> }} />} />;
}
