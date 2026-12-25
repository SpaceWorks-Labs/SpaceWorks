import { formatMoney } from "../../lib/money";
import { ph, t } from "@lingui/core/macro";
import type {
  ShopBuyerOrder as GeneratedBuyerOrder, ShopLineInput, ShopOrderCreate, ShopOrderPlaced, ShopPublicProduct, ShopPublicVariant, ShopQuote,
  ShopCheckoutRestart, ShopSummary,
} from "../../generated/api";
import { memberRequest, StructuredApiError, tenantMemberRequest, tenantPublicRequest } from "../../lib/api";

/** Release 2 L22: the public shop, the guest status page and a buyer's own orders. */
/** `payment_waived`: settled by a waiver (line-web-04a r4 F3, r5 F1); typed by hand until the schema is regenerated. */
export type ShopBuyerOrder = Omit<GeneratedBuyerOrder, "tax_inclusive"> & { tax_inclusive?: boolean; payment_waived?: boolean };
export type { ShopLineInput, ShopPublicProduct, ShopPublicVariant, ShopQuote, ShopSummary };
export type Paged<T> = { count: number; next: string | null; previous: string | null; results: T[] };
export type OrderRequest = Omit<ShopOrderCreate, "lines"> & { lines: ShopLineInput[] };

const post = (body: unknown, headers: Record<string, string> = {}): RequestInit => ({ method: "POST", body: JSON.stringify(body),
  headers: { "Content-Type": "application/json", ...headers } });
const base = (slug: string) => `/public/m/${encodeURIComponent(slug)}/shop`;

export const shopKeys = {
  summary: (slug: string) => ["shop", slug, "summary"] as const,
  products: (slug: string, page: number, category: string) => ["shop", slug, "products", page, category] as const,
  product: (slug: string, productSlug: string) => ["shop", slug, "product", productSlug] as const,
  quote: (slug: string, signedIn: boolean, lines: ShopLineInput[]) => ["shop", slug, "quote", signedIn, lines] as const,
  status: (slug: string, token: string) => ["shop", slug, "status", token] as const,
  memberOrders: (makerspaceId: number, page: number) => ["member-shop-orders", makerspaceId, page] as const,
  memberOrder: (orderId: number) => ["member-shop-order", orderId] as const,
};

export const fetchShop = (slug: string) => tenantPublicRequest<ShopSummary>(slug, `${base(slug)}/`);
export function fetchProducts(slug: string, page: number, category: string) {
  const query = new URLSearchParams({ page: String(page) });
  if (category) query.set("category", category);
  return tenantPublicRequest<Paged<ShopPublicProduct>>(slug, `${base(slug)}/products/?${query}`);
}
export const fetchProduct = (slug: string, productSlug: string) =>
  tenantPublicRequest<ShopPublicProduct>(slug, `${base(slug)}/products/${encodeURIComponent(productSlug)}/`);

/** A signed-in buyer goes through the member session (refresh-and-retry) so member prices apply. */
function shopPost<T>(slug: string, path: string, body: unknown, signedIn: boolean, headers?: Record<string, string>) {
  const init = post(body, headers);
  return signedIn ? tenantMemberRequest<T>(slug, path, init) : tenantPublicRequest<T>(slug, path, init);
}
export const quoteCart = (slug: string, lines: ShopLineInput[], signedIn: boolean) =>
  shopPost<ShopQuote>(slug, `${base(slug)}/quote/`, { lines }, signedIn);
export const requestEmailCode = (slug: string, email: string) =>
  tenantPublicRequest<void>(slug, `${base(slug)}/email-code/`, post({ email }));
/** SH-3: `idempotencyKey` is one per checkout attempt, so a double submit or a retry returns the first order. */
export const placeShopOrder = (slug: string, body: OrderRequest, signedIn: boolean, idempotencyKey: string) =>
  shopPost<ShopOrderPlaced>(slug, `${base(slug)}/orders/`, body, signedIn, { "Idempotency-Key": idempotencyKey });
export const fetchOrderStatus = (slug: string, token: string) =>
  tenantPublicRequest<ShopBuyerOrder>(slug, `${base(slug)}/orders/${encodeURIComponent(token)}/`);
/** DEFECTS-UXA B1: a guest who left the hosted checkout restarts it from the status link; no body, the token is the handle. */
export const restartGuestCheckout = (slug: string, token: string) =>
  tenantPublicRequest<ShopCheckoutRestart>(slug, `${base(slug)}/orders/${encodeURIComponent(token)}/checkout/`, { method: "POST" });

export function listMemberShopOrders(makerspaceId: number, page: number) {
  const query = new URLSearchParams({ makerspace_id: String(makerspaceId), page: String(page) });
  return memberRequest<Paged<ShopBuyerOrder>>(`/member/shop/orders/?${query}`);
}
// An active event pickup may be interrupted or moved to the space while the order is open.
export function eventPickupRefreshInterval(order?: Partial<Pick<ShopBuyerOrder, "pickup_at" | "status">>): number | false {
  return order?.pickup_at === "event"
    && ["held", "awaiting_payment", "paid", "ready"].includes(order.status ?? "") ? 60_000 : false;
}

export const fetchMemberShopOrder = (orderId: number) => memberRequest<ShopBuyerOrder>(`/member/shop/orders/${orderId}/`);
export const cancelMemberShopOrder = (orderId: number) =>
  memberRequest<ShopBuyerOrder>(`/member/shop/orders/${orderId}/cancel/`, post({}));

/** Money exactly as the server computed it: the browser never re-prices. */
export const shopMoney = formatMoney;

export function priceRange(product: Pick<ShopPublicProduct, "price_from" | "price_to">, currency: string) {
  if (product.price_from === null || product.price_from === undefined) return "";
  if (product.price_to !== null && product.price_to !== undefined && product.price_to !== product.price_from) {
    return `${shopMoney(product.price_from, currency)} – ${shopMoney(product.price_to, currency)}`;
  }
  return shopMoney(product.price_from, currency);
}

type Tone = "success" | "warn" | "danger" | "neutral" | "info";
/** "In stock / Low / Sold out"; an exact count only when the product opted in and the server sent one. */
export function stockLabel(variant: Pick<ShopPublicVariant, "sold_out" | "stock_label" | "stock_count">): { label: string; tone: Tone } | null {
  if (variant.sold_out || variant.stock_label === "sold_out") return { label: t`Sold out`, tone: "danger" };
  const stockCount = variant.stock_count;
  const counted = stockCount !== null && stockCount !== undefined;
  if (variant.stock_label === "low") return { label: counted ? t`Low · ${ph({ stockCount })} left` : t`Low`, tone: "warn" };
  if (variant.stock_label === "in_stock") return { label: counted ? t`In stock · ${ph({ stockCount })} left` : t`In stock`, tone: "success" };
  return null;
}

export function variantLabel(product: Pick<ShopPublicProduct, "name" | "variants">, variant: Pick<ShopPublicVariant, "name">) {
  return product.variants.length > 1 && variant.name ? `${product.name} · ${variant.name}` : product.name;
}

export const ORDER_STATUS: Record<string, { label: string; tone: Tone }> = {
  held: { label: t`Held for you`, tone: "warn" }, awaiting_payment: { label: t`Awaiting payment`, tone: "warn" },
  paid: { label: t`Paid`, tone: "info" }, ready: { label: t`Ready to collect`, tone: "success" },
  collected: { label: t`Collected`, tone: "success" }, cancelled: { label: t`Cancelled`, tone: "neutral" },
  unfulfilled: { label: t`Could not be filled`, tone: "danger" }, refunded: { label: t`Returned`, tone: "neutral" },
};
/** `waived`: the order's charge was waived, so "Paid" would say money was taken (line-web-04a-r6 F3). */
export const orderStatus = (status: string, waived = false) => waived && status === "paid" ? { label: t`Waived`, tone: "info" as Tone }
  : ORDER_STATUS[status] ?? { label: status, tone: "neutral" as Tone };
/** Was money taken for this order? The screens' copy of the server's one rule (`payments.constants.money_taken`):
 *  settled, above nothing, and not waived. Staff orders carry `payment_status`, the buyer's `payment_waived`. */
export const moneyTaken = (order: { paid_at?: string | null; amount_due?: string | null; payment_status?: string | null; payment_waived?: boolean }) =>
  Boolean(order.paid_at) && Number(order.amount_due ?? 0) > 0 && order.payment_status !== "waived" && !order.payment_waived;
export const isUnpaid = (status: string) => status === "held" || status === "awaiting_payment";

const MESSAGES: Record<string, string> = {
  price_changed: t`Prices changed since you looked. Check the new total and confirm again.`,
  per_order_limit: t`That is more than one order may take of this item.`,
  member_only: t`Some of these items are for members only. Sign in with your membership to buy them.`,
  shop_closed: t`The shop is closed right now.`,
  feature_off: t`The shop is closed right now.`,
  hold_expired: t`Your hold ran out. Review the order and place it again.`,
  item_unavailable: t`One of these items is no longer on sale.`,
  pickup_event_invalid: t`That event is no longer open for pickups. Choose another.`,
  order_not_payable: t`This order can no longer be paid online. You can still pay at the desk when you collect it.`,
  checkout_unavailable: t`Online payment is unavailable right now. Try again in a few minutes.`,
};

export function shopErrorMessage(error: unknown, labelFor?: (variantId: number) => string) {
  if (!error) return "";
  if (!(error instanceof StructuredApiError)) return t`Something went wrong. Try again.`;
  if (error.status === 403 && error.code === "member_only" && Array.isArray(error.body.items)) {
    const names = error.body.items.filter((item): item is string => typeof item === "string").join(", ");
    if (names) return t`Only members of this space can buy these items: ${names}.`;
  }
  if (error.code === "out_of_stock") {
    const available = Number(error.body.available ?? 0);
    const name = labelFor?.(Number(error.body.variant_id));
    if (!name) return available > 0 ? t`One item: only ${available} left. Lower the quantity and try again.` : t`One item has just sold out.`;
    return available > 0 ? t`${name}: only ${available} left. Lower the quantity and try again.` : t`${name} has just sold out.`;
  }
  return (error.code && MESSAGES[error.code]) || error.detail || error.message;
}

export function unavailableShopVariants(error: unknown): number[] {
  if (!(error instanceof StructuredApiError) || error.status !== 409 || error.code !== "item_unavailable"
      || !Array.isArray(error.body.variant_ids)) return [];
  return error.body.variant_ids.filter((id): id is number => typeof id === "number" && Number.isSafeInteger(id));
}

/** A 409 price_changed carries the server's new quote; the buyer confirms it before paying. */
export function changedQuote(error: unknown): ShopQuote | null {
  if (!(error instanceof StructuredApiError) || error.code !== "price_changed") return null;
  const quote = error.body.quote as ShopQuote | undefined;
  return quote && typeof quote === "object" && "digest" in quote ? quote : null;
}
