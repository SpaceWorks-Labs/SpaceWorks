import { describe, expect, it } from "vitest";

import { emailForm, emailPayload, removalNotice, type EmailForm, type EmailSettings } from "./emailSettings";

const saved = (over: Partial<EmailSettings>) => ({
  email_provider: "smtp", smtp_host: "mail.example.org", smtp_port: 587, smtp_username: "u",
  smtp_password_set: true, smtp_use_tls: true, smtp_use_ssl: false, email_provider_configured: false, ...over,
}) as EmailSettings;
const to = (stored: EmailSettings, over: Partial<EmailForm>) => ({ ...emailForm(stored), ...over });

describe("a change of provider with a saved secret", () => {
  it("says the SMTP password goes, and sends it empty", () => {
    const stored = saved({});
    const form = to(stored, { provider: "inherit" });
    expect(removalNotice(form, stored)).toContain("removes the saved SMTP password");
    expect(emailPayload(form, false, stored)).toEqual({ email_provider: "inherit", smtp_password: "" });
  });
  it("says the provider credentials go, and sends them empty", () => {
    const stored = saved({ email_provider: "resend", smtp_password_set: false, email_provider_configured: true });
    const form = to(stored, { provider: "inherit" });
    expect(removalNotice(form, stored)).toContain("removes the saved provider credentials");
    expect(emailPayload(form, false, stored)).toEqual({ email_provider: "inherit", email_provider_config: {} });
  });
  it("says and sends nothing when the provider stays", () => {
    const stored = saved({});
    const form = to(stored, { sender: "a@x.org" });
    expect(removalNotice(form, stored)).toBeNull();
    expect(emailPayload(form, false, stored)).not.toHaveProperty("smtp_password");
  });
});
