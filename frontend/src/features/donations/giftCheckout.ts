import { readSession, removeSession, writeSession } from "../../lib/safeStorage";

/** The gift this tab left for the provider's checkout: `left:<token>`, or `cancelled:<token>` once the provider said so.
 *  Same tab only; the token is never part of the provider's return address (screens-07 r2 F5). */
const KEY = "spaceworks.gift.checkout";
const read = () => /^(left|cancelled):(.+)$/.exec(readSession(KEY) ?? "");

export const rememberGiftCheckout = (token?: string) => { if (token) writeSession(KEY, `left:${token}`); };
export const forgetGiftCheckout = () => removeSession(KEY);
export const giftAtCheckout = () => read()?.[2] ?? "";
export const giftMayBePaid = (token: string) => readSession(KEY) === `left:${token}`;
export function markGiftCheckoutCancelled() {
  const token = giftAtCheckout();
  if (token) writeSession(KEY, `cancelled:${token}`);
}
