import { removeSession } from "../../lib/safeStorage";
import { GIFT_CHECKOUT_KEY, leaveForCheckout, readEntry, writeEntry } from "../../lib/checkoutReturn";

/** The gift this tab left for the provider's checkout: `left:<token>`, or `cancelled:<token>` once the provider said so.
 *  Same tab only; the token is never part of the provider's return address (screens-07 r2 F5). Decision 2300
 *  (persona-fx-public r4 F1): like every account-less entry it lasts 30 minutes, and an expired one is deleted. */
const KEY = GIFT_CHECKOUT_KEY;
const read = () => {
  const entry = readEntry(KEY);
  const match = /^(left|cancelled):(.+)$/.exec(entry?.value ?? "");
  return entry && match ? { state: match[1], token: match[2], at: entry.at } : null;
};

// persona-fx-public r3 F1: leaving for a gift's checkout forgets a pay link or shop order left earlier in the tab.
export const rememberGiftCheckout = (token?: string) => { if (token) leaveForCheckout(KEY, `left:${token}`); };
export const forgetGiftCheckout = () => removeSession(KEY);
export const giftAtCheckout = () => read()?.token ?? "";
/** The gift entry with the time it was left, so a page left open can stop showing it after 30 minutes. */
export const giftCheckoutEntry = () => read();
export const giftMayBePaid = (token: string) => { const entry = read(); return entry?.state === "left" && entry.token === token; };
export function markGiftCheckoutCancelled() {
  const entry = read();
  if (entry) writeEntry(KEY, `cancelled:${entry.token}`, entry.at); // keeps the original time: the limit does not restart
}
