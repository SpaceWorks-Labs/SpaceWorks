import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorBlock } from "../../../components/ui";
import { t } from "@lingui/core/macro";
import { useTenant, tenantPath, useOptionalTenant } from "../../../lib/tenant";
import { useTenantBootstrap } from "../../inventory/usePublicInventory";
import { EventTicketShop } from "./EventTicketShop";

/** The order shop on a public event page, when the space sells tickets as orders (`events.orders`). */
export function TicketShopEntry({ makerspaceSlug, publicToken, free = false }: { makerspaceSlug: string; publicToken: string; free?: boolean }) {
  const tenant = useTenant();
  const mode = useOptionalTenant()?.mode ?? "central";
  const bootstrap = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const makerspaceId = tenant.mode === "single" ? tenant.makerspaceId : bootstrap.data?.makerspace.id;
  // line-web-03-r3 F7: a failed central bootstrap shows its error and Retry, never an endless loader.
  if (!makerspaceId && bootstrap.error) return <ErrorBlock error={bootstrap.error} onRetry={() => { void bootstrap.refetch(); }} />;
  if (!makerspaceId) return <LogoLoader label={t`Loading tickets…`} />;
  return <EventTicketShop makerspaceSlug={makerspaceSlug} makerspaceId={makerspaceId} publicToken={publicToken} free={free}
    ordersHref={orderId => tenantPath(mode, makerspaceSlug, `member/orders/${orderId}`)} />;
}
