/** Explicit deployment allowlist; never trust an arbitrary presign's origin. */
export function uploadOrigins() {
  return [globalThis.location.origin, ...String(import.meta.env.VITE_EVENT_UPLOAD_ORIGINS ?? '').split(',')]
    .map(value => value.trim()).filter(value => /^https?:\/\/[^/]+$/.test(value))
}

export class PresignedDestinationError extends Error {}

export async function uploadToPresigned(url: string, init: RequestInit, allowedOrigins: readonly string[] = uploadOrigins()) {
  let target: URL;
  try { target = new URL(url); }
  catch { throw new PresignedDestinationError(); }
  const developmentHttp = target.protocol === "http:" &&
    (target.origin === globalThis.location.origin || ["localhost", "127.0.0.1", "[::1]"].includes(target.hostname));
  if (!allowedOrigins.includes(target.origin) || !(target.protocol === "https:" || developmentHttp) || target.username || target.password) {
    throw new PresignedDestinationError();
  }
  return fetch(target.href, { ...init, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
}
