import { runtimeTenantConfig } from "./runtimeConfig";

/**
 * This deployment's object-storage origins (line-web-02-r3 F7): this site, the build-time
 * `VITE_EVENT_UPLOAD_ORIGINS`, and the runtime `storageOrigins` a prebuilt image publishes in config.js
 * (storage on another origin, such as R2). Lives in `lib/` so `lib/urlSafety.ts` and the events upload
 * policy share it without `lib/` importing a feature.
 */
export function deploymentStorageOrigins(): string[] {
  const origins = [globalThis.location.origin, ...String(import.meta.env.VITE_EVENT_UPLOAD_ORIGINS ?? "").split(","),
    ...(runtimeTenantConfig().storageOrigins ?? [])].map(value => value.trim()).filter(value => /^https?:\/\/[^/]+$/.test(value));
  return [...new Set(origins)];
}

const LOOPBACK_HOSTS = ["localhost", "127.0.0.1", "[::1]"];

/** Plain http only for a loopback host (local development) or when the site itself is http (a LAN self-host). */
export function plainHttpAllowed(url: URL): boolean {
  return url.protocol === "http:" && (LOOPBACK_HOSTS.includes(url.hostname) || globalThis.location.protocol === "http:");
}
