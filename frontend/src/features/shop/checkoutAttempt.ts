import { readStorage, removeStorage, writeStorage } from "../../lib/safeStorage";

/**
 * The Idempotency-Key of the checkout in progress, kept beside the basket so a reload after a lost answer
 * still reaches the first order. The stored record names the basket, pickup place and kind of buyer,
 * never the email address: the server refuses the key if the address differs.
 */
export type Attempt = { signature: string; key: string };

const storageKey = (slug: string) => `spaceworks.shop.attempt:${slug}`;
/** After a day, the same basket is a new purchase, not a retry. */
const RETRY_FOR_MS = 24 * 60 * 60 * 1000;

function storedKey(slug: string, basket: string): string | null {
  try {
    const stored = JSON.parse(readStorage(storageKey(slug), "null")) as { basket?: unknown; key?: unknown; at?: unknown } | null;
    return stored && stored.basket === basket && typeof stored.key === "string" && typeof stored.at === "number"
      && Date.now() - stored.at < RETRY_FOR_MS ? stored.key : null;
  } catch {
    return null;
  }
}

/** The same attempt keeps its key; a changed basket, pickup place or address gets a new one. */
export function nextAttempt(slug: string, current: Attempt | null, basket: string, buyer: string): Attempt {
  const signature = JSON.stringify([basket, buyer]);
  if (current?.signature === signature) return current;
  const key = (current ? null : storedKey(slug, basket)) ?? crypto.randomUUID();
  writeStorage(storageKey(slug), JSON.stringify({ basket, key, at: Date.now() }));
  return { signature, key };
}

export function forgetAttempt(slug: string) {
  removeStorage(storageKey(slug));
}
