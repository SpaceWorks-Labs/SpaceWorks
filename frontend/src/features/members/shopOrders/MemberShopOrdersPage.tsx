import { formatDate } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";

import { ListLayout } from "../../../components/layouts";
import { LayoutFrame } from "../../../components/layouts/LayoutFrame";
import { StatusPill } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { useTenantPath } from "../../../lib/tenant";
import { OrdersUnavailableHere, useMemberSpace } from "../../events/ticketing/MemberOrdersPage";
import { publicShopOn } from "../../inventory/PublicPageChrome";
import { memberSpaceFailure } from "../../events/ticketing/memberSpaceFailure";
import { listMemberShopOrders, orderStatus, shopKeys, shopMoney } from "../../shop/shopApi";
import { MemberAuthPanel } from "../MemberAuthPanel";
import { MemberShopOrderDetail } from "./MemberShopOrderDetail";

/** My shop orders: newest first, each with its status and total; an unpaid one can be cancelled from its page. */
export function MemberShopOrdersPage() {
  const space = useMemberSpace();
  return <ShopOrders key={`${space.makerspaceSlug}:${space.makerspaceId}`} space={space} />;
}

function ShopOrders({ space }: { space: ReturnType<typeof useMemberSpace> }) {
  const { orderId } = useParams();
  const tenantPath = useTenantPath(space.makerspaceSlug);
  const [page, setPage] = useState(1);
  const modules = space.bootstrap?.modules;
  const shopOff = modules !== undefined && !modules.includes("shop");
  const visitShop = modules === undefined || publicShopOn(space.bootstrap) ? { label: t`Visit the shop`, href: tenantPath("shop") } : undefined;
  const orders = useQuery({ queryKey: shopKeys.memberOrders(space.makerspaceId, page), enabled: Boolean(space.makerspaceId) && !orderId && !shopOff,
    queryFn: () => listMemberShopOrders(space.makerspaceId, page), retry: false, placeholderData: keepPreviousData });
  if (orders.error instanceof StructuredApiError && orders.error.status === 401) {
    return <MemberAuthPanel makerspaceSlug={space.makerspaceSlug} onAuthenticated={() => { void orders.refetch(); }} />;
  }
  if (orderId && /^\d+$/.test(orderId)) return <MemberShopOrderDetail orderId={Number(orderId)} backHref={tenantPath("member/shop-orders")} />;
  // The central list has no selected space (a detail opens by its account-owned ID above): never "no orders yet".
  if (!space.loading && !space.makerspaceSlug) return <OrdersUnavailableHere />;
  if (shopOff) return <LayoutFrame standalone width="narrow"><p role="alert">{t`This shop is not available.`}</p>
    <RouteLink className="desk-button mt-4" href={tenantPath("member")}>{t`Member area`}</RouteLink></LayoutFrame>;
  const rows = orders.data?.results ?? [];
  return <ListLayout standalone header={{ eyebrow: t`Shop`, title: t`My shop orders`,
    // A standalone page outside the member shell: give the way back and on to the shop.
    secondary: { label: t`Member area`, href: tenantPath("member") }, primary: visitShop }}
    state={memberSpaceFailure(space) ?? (space.loading || orders.isPending ? { status: "loading" } : orders.error ? { status: "error", error: orders.error.message,
      // Decision 588: only an outage offers Retry; the header keeps the Member area and shop ways out.
      onRetry: isRetryable(orders.error) ? () => { void orders.refetch(); } : undefined } : { status: "ready" })}
    isEmpty={!rows.length} empty={{ message: t`You have no shop orders yet.`, action: visitShop }}
    pagination={{ page, pageSize: 24, count: orders.data?.count ?? 0, onChange: setPage, query: orders }}
    body={{ kind: "rows", rows: rows.map(order => {
      const status = orderStatus(order.status, order.payment_waived); // a waived order took nothing (line-web-04a-r7 F1)
      const items = order.lines.reduce((sum, line) => sum + line.quantity, 0);
      return <RouteLink key={order.id} href={tenantPath(`member/shop-orders/${order.id}`)}
        className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line p-4 hover:border-ink focus-visible:outline-2 focus-visible:outline-focus">
        <span className="grid gap-0.5"><span className="font-semibold text-ink">{t`Order #${ph({ orderId: order.id })}`}</span>
          <span className="text-sm text-muted">{items === 1 ? t`1 item` : t`${items} items`} · {shopMoney(order.amount_due, order.currency)} · {formatDate(order.created_at)}</span></span>
        <StatusPill label={status.label} tone={status.tone} />
      </RouteLink>;
    }) }} />;
}
