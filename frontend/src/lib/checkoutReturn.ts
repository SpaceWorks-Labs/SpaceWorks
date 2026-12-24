import { readSession, removeSession, writeSession } from "./safeStorage";

/**
 * persona-fx-public r3 F1: what this tab left for an ACCOUNT-LESS checkout. Every such checkout (pay link, gift,
 * guest shop order) returns to `/pay/complete`, so each one first forgets what an earlier one left: the return
 * page must never show an earlier payment, someone else's on a shared computer included. sessionStorage, so
 * another tab has its own. Values are handles the visitor already holds; none goes into the provider's address.
 */
export const PAY_LINK_CHECKOUT_KEY = "spaceworks.payLink.checkout";
export const GIFT_CHECKOUT_KEY = "spaceworks.gift.checkout";
export const SHOP_CHECKOUT_KEY = "spaceworks.shop.checkout";

export function forgetAccountlessCheckouts() {
  for (const key of [PAY_LINK_CHECKOUT_KEY, GIFT_CHECKOUT_KEY, SHOP_CHECKOUT_KEY]) removeSession(key);
}

export function leaveForCheckout(key: string, value: string) {
  forgetAccountlessCheckouts();
  writeSession(key, value);
}

/** Decision 2300: a pay-link entry lives until the next checkout starts, the tab closes, or this long has passed. */
export const PAY_LINK_ENTRY_MS = 30 * 60 * 1000;
export const rememberPayLinkCheckout = (token: string) =>
  leaveForCheckout(PAY_LINK_CHECKOUT_KEY, JSON.stringify({ token, at: Date.now() }));
export function payLinkAtCheckout(now = Date.now()): string {
  try {
    const value: unknown = JSON.parse(readSession(PAY_LINK_CHECKOUT_KEY) ?? "null");
    const { token, at } = (value ?? {}) as { token?: unknown; at?: unknown };
    if (typeof token !== "string" || typeof at !== "number" || now - at > PAY_LINK_ENTRY_MS || now < at) return "";
    return token;
  } catch { return ""; }
}

/** A guest shop order: its space, and the order's status link when the buyer left from it. */
export type ShopCheckoutEntry = { slug: string; token?: string };
export const rememberShopCheckout = (entry: ShopCheckoutEntry) => leaveForCheckout(SHOP_CHECKOUT_KEY, JSON.stringify(entry));
export function shopAtCheckout(): ShopCheckoutEntry | null {
  try {
    const value: unknown = JSON.parse(readSession(SHOP_CHECKOUT_KEY) ?? "null");
    if (!value || typeof value !== "object" || typeof (value as ShopCheckoutEntry).slug !== "string") return null;
    const { slug, token } = value as ShopCheckoutEntry;
    return { slug, token: typeof token === "string" ? token : undefined };
  } catch { return null; }
}
