import { t } from "@lingui/core/macro";
import type { ShopCashSession, ShopQuote, ShopReceipt, ShopStaffOrder } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import type { ReceiptDelivery } from "./receiptDelivery";
import type { Paged } from "./staffShopApi";

/** Release 2 L22: orders at the desk, the till, receipts, cash sessions and the shop report. */
export type { ShopCashSession, ShopQuote, ShopReceipt, ShopStaffOrder };
export type PayMethod = "cash" | "upi" | "card_machine";
export type Line = { variant_id: number; quantity: number };
export type ShopCurrencyReport = {
  currency: string;
  totals: { orders: number; sales: string; refunds: string; net: string; tax: string };
  by_channel: { channel: string; orders: number; sales: string }[];
  by_method: { method: string; amount: string }[];
  by_month: { month: string; sales: string; refunds: string }[];
  top_items: { label: string; quantity: number; sales: string }[];
};

const post = (body: unknown = {}): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
const space = (ms: number) => `/admin/makerspaces/${ms}/shop`;
const order = (id: number) => `/admin/shop/orders/${id}`;

/** Kept for its name (2157); screens word a method with `paymentMethodLabel` (lib/money), the one shared wording. */
export const METHOD_LABELS: Record<string, string> = { cash: t`Cash`, upi: "UPI", card_machine: t`Card machine`, online: t`Online` };
export const CHANNEL_LABELS = (): Record<string, string> => ({ online: t`Online`, pos: t`Desk sale` });

/** The queue's server filters. SH2 adds `buyer`/`product`; DEEP-UX-4 adds `q` (order number or buyer). */
export type ShopOrderFilters = { status?: string; channel?: string; code?: string; buyer?: string; product?: string; q?: string; page: number };
/** `status_counts` counts every status under the other filters (the queue tabs' badges). */
export type ShopOrderPage = Paged<ShopStaffOrder> & { status_counts?: Record<string, number> };
export function listOrders(ms: number, filters: ShopOrderFilters) {
  const query = new URLSearchParams({ page: String(filters.page) });
  for (const key of ["status", "channel", "code", "buyer", "product", "q"] as const) if (filters[key]) query.set(key, String(filters[key]));
  return staffRequest<ShopOrderPage>(`${space(ms)}/orders/?${query}`);
}
export const fetchOrder = (id: number) => staffRequest<ShopStaffOrder>(`${order(id)}/`);
export const movePickupToSpace = (id: number) => staffRequest<ShopStaffOrder>(`${order(id)}/move-pickup-to-space/`, post());
export const markReady = (id: number) => staffRequest<ShopStaffOrder>(`${order(id)}/ready/`, post());
export const collectOrder = (id: number, pickupCode: string) =>
  staffRequest<ShopStaffOrder>(`${order(id)}/collect/`, post({ pickup_code: pickupCode }));
export const takePayment = (id: number, body: { method: PayMethod; reference: string; hand_over: boolean }) =>
  staffRequest<ShopStaffOrder>(`${order(id)}/take-payment/`, post(body));
export const cancelOrder = (id: number, reason: string) => staffRequest<ShopStaffOrder>(`${order(id)}/cancel/`, post({ reason }));
export type ReturnRow = { line_id: number; quantity: number; disposition: "restock" | "write_off" };
export const returnItems = (id: number, rows: ReturnRow[], reason: string, key: string) =>
  staffRequest<ShopStaffOrder>(`${order(id)}/returns/`, { ...post({ rows, reason }), headers: { "Idempotency-Key": key } });
export const fetchReceipt = (id: number) => staffRequest<ShopReceipt>(`${order(id)}/receipt/`);
export const emailReceipt = (id: number, email: string, confirmOther = false) =>
  staffRequest<ReceiptDelivery>(`${order(id)}/receipt/`,
    post(email ? { email, ...(confirmOther && { confirm_other_address: true }) } : {}));

export const posQuote = (ms: number, lines: Line[], memberId: number | null) =>
  staffRequest<ShopQuote>(`${space(ms)}/pos/quote/`, post({ lines, member_id: memberId }));
export type SaleBody = { lines: Line[]; member_id: number | null; method: PayMethod; reference: string; quote_digest: string;
  receipt_email?: string };
/** `receipt` is present when an address was given. */
export type ShopSale = ShopStaffOrder & { receipt?: ReceiptDelivery };
export const posSale = (ms: number, body: SaleBody, key: string) =>
  staffRequest<ShopSale>(`${space(ms)}/pos/sale/`, { ...post(body), headers: { "Idempotency-Key": key } });
export const findMembers = (ms: number, q: string) =>
  staffRequest<{ id: number; name: string }[]>(`${space(ms)}/members/?${new URLSearchParams({ q })}`);

export const listCashSessions = (ms: number) => staffRequest<Paged<ShopCashSession>>(`${space(ms)}/cash-sessions/`);
export const openCash = (ms: number, openingFloat: string) =>
  staffRequest<ShopCashSession>(`${space(ms)}/cash-sessions/`, post({ opening_float: openingFloat }));
export const closeCash = (id: number, countedCash: string, note: string) =>
  staffRequest<ShopCashSession>(`/admin/shop/cash-sessions/${id}/close/`, post({ counted_cash: countedCash, note }));
export const confirmCash = (id: number) => staffRequest<ShopCashSession>(`/admin/shop/cash-sessions/${id}/confirm/`, post());

export function fetchReport(ms: number, from: string, to: string) {
  return staffRequest<{ by_currency?: ShopCurrencyReport[] }>(`${space(ms)}/report/?${new URLSearchParams({ from, to })}`);
}
