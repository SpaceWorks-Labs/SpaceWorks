import { memberRequest, staffRequest } from "../../lib/api";

export type AccountEmail = { email?: string; email_verified?: boolean; email_undo_days?: number };
export const accountEmailKey = ["auth", "account-email"] as const;

/** The signed-in person's own address, from the session profile. */
export const accountEmail = () => staffRequest<AccountEmail>("/auth/me");
/** Mails a link to the new address (decision 2263d). The shared client asks for recent re-authentication. */
export const requestEmailChange = (email: string) =>
  staffRequest<{ detail: string }>("/auth/email-change", { method: "POST", body: JSON.stringify({ email }) });
/** The link's token, from the same signed-in person. Every session ends, this one too. */
export const confirmEmailChange = (token: string) =>
  memberRequest<{ email: string; signed_out: boolean }>("/auth/email-change/confirm", { method: "POST", body: JSON.stringify({ token }) });
