import { t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import type { Tab } from "../../../components/ui";
import { staffShopKeys } from "./staffShopApi";
import { listOrders, type ShopOrderFilters, type ShopOrderPage } from "./staffShopOrdersApi";

/**
 * The shop order queue as a reusable piece (DEEP-UX-4): the Orders screen and any hub that lists
 * actionable orders share one query hook and one set of queue tabs. Filters are plain props, the
 * key carries the space id, and an order's stable detail URL is `shop?order=<id>`.
 */
export function useShopOrderQueue(makerspaceId: number, filters: ShopOrderFilters, enabled = true) {
  return useQuery({
    queryKey: staffShopKeys.orders(makerspaceId, { ...filters }),
    queryFn: () => listOrders(makerspaceId, filters),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Desk queues in work order; "" is every order. The dashboard links straight to the first four. */
export function shopOrderQueues(): { key: string; label: string }[] {
  return [
    { key: "", label: t`All orders` },
    { key: "awaiting_payment", label: t`Awaiting payment` },
    { key: "paid", label: t`To prepare` },
    { key: "ready", label: t`Ready to collect` },
    { key: "unfulfilled", label: t`Could not be filled` },
    { key: "collected", label: t`Collected` },
    { key: "cancelled", label: t`Cancelled` },
    { key: "refunded", label: t`Returned` },
  ];
}

/** Queue tabs with their counts; a status the server did not count shows no badge rather than 0. */
export function shopOrderQueueTabs(counts: ShopOrderPage["status_counts"]): Tab[] {
  const total = counts ? Object.values(counts).reduce((sum, value) => sum + value, 0) : undefined;
  return shopOrderQueues().map(queue => ({ key: queue.key || "all", label: queue.label,
    count: queue.key ? counts?.[queue.key] : total }));
}

/** Stable deep link into one order from anywhere in the console. */
export const shopOrderDetailQuery = (orderId: number) => ({ order: orderId });
