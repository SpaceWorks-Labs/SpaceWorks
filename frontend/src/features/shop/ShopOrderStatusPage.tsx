import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { PublicLayout } from "../../components/layouts";
import { PageMetadata } from "../../components/PageMetadata";
import { isSurfaceOff } from "../../lib/api";
import type { QueryState } from "../../components/ui";
import { fetchOrderStatus, fetchShop, shopKeys } from "./shopApi";
import { ShopGuestPayOnline } from "./ShopGuestPayOnline";
import { ShopBuyerOrderView } from "./ShopBuyerOrderView";
import { useShopSpace } from "./useShopSpace";
import { isRetryable } from "../../lib/api/errors";

/** `/m/:slug/shop/order/:token`: a guest follows an order with the private link we emailed them. */
export function ShopOrderStatusPage() {
  const { token = "" } = useParams();
  const space = useShopSpace();
  const query = useQuery({ queryKey: shopKeys.status(space.slug, token), queryFn: () => fetchOrderStatus(space.slug, token),
    enabled: Boolean(space.slug && token), retry: false, refetchInterval: 60_000 });
  // B1: whether this shop takes online payment decides if an unpaid order offers Pay online again.
  const shop = useQuery({ queryKey: shopKeys.summary(space.slug), queryFn: () => fetchShop(space.slug), enabled: Boolean(space.slug), retry: false });
  const payOnline = shop.data?.pay_online === true;
  // A wrong token never says whether an order exists: every refusal (404, 403, ...) reads as the same generic
  // link copy, never the server's sentence. Only a switched-off shop says so; only an outage offers Retry (588).
  // `missing`: no space, or a link the server refuses (a not-found or other refusal) - one answer for both.
  const missing = !space.slug || Boolean(query.error && !isRetryable(query.error) && !isSurfaceOff(query.error));
  const state: QueryState = space.failure ?? (missing ? { status: "error", error: t`This order link is not valid. Check the link in your email.` }
    : isSurfaceOff(query.error) ? { status: "error", error: t`This shop isn't open right now.` }
    : query.error ? { status: "error", error: t`Couldn't load your order. Try again.`, onRetry: () => { void query.refetch(); if (shop.isError) void shop.refetch(); } }
    : query.isPending ? { status: "loading" } : { status: "ready" });
  return <div style={space.brandStyle}>
    <PageMetadata title={t`Your order · ${ph({ spaceName: space.name })}`} description={t`Your shop order.`} path={space.path("shop")} noindex />
    <PublicLayout {...space.chrome} state={state} width="narrow"
      breadcrumb={[{ label: t`Shop`, href: space.path("shop") }, { label: t`Your order` }]}
      header={{ title: t`Your order`, subtitle: query.data ? t`From ${ph({ spaceName: query.data.space_name })}` : undefined }}>
      {query.data ? <div className="grid gap-5"><ShopGuestPayOnline slug={space.slug} token={token} order={query.data} payOnline={payOnline} />
        <ShopBuyerOrderView order={query.data} payOnline={payOnline} /></div> : <span />}
    </PublicLayout>
  </div>;
}
