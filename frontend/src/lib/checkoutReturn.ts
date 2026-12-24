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

/** Decision 2300: an entry lives until the next checkout starts, the tab closes, or this long has passed. */
export const CHECKOUT_ENTRY_MS = 30 * 60 * 1000;
export const PAY_LINK_ENTRY_MS = CHECKOUT_ENTRY_MS;

/** A checkout entry and when it was left; `at` is kept when the entry is rewritten (a cancelled gift). */
export type TimedEntry = { value: string; at: number };

export function writeEntry(key: string, value: string, at = Date.now()) {
  writeSession(key, JSON.stringify({ value, at }));
}

export function leaveForCheckout(key: string, value: string) {
  forgetAccountlessCheckouts();
  writeEntry(key, value);
}

/**
 * persona-fx-public r4 F1: the one read for every kind. An entry older than 30 minutes (or malformed, or from an
 * older format) is DELETED as it is read, token included, and reads as nothing.
 */
export function readEntry(key: string, now = Date.now()): TimedEntry | null {
  const raw = readSession(key);
  if (raw === null) return null;
  try {
    const { value, at } = (JSON.parse(raw) ?? {}) as { value?: unknown; at?: unknown };
    if (typeof value === "string" && typeof at === "number" && at <= now && now - at <= CHECKOUT_ENTRY_MS) return { value, at };
  } catch { /* fall through: not an entry we wrote */ }
  removeSession(key);
  return null;
}

export const rememberPayLinkCheckout = (token: string) => leaveForCheckout(PAY_LINK_CHECKOUT_KEY, token);
export const payLinkAtCheckout = (now = Date.now()) => readEntry(PAY_LINK_CHECKOUT_KEY, now)?.value ?? "";

/** A guest shop order: its space, and the order's status link when the buyer left from it. */
export type ShopCheckoutEntry = { slug: string; token?: string };
export const rememberShopCheckout = (entry: ShopCheckoutEntry) => leaveForCheckout(SHOP_CHECKOUT_KEY, JSON.stringify(entry));
export function shopAtCheckout(now = Date.now()): (ShopCheckoutEntry & { at: number }) | null {
  const entry = readEntry(SHOP_CHECKOUT_KEY, now);
  try {
    const value: unknown = JSON.parse(entry?.value ?? "null");
    if (!entry || !value || typeof value !== "object" || typeof (value as ShopCheckoutEntry).slug !== "string") return null;
    const { slug, token } = value as ShopCheckoutEntry;
    return { slug, token: typeof token === "string" ? token : undefined, at: entry.at };
  } catch { return null; }
}
