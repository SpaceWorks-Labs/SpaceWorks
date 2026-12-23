import { configuredApiUrl } from "./runtimeConfig";
import { deploymentStorageOrigins, plainHttpAllowed } from "./storageOrigins";

export { deploymentStorageOrigins };

/** End-user navigation to an absolute secure address supplied by a server (checkout, identity provider). */
export function safeExternalUrl(value: string | null | undefined, options?: { allow?: readonly string[] }): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    return !options?.allow || options.allow.includes(url.hostname) ? url.href : null;
  } catch {
    return null;
  }
}

/** Where this deployment serves files from: its storage origins and its own API. */
export function deploymentDownloadOrigins(): string[] {
  const origins = deploymentStorageOrigins();
  try { origins.push(new URL(configuredApiUrl(), globalThis.location.origin).origin); } catch { /* relative API on this site */ }
  return origins;
}

/**
 * A short-lived signed download from this deployment (receipts, exports, card files): only the storage
 * origins the deployment configured for uploads (`VITE_EVENT_UPLOAD_ORIGINS`, plus this site) and the
 * deployment's own API origin (one-use backup and move links) are followed. Plain http is accepted for a
 * loopback host (local development) or when the site itself is served over http (a plain-http self-host),
 * so a configured origin is never downgraded from an https page.
 */
export function safeStorageUrl(value: string | null | undefined, allowedOrigins: readonly string[] = deploymentDownloadOrigins()): string | null {
  if (!value) return null;
  try {
    const url = new URL(value, globalThis.location.origin);
    if (url.username || url.password || !allowedOrigins.includes(url.origin)) return null;
    if (url.protocol === "https:") return url.href;
    return plainHttpAllowed(url) ? url.href : null;
  } catch {
    return null;
  }
}

/** A wallet pass is either Google's https save link or a signed file on this deployment's storage. */
export function safeDownloadOrExternalUrl(value: string | null | undefined): string | null {
  return safeStorageUrl(value) ?? safeExternalUrl(value);
}

const SCRIPT_SCHEMES = new Set(["javascript:", "data:", "vbscript:", "blob:", "file:", "filesystem:"]);

/**
 * An OAuth client's registered redirect URI, already matched by the server. Native apps register
 * custom schemes and loopback http, so only script-capable schemes and embedded credentials are refused.
 */
export function safeAppRedirect(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return SCRIPT_SCHEMES.has(url.protocol) || url.username || url.password ? null : url.href;
  } catch {
    return null;
  }
}

/** Use a checked address or stop: `requireUrl(safeExternalUrl(x), t\`...\`)` throws the translated refusal. */
export function requireUrl(url: string | null, refusal: string): string {
  if (!url) throw new Error(refusal);
  return url;
}

export function safeDecodeURIComponent(value: string, decode = decodeURIComponent): string {
  try { return decode(value); } catch { return value; }
}
