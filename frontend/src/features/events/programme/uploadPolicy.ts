import { deploymentStorageOrigins, plainHttpAllowed } from "../../../lib/storageOrigins";

/** Explicit deployment allowlist; never trust an arbitrary presign's origin. Includes the runtime
 *  `storageOrigins` of a prebuilt image (line-web-02-r3 F7). */
export function uploadOrigins() {
  return deploymentStorageOrigins()
}

export class PresignedDestinationError extends Error {}

export async function uploadToPresigned(url: string, init: RequestInit, allowedOrigins: readonly string[] = uploadOrigins()) {
  let target: URL;
  try { target = new URL(url); }
  catch { throw new PresignedDestinationError(); }
  // The same plain-http rule as `safeStorageUrl`: loopback, or a site that is itself served over http.
  if (!allowedOrigins.includes(target.origin) || !(target.protocol === "https:" || plainHttpAllowed(target)) || target.username || target.password) {
    throw new PresignedDestinationError();
  }
  return fetch(target.href, { ...init, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
}
