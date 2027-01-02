import { useQuery } from "@tanstack/react-query";
import type { SocialConfig } from "./socialSdk";
import type { PublicConfig } from "../../generated/api";
import { publicV1Request } from "../../lib/api";

type Switch = { enabled?: boolean };
export type PublicSignInConfig = {
  selfServeAccounts: boolean;
  passwordLogin: boolean;
  passkeysEnabled: boolean;
  /** `/config` carries `phone_login` only when SMS is configured, the switch is on and member accounts are on. */
  phoneLogin: boolean;
  /** Present only once the deployment has Turnstile keys. */
  turnstileSiteKey?: string;
};

type SignInResponse = Omit<Partial<PublicConfig>, "social_auth"> & { social_auth?: SocialConfig };

export function useSignInConfigQuery(enabled = true) {
  return useQuery({ queryKey: ["public-sign-in-config"], queryFn: () => publicV1Request<SignInResponse>("/config"),
    enabled, staleTime: 60_000, retry: false });
}

const OPEN: PublicSignInConfig = { selfServeAccounts: true, passwordLogin: true, passkeysEnabled: false, phoneLogin: false };

/**
 * The sign-in switches from `/api/v1/config`. The account switches appear only when turned off,
 * so an absent key -- and a failed request -- mean available. Passkeys are offered only when the
 * config says so (S-A's platform switch); a failed request shows no passkey control.
 */
export function usePublicSignInConfig() {
  const { data } = useSignInConfigQuery();
  if (!data) return OPEN;
  const off = (value: unknown) => (value as Switch | undefined)?.enabled === false;
  return {
    selfServeAccounts: !off(data.member_accounts) && !off(data.self_registration),
    passwordLogin: !off(data.password_login),
    passkeysEnabled: data.passkeys_enabled === true,
    phoneLogin: (data.phone_login as Switch | undefined)?.enabled === true,
    turnstileSiteKey: data.turnstile_site_key || undefined,
  };
}
