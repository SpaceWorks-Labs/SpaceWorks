import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { DetailLayout } from "../../../components/layouts";
import { ErrorText } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { cancelMemberShopOrder, eventPickupRefreshInterval, fetchMemberShopOrder, isUnpaid, shopErrorMessage, shopKeys } from "../../shop/shopApi";
import { ShopBuyerOrderView } from "../../shop/ShopBuyerOrderView";

/** One of my shop orders. Only an unpaid order can be cancelled here; a paid one is refunded at the desk. */
export function MemberShopOrderDetail({ orderId, backHref }: { orderId: number; backHref: string }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: shopKeys.memberOrder(orderId), queryFn: () => fetchMemberShopOrder(orderId), retry: false,
    refetchInterval: ({ state }) => state.error ? false : eventPickupRefreshInterval(state.data),
    refetchIntervalInBackground: false });
  const cancel = useMutation({
    mutationFn: () => cancelMemberShopOrder(orderId),
    onSuccess: order => {
      client.setQueryData(shopKeys.memberOrder(orderId), order);
      void client.invalidateQueries({ queryKey: ["member-shop-orders"] });
      void client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] === "member"
        && (queryKey[1] === "restricted-payments" || queryKey[2] === "payments") });
    },
  });
  const missing = cancel.error instanceof StructuredApiError && cancel.error.status === 404
    && (cancel.error.code === "not_found" || !cancel.error.code);
  const error = missing ? cancel.error : query.error;
  const order = error ? undefined : query.data;
  return <DetailLayout back={{ label: t`My shop orders`, href: backHref }} title={order ? t`Order #${ph({ orderId: order.id })}` : t`Order`}
    meta={order ? [order.space_name] : undefined}
    state={query.isPending ? { status: "loading" } : error ? { status: "error", error: shopErrorMessage(error),
      onRetry: isRetryable(error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
    actions={order && isUnpaid(order.status) ? { primary: { label: t`Cancel order`, tone: "danger", pending: cancel.isPending,
      pendingLabel: t`Cancelling…`, onClick: () => cancel.mutate(),
      confirm: { title: t`Cancel this order?`, message: t`The items go back on sale. You have not paid anything for this order.`, confirmLabel: t`Cancel order` } } } : undefined}
    main={order ? <div className="grid gap-5"><ErrorText message={shopErrorMessage(cancel.error)}
      onRetry={isRetryable(cancel.error) && isUnpaid(order.status) ? () => cancel.mutate() : undefined} /><ShopBuyerOrderView order={order} />
      <RouteLink className="desk-button justify-self-start" href={backHref.replace(/\/shop-orders$/, "/payments")}>
        {t`Payments, refunds and receipts`}</RouteLink>
    </div> : null} />;
}
