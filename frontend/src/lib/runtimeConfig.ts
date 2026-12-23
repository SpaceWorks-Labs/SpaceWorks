export type RuntimeTenantConfig = {
  apiUrl?: string;
  tenantToken?: string;
  // SaaS-only: when true and no tenantToken is set, the app resolves its
  // makerspace by request origin/Host via GET /bootstrap (one branded site per
  // domain). Set exclusively by the SaaS Caddy overlay's config.js. Absent for
  // central/dev/self-host deployments so their behavior stays unchanged.
  originBootstrap?: boolean;
  // Object-storage origins the browser may upload to and download from, published at runtime by
  // docker-entrypoint.d/30-write-config.sh from AWS_S3_PUBLIC_ENDPOINT_URL (prebuilt images).
  storageOrigins?: string[];
  uiDelightEnabled?: boolean;
  uiEasterEggsEnabled?: boolean;
};

declare global {
  interface Window {
    __TENANT__?: RuntimeTenantConfig;
  }
}

function clean(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

export function runtimeTenantConfig(): RuntimeTenantConfig {
  const config = typeof window === "undefined" ? undefined : window.__TENANT__;
  return {
    apiUrl: clean(config?.apiUrl) || undefined,
    tenantToken: clean(config?.tenantToken) || undefined,
    originBootstrap: config?.originBootstrap === true,
    storageOrigins: Array.isArray(config?.storageOrigins)
      ? config.storageOrigins.filter((value): value is string => typeof value === "string" && /^https?:\/\/[^/?#@\s]+$/.test(value))
      : [],
    uiDelightEnabled: typeof config?.uiDelightEnabled === "boolean" ? config.uiDelightEnabled : import.meta.env.VITE_UI_DELIGHT_ENABLED !== "false",
    uiEasterEggsEnabled: typeof config?.uiEasterEggsEnabled === "boolean" ? config.uiEasterEggsEnabled : import.meta.env.VITE_UI_EASTER_EGGS_ENABLED !== "false",
  };
}

export function configuredOriginBootstrap(): boolean {
  return runtimeTenantConfig().originBootstrap === true;
}

export function configuredTenantToken(): string {
  return (
    runtimeTenantConfig().tenantToken ||
    clean(import.meta.env.VITE_TENANT_TOKEN) ||
    ""
  );
}

export function configuredApiUrl(): string {
  return (
    runtimeTenantConfig().apiUrl ||
    clean(import.meta.env.VITE_API_URL) ||
    "http://localhost:8000/api"
  ).replace(/\/+$/, "");
}
