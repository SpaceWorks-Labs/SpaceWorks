import { useContext } from "react";
import { formatZonedDateTime } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";
import { SearchField } from "../../../components/ui/SearchField";
import { ph, t } from "@lingui/core/macro";
import { useSearchParams } from "react-router-dom";

import { ListLayout } from "../../../components/layouts";
import { ListRow, StatusPill } from "../../../components/ui";
import { useUrlListState } from "../../../lib/useUrlListState";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { orderStatus, shopMoney } from "../../shop/shopApi";
import type { ShopAccess } from "./shopAccess";
import { ShopOrderDetail } from "./ShopOrderDetail";
import { staffShopError } from "./staffShopApi";
import { CHANNEL_LABELS } from "./staffShopOrdersApi";
import { shopOrderQueueTabs, useShopOrderQueue } from "./shopOrderQueue";
import { isRetryable } from "../../../lib/api/errors";

// Unprefixed keys on purpose: the dashboard counters link to `shop?status=paid|ready|awaiting_payment|unfulfilled`.
const NO_FILTERS = { status: "", channel: "", code: "", q: "", buyer: "", product: "", page: "1" };
const digits = (value: string) => (/^\d+$/.test(value) ? value : "");

/**
 * The order queue (DEEP-UX-4): status queues with counts, then channel, buyer/number search and the
 * pickup-code lookup. Every filter lives in the URL, so dashboard counters, Back and saved links
 * land on the same queue. `?order=` opens one order.
 */
export function ShopOrders({ makerspaceId, access }: { makerspaceId: number; access: ShopAccess }) {
  const list = useUrlListState(NO_FILTERS);
  const values = list.values;
  const spaceZone = useContext(StaffListContext).makerspace?.timezone; // the desk's clock (decision 2306)
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("order")) || null;
  const buyer = digits(values.buyer);
  const product = digits(values.product);
  // Typed searches settle before they query (one request per pause, not per keystroke).
  const code = useDebouncedValue(values.code.trim(), 300);
  const q = useDebouncedValue(values.q.trim(), 300);
  const filters = { status: values.status, channel: values.channel, code, q, buyer, product, page: list.page };
  const query = useShopOrderQueue(makerspaceId, filters, selected === null);
  const setOrder = (id: number | null) => setParams(current => {
    const next = new URLSearchParams(current);
    if (id === null) next.delete("order"); else next.set("order", String(id));
    return next;
  });
  if (selected !== null) return <ShopOrderDetail makerspaceId={makerspaceId} orderId={selected} access={access}
    onBack={() => setOrder(null)}
    onBuyerOrders={id => setParams(current => {
      const next = new URLSearchParams(current);
      ["order", "page"].forEach(key => next.delete(key));
      next.set("buyer", String(id));
      return next;
    })} />;
  const rows = query.data?.results ?? [];
  const chips = [
    ...(values.channel ? [{ key: "channel", label: CHANNEL_LABELS()[values.channel] ?? values.channel, onRemove: () => list.setFilter("channel", "") }] : []),
    ...(values.q.trim() ? [{ key: "q", label: t`Buyer or number: ${ph({ q: values.q.trim() })}`, onRemove: () => list.setFilter("q", "") }] : []),
    ...(buyer ? [{ key: "buyer", label: t`One buyer`, onRemove: () => list.setFilter("buyer", "") }] : []),
    ...(product ? [{ key: "product", label: t`One product`, onRemove: () => list.setFilter("product", "") }] : []),
  ];
  const filtered = Boolean(values.status || values.channel || values.code.trim() || values.q.trim() || buyer || product);
  const queueLabel = values.status ? orderStatus(values.status).label : "";
  return <ListLayout header={{ eyebrow: t`Shop`, title: t`Orders`, subtitle: t`Online orders waiting at the desk, and every desk sale.` }}
    state={query.isPending ? { status: "loading" } : query.error ? { status: "error", error: staffShopError(query.error),
      onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
    tabs={shopOrderQueueTabs(query.data?.status_counts)} activeTab={values.status || "all"}
    onTabChange={key => list.setFilter("status", key === "all" ? "" : key)}
    filters={{ search: { label: t`Pickup code`, placeholder: t`Find by pickup code`, value: values.code, onChange: next => list.setFilter("code", next.toUpperCase()) },
      chips, activeCount: chips.length,
      onClear: () => list.update({ ...NO_FILTERS, status: values.status }),
      controls: <div className="grid gap-3">
        <label className="grid gap-1 text-sm font-semibold">{t`Buyer or order number`}<SearchField className="desk-input min-h-11 font-normal"
          value={values.q} maxLength={80} onChange={event => list.setFilter("q", event.target.value)} /></label>
        <label className="grid gap-1 text-sm font-semibold">{t`Channel`}<select className="desk-input min-h-11 font-normal" value={values.channel}
          onChange={event => list.setFilter("channel", event.target.value)}>
          <option value="">{t`Online and desk`}</option>
          {Object.entries(CHANNEL_LABELS()).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      </div> }}
    filtered={filtered}
    isEmpty={!rows.length} empty={{ message: t`No shop orders yet.` }}
    filteredEmpty={{ message: queueLabel && chips.length === 0 && !values.code.trim() ? t`No orders in “${queueLabel}” right now.` : t`No orders match these filters.`,
      action: chips.length || values.code.trim() ? { label: t`Clear filters`, onClick: () => list.update({ ...NO_FILTERS, status: values.status }) } : undefined }}
    pagination={{ page: list.page, pageSize: 24, count: query.data?.count ?? 0, onChange: page => list.setPage(page), query, onGone: list.replacePage }}
    body={{ kind: "rows", rows: rows.map(order => {
      const label = orderStatus(order.status ?? "", order.payment_status === "waived");
      const who = order.buyer_name || order.guest_name || (order.channel === "pos" ? t`Walk-in` : t`Guest`);
      return <ListRow key={order.id} title={`#${order.id} · ${who}`} identity={{ kind: "code", code: order.pickup_code || "—" }}
        meta={<span className="text-sm text-muted">{CHANNEL_LABELS()[order.channel ?? ""] ?? order.channel} · {shopMoney(order.amount_due ?? order.total, order.currency)} · {formatZonedDateTime(order.created_at, spaceZone)}</span>}
        right={<StatusPill label={label.label} tone={label.tone} />} onClick={() => setOrder(order.id)} />;
    }) }} />;
}
