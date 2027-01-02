import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { DetailLayout } from "../../../components/layouts";
import { KeyValueCard, StatusPill, type Action } from "../../../components/ui";
import { eventPickupRefreshInterval, isUnpaid, moneyTaken, orderStatus, shopMoney } from "../../shop/shopApi";
import { ShopBuyerOrderView } from "../../shop/ShopBuyerOrderView";
import { invalidateRefundViews } from "../refunds/refundsApi";
import { paymentStatusLabel } from "../paymentsApi";
import type { ShopAccess } from "./shopAccess";
import { CancelDialog, CollectDialog, PaymentDialog } from "./ShopOrderDialogs";
import { ShopReceipt } from "./ShopReceipt";
import { ShopReturnDialog } from "./ShopReturnDialog";
import { staffShopError, staffShopKeys } from "./staffShopApi";
import { BuyerLinks } from "./ShopBuyerLinks";
import { useCrossLink } from "../crossLinks/staffHref";
import { cancelOrder, CHANNEL_LABELS, collectOrder, fetchOrder, markReady, movePickupToSpace, returnItems, takePayment, type ShopStaffOrder } from "./staffShopOrdersApi";
import { isRetryable } from "../../../lib/api/errors";

type Dialog = "collect" | "pay" | "cancel" | "return" | null;
const FINAL = ["collected", "cancelled", "unfulfilled", "refunded"];

/** One order at the desk: take payment, mark ready, hand over with the pickup code, cancel, return, receipt. */
export function ShopOrderDetail({ makerspaceId, orderId, access, onBack, onBuyerOrders }: {
  makerspaceId: number; orderId: number; access: ShopAccess; onBack: () => void;
  /** SH2: list every order from this order's buyer. */
  onBuyerOrders?: (buyerId: number) => void;
}) {
  const crossLink = useCrossLink();
  const client = useQueryClient();
  const [dialog, setDialog] = useState<Dialog>(null);
  const [receipt, setReceipt] = useState(false);
  const query = useQuery({ queryKey: staffShopKeys.order(makerspaceId, orderId), queryFn: () => fetchOrder(orderId),
    enabled: access.view, retry: false, refetchIntervalInBackground: false,
    refetchInterval: ({ state }) => !access.view || state.error ? false : eventPickupRefreshInterval(state.data) });
  const done = (order: ShopStaffOrder) => {
    client.setQueryData(staffShopKeys.order(makerspaceId, orderId), order);
    void client.invalidateQueries({ queryKey: staffShopKeys.all(makerspaceId) });
    invalidateRefundViews(client, makerspaceId);
    setDialog(null);
  };
  const movePickup = useMutation({ mutationFn: () => movePickupToSpace(orderId), onSuccess: done });
  const ready = useMutation({ mutationFn: () => markReady(orderId), onSuccess: done });
  const collect = useMutation({ mutationFn: (code: string) => collectOrder(orderId, code), onSuccess: done });
  const pay = useMutation({ mutationFn: (body: Parameters<typeof takePayment>[1]) => takePayment(orderId, body), onSuccess: done });
  const cancel = useMutation({ mutationFn: (reason: string) => cancelOrder(orderId, reason), onSuccess: done });
  const giveBack = useMutation({ mutationFn: (args: Parameters<typeof returnItems>) => returnItems(...args), onSuccess: done });
  const order = access.view && !query.error ? query.data : undefined;
  // Decision 2304: a role limited to one unit does not cancel, return or mail elsewhere what others bought.
  const outside = Boolean((order as (ShopStaffOrder & { buyer_outside_unit?: boolean }) | undefined)?.buyer_outside_unit);
  if (order && receipt) return <ShopReceipt makerspaceId={makerspaceId} orderId={order.id} ownAddressOnly={outside} onBack={() => setReceipt(false)} />;
  const status = order?.status ?? "";
  const label = orderStatus(status, order?.payment_status === "waived");
  // An earlier refusal belongs to the earlier try, so every dialog opens clean.
  const open = (next: Dialog) => () => {
    for (const mutation of [collect, pay, cancel, giveBack, movePickup]) mutation.reset();
    setDialog(next);
  };
  const primary: Action | undefined = !order || !access.sell ? undefined
    : isUnpaid(status) && Number(order.amount_due) > 0 ? { label: t`Take payment`, onClick: open("pay") }
    : status === "paid" ? { label: t`Mark ready`, onClick: () => ready.mutate(), pending: ready.isPending, pendingLabel: t`Marking ready…` }
    : status === "ready" || (isUnpaid(status) && Number(order.amount_due) <= 0) ? { label: t`Hand over`, onClick: open("collect") } : undefined;
  const overflow: Action[] = [
    ...(order?.pickup_requires_staff_confirmation && access.sell ? [{
      label: t`Move pickup to the makerspace`, pending: movePickup.isPending, onClick: () => movePickup.mutate(),
      confirm: { title: t`Move pickup to the makerspace?`, message: t`Confirm the alternate arrangement with the buyer. Payment, items and hold times stay the same.`, confirmLabel: t`Move pickup` },
    }] : []),
    ...(order && access.features.receipts ? [{ label: t`Receipt`, onClick: () => setReceipt(true) }] : []),
    ...(order && status === "paid" && access.sell ? [{ label: t`Hand over`, onClick: open("collect") }] : []),
    ...(order && !outside && access.manage && access.features.returns && status === "collected" ? [{ label: t`Return items`, onClick: open("return") }] : []),
    ...(order && !outside && access.manage && !FINAL.includes(status) ? [{ label: t`Cancel order`, tone: "danger" as const, onClick: open("cancel") }] : []),
  ];
  const buyer = order ? order.buyer_name || order.guest_name || t`Walk-in` : "";
  const error = movePickup.error ?? ready.error;
  return <>
    <DetailLayout back={{ label: t`All orders`, onClick: onBack }} title={order ? t`Order #${ph({ orderId: order.id })}` : t`Order`}
      status={order ? <StatusPill label={label.label} tone={label.tone} /> : undefined}
      meta={order ? [buyer, CHANNEL_LABELS()[order.channel ?? ""] ?? order.channel ?? ""] : undefined}
      state={query.isPending ? { status: "loading" } : query.error ? { status: "error", error: staffShopError(query.error),
        onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
      actions={{ primary, overflow }}
      banner={error ? { size: "inline", tone: "danger", lead: staffShopError(error) } : undefined}
      main={order ? <div className="grid gap-6">
        {outside ? <p role="note" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">{t`This buyer is not in your unit. Staff of the whole space cancel or return this order.`}</p> : null}
        {/* A waived order took no money, here as on the buyer's page (line-web-04a-r5 F1). */}
        <ShopBuyerOrderView staff order={{ ...order, status, channel: order.channel ?? "", pickup_at: order.pickup_at ?? "space", space_name: "",
          payment_waived: order.payment_status === "waived",
          subtotal: order.subtotal ?? "0", discount_total: order.discount_total ?? "0", total: order.total ?? "0", tax_total: order.tax_total ?? "0",
          amount_due: order.amount_due ?? "0", expires_at: order.expires_at ?? null, paid_at: order.paid_at ?? null,
          ready_at: order.ready_at ?? null, collected_at: order.collected_at ?? null, closed_at: order.closed_at ?? null }} />
        {order.returns.length ? <section aria-label={t`Returns`} className="grid gap-2">
          <h2 className="title-section">{t`Returns`}</h2>
          <ul className="grid gap-2">{order.returns.map(row => <li key={row.id} className="rounded-xl border border-line p-3 text-sm">
            {row.quantity} × {order.lines.find(line => line.id === row.line_id)?.label ?? t`Item`} · {row.disposition === "restock" ? t`back to stock` : t`written off`}
            {" · "}{shopMoney(row.amount, order.currency)}
            {row.refund_case_id ? <span className="block text-muted">{t`Refund case #${ph({ refundCaseId: row.refund_case_id })}: approve it in the Refunds tab.`}</span> : null}
          </li>)}</ul></section> : null}
      </div> : null}
      aside={order ? <KeyValueCard items={[
        { label: t`Buyer`, value: <BuyerLinks name={buyer} buyerId={order.buyer} memberHref={order.buyer ? crossLink("members", { member: order.buyer }) : undefined} onOrders={onBuyerOrders} /> },
        ...(order.buyer_email || order.guest_email ? [{ label: t`Email`, value: order.buyer_email || order.guest_email }] : []),
        { label: t`Payment`, value: order.payment_status && order.payment_status !== "none" ? paymentStatusLabel(order.payment_status)
          : isUnpaid(status) ? t`Not paid` : "—" },
        { label: t`Pickup`, value: order.pickup_requires_staff_confirmation ? t`Needs confirmation`
          : order.pickup_at === "event" ? order.pickup_event_title || t`At an event` : t`At the space` },
        ...(order.close_reason ? [{ label: t`Closed because`, value: order.close_reason }] : []),
      ]} /> : undefined} />
    {order && dialog === "collect" ? <CollectDialog open onClose={() => setDialog(null)} pending={collect.isPending} error={collect.error} onSubmit={code => collect.mutate(code)}
      onMovePickup={access.sell ? () => movePickup.mutate(undefined, { onSuccess: () => collect.reset() }) : undefined}
      movePending={movePickup.isPending} moveError={movePickup.error} /> : null}
    {order && dialog === "pay" ? <PaymentDialog open order={order} onClose={() => setDialog(null)} pending={pay.isPending} error={pay.error} onSubmit={body => pay.mutate(body)} /> : null}
    {order && dialog === "cancel" ? <CancelDialog open paid={moneyTaken(order)} onClose={() => setDialog(null)} pending={cancel.isPending}
      error={cancel.error} onSubmit={reason => cancel.mutate(reason)} /> : null}
    {order && dialog === "return" ? <ShopReturnDialog open order={order} onClose={() => setDialog(null)} pending={giveBack.isPending}
      error={giveBack.error} onSubmit={(rows, reason, key) => giveBack.mutate([order.id, rows, reason, key])} /> : null}
  </>;
}
