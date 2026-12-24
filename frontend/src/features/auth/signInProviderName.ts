import { t } from "@lingui/core/macro";
import type { SocialConfig } from "./socialSdk";

/** The name people know a sign-in provider by; the server stores keys such as `google` or `oidc:acme`. */
export function signInProviderName(provider: string, config?: SocialConfig) {
  if (provider === "google") return t`Google`;
  if (provider === "apple") return t`Apple`;
  if (provider === "github") return t`GitHub`;
  const oidc = provider.startsWith("oidc:") ? config?.[provider as `oidc:${string}`] : undefined;
  return oidc?.display_name || provider.replace(/^oidc[:_-]?/, "").replace(/[-_]/g, " ");
}
