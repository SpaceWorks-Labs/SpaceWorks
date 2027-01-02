import { getAccessToken, staffRequest } from "../../lib/api";
import { browserSessionIdentity } from "../../lib/api/reauthentication";
import type { ReauthenticationResult, ReauthenticationStatus } from "../../generated/api";

export type { ReauthenticationResult } from "../../generated/api";
export const reauthenticationKey = ["reauthentication-status"] as const;
export const reauthenticationSessionKey = () => [...reauthenticationKey, browserSessionIdentity(getAccessToken())] as const;
export const reauthenticationStatus = () => staffRequest<ReauthenticationStatus>("/auth/reauth");
export const verifyIdentity = (password: string, code: string) => staffRequest<ReauthenticationResult>("/auth/reauth", {
  method: "POST", body: JSON.stringify({ password, code }),
});
/** The second factor after a provider sign-in: the code goes with the provider flow's own token. */
export const confirmSocialFactor = (token: string, code: string) => staffRequest<ReauthenticationResult>("/auth/reauth/social/factor", {
  method: "POST", body: JSON.stringify({ token, code }),
});
export const requestEnrollmentEmail =() => staffRequest<{ sent: boolean }>("/auth/reauth/enrollment/email", { method: "POST", body: "{}" });
export const confirmEnrollmentEmail = (token: string) => staffRequest<{ confirmed: boolean }>("/auth/reauth/enrollment/confirm", {
  method: "POST", body: JSON.stringify({ token }),
});
