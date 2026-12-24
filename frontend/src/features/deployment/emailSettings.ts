import { t } from "@lingui/core/macro";

import type {
  ApiIntegrationSettings, EmailProviderEnum, OperationalNoticeSettings, PlatformEmailSettings,
} from "../../generated/api";

export const EMAIL_PROVIDERS = ["inherit", "smtp", "resend", "postmark", "ses", "brevo", "mailgun", "sendgrid"] as const satisfies readonly EmailProviderEnum[];
export type EmailProvider = typeof EMAIL_PROVIDERS[number];
export type OperationalNotices = OperationalNoticeSettings;
type SharedEmailFields = "email_provider" | "email_provider_configured" | "smtp_host" | "smtp_port" | "smtp_username"
  | "smtp_password_set" | "smtp_use_tls" | "smtp_use_ssl";
/** One editor reads two serializers: a space's `ApiIntegrationSettings` and the deployment's `PlatformEmailSettings`.
 *  Picked from the generated schema, so a renamed field breaks the build instead of the screen. */
export type EmailSettings = Pick<ApiIntegrationSettings, SharedEmailFields>
  & Pick<PlatformEmailSettings, SharedEmailFields>
  & Partial<Pick<ApiIntegrationSettings, "smtp_from_email">>
  & Partial<Pick<PlatformEmailSettings, "from_email" | "operational_notices">>;
export type EmailForm = {
  provider: EmailProvider;
  host: string;
  port: string;
  username: string;
  password: string;
  tls: boolean;
  ssl: boolean;
  sender: string;
  credentials: Record<string, string | boolean>;
  operational_notices?: OperationalNotices;
};
export const PROVIDER_FIELDS: Record<EmailProvider, string[]> = {
  inherit: [], smtp: [], resend: ["api_key"], postmark: ["server_token"], brevo: ["api_key"],
  sendgrid: ["api_key"], mailgun: ["api_key", "domain", "region"],
  ses: ["region", "access_key_id", "secret_access_key", "session_token"],
};
export function optionalProviderFields(provider: EmailProvider) {
  return ["account_key", ...(provider === "resend" ? ["webhook_secret"] : provider === "mailgun" ? ["webhook_signing_key"] : [])];
}
export function emailForm(settings?: EmailSettings): EmailForm {
  return {
    provider: settings?.email_provider || (settings?.smtp_host ? "smtp" : "inherit"),
    host: settings?.smtp_host ?? "", port: String(settings?.smtp_port ?? 587),
    username: settings?.smtp_username ?? "", password: "", tls: settings?.smtp_use_tls ?? true,
    ssl: settings?.smtp_use_ssl ?? false, sender: settings?.from_email ?? settings?.smtp_from_email ?? "", credentials: {},
    ...(settings?.operational_notices ? { operational_notices: settings.operational_notices } : {}),
  };
}
export function emailValidation(form: EmailForm, saved?: EmailSettings): string | null {
  // An emptied hours box is NaN, never 0; this form saves without the browser's own check (screens-01b F13).
  const { cooldown_seconds, escalation_seconds } = form.operational_notices ?? {};
  if ([cooldown_seconds, escalation_seconds].some(seconds => seconds !== undefined && Number.isNaN(seconds))) return t`Enter the hours for failure alerts.`;
  if (form.provider === "inherit") return null;
  if (!form.sender.trim() || !/^[^\s@<>]+@[^\s@<>]+$/.test(form.sender.trim())) return t`Enter a verified sender email address.`;
  if (form.provider === "smtp") {
    if (!form.host.trim()) return t`Enter an SMTP host.`;
    if (!/^\d+$/.test(form.port) || Number(form.port) < 1 || Number(form.port) > 65535) return t`Enter an SMTP port from 1 to 65,535.`;
    if (form.tls && form.ssl) return t`Choose STARTTLS or implicit SSL.`;
    return null;
  }
  const changed = Object.keys(form.credentials).length > 0 || saved?.email_provider !== form.provider;
  if (!changed && saved?.email_provider_configured) return null;
  const required = PROVIDER_FIELDS[form.provider].filter(key => key !== "session_token"
    && !(form.provider === "ses" && form.credentials.workload_identity && ["access_key_id", "secret_access_key"].includes(key)));
  if (required.some(key => !String(form.credentials[key] ?? "").trim())) return t`Enter all required provider fields to replace the saved configuration.`;
  return null;
}
/** Which saved secrets this change of provider removes. The API refuses the change unless the write names
 *  them, and the screen says so before Save (B13-r3 F1). */
export function removedSecrets(form: EmailForm, saved?: EmailSettings) {
  const before = emailForm(saved).provider;
  const moved = !!saved && form.provider !== before;
  const local = (provider: EmailProvider) => provider === "inherit" || provider === "smtp";
  return {
    password: moved && !!saved.smtp_password_set && form.provider !== "smtp",
    credentials: moved && !local(before) && local(form.provider),
  };
}
export function removalNotice(form: EmailForm, saved?: EmailSettings): string | null {
  const removed = removedSecrets(form, saved);
  if (removed.password) return t`Saving removes the saved SMTP password. You are asked for your own password.`;
  if (removed.credentials) return t`Saving removes the saved provider credentials. You are asked for your own password.`;
  return null;
}
export function emailPayload(form: EmailForm, platform: boolean, saved?: EmailSettings) {
  const removed = removedSecrets(form, saved);
  const payload: Record<string, unknown> = { email_provider: form.provider === "inherit" && platform ? "" : form.provider };
  if (platform && form.operational_notices !== undefined) payload.operational_notices = form.operational_notices;
  if (removed.password) payload.smtp_password = "";
  if (removed.credentials) payload.email_provider_config = {};
  if (form.provider === "inherit") {
    // The legacy platform fallback uses an empty host; selecting environment must clear it.
    if (platform) payload.smtp_host = "";
    return payload;
  }
  payload[platform ? "from_email" : "smtp_from_email"] = form.sender.trim();
  if (form.provider === "smtp") {
    Object.assign(payload, { smtp_host: form.host.trim(), smtp_port: Number(form.port),
      smtp_username: form.username, smtp_use_tls: form.tls, smtp_use_ssl: form.ssl });
    if (form.password) payload.smtp_password = form.password;
  } else if (Object.keys(form.credentials).length) {
    const workload = platform && form.provider === "ses" && form.credentials.workload_identity === true;
    payload.email_provider_config = Object.fromEntries(Object.entries(form.credentials).filter(([key, value]) =>
      value !== "" && !(workload && ["access_key_id", "secret_access_key", "session_token"].includes(key))));
  }
  return payload;
}
