import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";

import { PageHeader } from "../../../components/ui";
import { ShopCartLines } from "../../shop/ShopCartLines";
import { ShopQuoteSummary } from "../../shop/ShopQuoteSummary";
import type { CartLine } from "../../shop/useShopCart";
import { PosMemberPicker, type TillMember } from "./PosMemberPicker";
import { paymentReady, PosPayment, type TillPayment } from "./PosPayment";
import { PosScanInput, type TillItem } from "./PosScanInput";
import type { ShopAccess } from "./shopAccess";
import { invalidateRefundViews } from "../refunds/refundsApi";
import { invalidateInventoryViews } from "../queryInvalidation";
import { ShopReceipt } from "./ShopReceipt";
import { errorCode, fetchSettings, listAllProducts, staffShopError, staffShopKeys } from "./staffShopApi";
import { posQuote, posSale, type SaleBody, type ShopSale } from "./staffShopOrdersApi";
import { ReceiptOutcome } from "./receiptDelivery";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const fresh: TillPayment = { method: "cash", reference: "", email: "" };

/** The desk till: scan or type, adjust the basket, price it live on the server, take payment, print the receipt. No effects. */
export function ShopPos({ makerspaceId, access }: { makerspaceId: number; access: ShopAccess }) {
  const client = useQueryClient();
  const scan = useRef<HTMLInputElement>(null);
  const attempt = useRef<{ signature: string; key: string; body: SaleBody } | null>(null);
  const inFlight = useRef(false);
  const [lines, setLines] = useState<CartLine[]>([]);
  const [member, setMember] = useState<TillMember | null>(null);
  const [payment, setPayment] = useState<TillPayment>(fresh);
  const [sold, setSold] = useState<ShopSale | null>(null);
  const catalogue = useQuery({ queryKey: staffShopKeys.allProducts(makerspaceId), queryFn: () => listAllProducts(makerspaceId) });
  const settings = useQuery({ queryKey: staffShopKeys.settings(makerspaceId), queryFn: () => fetchSettings(makerspaceId), retry: false });
  const items = useMemo<TillItem[]>(() => (catalogue.data ?? []).filter(product => product.is_active !== false)
    .flatMap(product => (product.variants ?? []).filter(variant => variant.id && variant.is_active !== false && !variant.archived_at)
      .map(variant => ({ variantId: variant.id as number, sku: variant.sku ?? "", price: variant.price, available: variant.available,
        max: product.max_per_order ?? null,
        label: (product.variants?.length ?? 0) > 1 && variant.name ? `${product.name} · ${variant.name}` : product.name }))), [catalogue.data]);
  const request = lines.map(line => ({ variant_id: line.variantId, quantity: line.quantity }));
  const quote = useQuery({ queryKey: ["staff-shop", makerspaceId, "pos-quote", request, member?.id ?? null],
    queryFn: () => posQuote(makerspaceId, request, member?.id ?? null), enabled: request.length > 0 && !sold, retry: false });
  useEffect(() => { if (!sold) scan.current?.focus(); }, [sold]);
  const sale = { lines: request, member_id: member?.id ?? null, method: payment.method,
    reference: payment.reference.trim(), ...(payment.email.trim() ? { receipt_email: payment.email.trim() } : {}) };
  const signature = JSON.stringify([makerspaceId, sale]);
  const sell = useMutation({
    mutationFn: ({ body, key }: { body: SaleBody; key: string }) => posSale(makerspaceId, body, key),
    onSuccess: order => {
      attempt.current = null;
      setSold(order);
      void client.invalidateQueries({ queryKey: staffShopKeys.all(makerspaceId) });
      invalidateRefundViews(client, makerspaceId);
      void invalidateInventoryViews(client, makerspaceId);
    },
    onError: error => {
      if (errorCode(error) === "price_changed") {
        attempt.current = null;
        void quote.refetch();
      }
    },
    onSettled: () => { inFlight.current = false; },
  });
  const changeLines = (change: (current: CartLine[]) => CartLine[]) => { attempt.current = null; setLines(change); };
  const add = (item: TillItem) => changeLines(current => {
    const found = current.find(line => line.variantId === item.variantId);
    if (found) return current.map(line => line.variantId === item.variantId ? { ...line, quantity: line.quantity + 1 } : line);
    return [...current, { variantId: item.variantId, quantity: 1, label: item.label, price: item.price, productSlug: "", max: item.max }];
  });
  const reset = () => { changeLines(() => []); setMember(null); setPayment(fresh); setSold(null); sell.reset(); };
  if (sold) return access.features.receipts ? <div className="grid gap-4">
    <LiveStatus className="title-section">{t`Sale recorded: order #${ph({ soldId: sold.id })}.`}</LiveStatus>
    {sold.receipt ? <ReceiptOutcome result={sold.receipt} /> : null}
    <button type="button" className="desk-button-primary min-h-14 justify-self-start px-6 text-lg" onClick={reset}>{t`Start a new sale`}</button>
    <ShopReceipt makerspaceId={makerspaceId} orderId={sold.id} onBack={reset} />
  </div> : <div className="grid gap-4"><LiveStatus className="title-section">{t`Sale recorded: order #${ph({ soldId: sold.id })}.`}</LiveStatus>
    {sold.receipt ? <ReceiptOutcome result={sold.receipt} /> : null}
    <button type="button" className="desk-button-primary min-h-14 justify-self-start px-6 text-lg" onClick={reset}>{t`Start a new sale`}</button></div>;
  const retrying = attempt.current?.signature === signature;
  const canSell = lines.length > 0 && (retrying || Boolean(quote.data) && !quote.isFetching) && paymentReady(payment);
  const submit = () => {
    if (inFlight.current || !canSell) return;
    if (attempt.current?.signature !== signature) {
      attempt.current = { signature, key: crypto.randomUUID(), body: { ...sale, quote_digest: quote.data!.digest } };
    }
    inFlight.current = true;
    sell.mutate(attempt.current);
  };
  return <section aria-label={t`Till`} className="grid min-w-0 gap-6">
    <PageHeader eyebrow={t`Shop`} title={t`Till`} subtitle={t`Scan or type an item and press Enter. Prices and discounts come from the server.`} />
    <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(20rem,26rem)]">
      <div className="grid min-w-0 content-start gap-5">
        {catalogue.error ? <p role="alert" className="text-sm text-danger">{staffShopError(catalogue.error)}</p> : null}
        <PosScanInput ref={scan} items={items} currency={settings.data?.currency ?? ""} onAdd={add} disabled={catalogue.isPending || sell.isPending} />
        <ShopCartLines lines={lines} currency={quote.data?.currency ?? ""} disabled={sell.isPending}
          onQuantity={(id, quantity) => changeLines(current => current.map(line => line.variantId === id ? { ...line, quantity } : line).filter(line => line.quantity > 0))}
          onRemove={id => changeLines(current => current.filter(line => line.variantId !== id))} />
        {access.features.memberPrices ? <fieldset disabled={sell.isPending}>
          <PosMemberPicker makerspaceId={makerspaceId} member={member} onChange={next => { attempt.current = null; setMember(next); }} />
        </fieldset> : null}
      </div>
      <aside aria-label={t`Payment`} className="grid min-w-0 content-start gap-4 rounded-xl border border-line bg-panel p-4">
        {quote.isFetching && !quote.data ? <LiveStatus className="text-sm text-muted">{t`Pricing…`}</LiveStatus> : null}
        {quote.error ? <p role="alert" className="text-sm text-danger">{staffShopError(quote.error)}</p> : null}
        {quote.data && lines.length ? <ShopQuoteSummary quote={quote.data} title={t`Sale`} /> : <p className="text-sm text-muted">{t`The basket is empty.`}</p>}
        <fieldset disabled={sell.isPending}><PosPayment value={payment}
          onChange={next => { attempt.current = null; setPayment(next); }} receipts={access.features.receipts} /></fieldset>
        {sell.error ? <p role="alert" className="text-sm text-danger">{staffShopError(sell.error)}</p> : null}
        <button type="button" className="desk-button-primary min-h-14 w-full text-lg" disabled={!canSell || sell.isPending} onClick={submit}>
          {sell.isPending ? <><BoxArt size={16} mono />{t`Recording sale…`}</> : t`Sell`}</button>
        {lines.length ? <button type="button" className="desk-button min-h-11" disabled={sell.isPending} onClick={reset}>{t`Clear the basket`}</button> : null}
      </aside>
    </div>
  </section>;
}
