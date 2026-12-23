import { t } from "@lingui/core/macro";

import { deploymentStorageOrigins, safeStorageUrl } from "./urlSafety";

/**
 * Every presigned upload outside the events area goes through here (decision 2092). It applies the
 * same rules as `uploadToPresigned` in `features/events/programme/uploadPolicy.ts` (only this
 * deployment's storage origins, no credentials, no cookies, no cache, no redirects, no referrer), with
 * the storage origin also read from the runtime config of a prebuilt image and plain http accepted on a
 * plain-http self-host (`safeStorageUrl`). A refused destination throws a translated message, never an
 * empty alert.
 */
export async function uploadToStorage(url: string, init: RequestInit): Promise<Response> {
  const target = safeStorageUrl(url, deploymentStorageOrigins());
  if (!target) throw new Error(t`The upload address is unavailable.`);
  return fetch(target, { ...init, credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer" });
}
