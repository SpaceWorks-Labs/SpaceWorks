import { readSession, removeSession, writeSession } from "../../lib/safeStorage";
import { GIFT_CHECKOUT_KEY, leaveForCheckout } from "../../lib/checkoutReturn";

/** The gift this tab left for the provider's checkout: `left:<token>`, or `cancelled:<token>` once the provider said so.
 *  Same tab only; the token is never part of the provider's return address (screens-07 r2 F5). */
const KEY = GIFT_CHECKOUT_KEY;
const read = () => /^(left|cancelled):(.+)$/.exec(readSession(KEY) ?? "");

// persona-fx-public r3 F1: leaving for a gift's checkout forgets a pay link or shop order left earlier in the tab.
export const rememberGiftCheckout = (token?: string) => { if (token) leaveForCheckout(KEY, `left:${token}`); };
export const forgetGiftCheckout = () => removeSession(KEY);
export const giftAtCheckout = () => read()?.[2] ?? "";
export const giftMayBePaid = (token: string) => readSession(KEY) === `left:${token}`;
export function markGiftCheckoutCancelled() {
  const token = giftAtCheckout();
  if (token) writeSession(KEY, `cancelled:${token}`);
}
