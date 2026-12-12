import { t } from "@lingui/core/macro";

/** [title, one-line help, extra English search terms (never shown)]. */
export type Meta = [title: string, description: string, keywords: string];

/**
 * Decision 1093: single settings a search should land on directly. Each one lives in a section
 * of Settings and is gated exactly like that section; `anchor` is the field's DOM id, which the
 * settings page focuses on arrival (settingsDeepLink.ts). Add one here only for a field whose
 * editor renders that id.
 */
export const FIELD_META = (): Record<string, { section: string; anchor: string; capability?: string; meta: Meta }> => ({
  "profile-timezone": { section: "general", anchor: "profile-timezone",
    meta: [t`Time zone`, t`The space's time zone: opening hours, due dates and reports use it.`, "timezone time zone tz clock local time midnight"] },
  "profile-currency": { section: "general", anchor: "profile-currency",
    meta: [t`Default currency`, t`The currency new prices and charges start in.`, "currency money usd eur inr gbp default currency"] },
  "profile-country": { section: "general", anchor: "profile-country",
    meta: [t`Country`, t`Where the space is, for addresses, tax and phone numbers.`, "country region nation locale"] },
  "registered-name": { section: "branding", anchor: "registered-name",
    meta: [t`Registered name`, t`The legal name printed on receipts and invoices.`, "registered legal name company organisation organization receipts invoices"] },
  "public-display-name": { section: "branding", anchor: "public-display-name",
    meta: [t`Public display name`, t`The name people see on the public pages.`, "display name public name title rename"] },
  "space-colours": { section: "branding", anchor: "space-colours",
    meta: [t`Colours`, t`The accent and theme colours of the public pages and member area.`, "colours colors theme accent palette brand dark light"] },
  "custom-domain": { section: "branding", anchor: "custom-domain",
    meta: [t`Custom domain`, t`Serve the public pages from your own domain name.`, "custom domain dns cname own domain website"] },
  "kiosk-station-name": { section: "lending", anchor: "kiosk-station-name", capability: "inventory.kiosk",
    meta: [t`Kiosk station`, t`Name and unlock the self-service kiosk at the desk.`, "kiosk station self service tablet desk pin"] },
});

/**
 * Platform settings for the superadmin (`/admin/platform?section=<key>` and the platform pages),
 * from the same pages PlatformSettingsPanel and platformSettingsLinks describe.
 */
export const PLATFORM_META = (): Record<string, Meta> => ({
  "sign-in": [t`Sign-in providers and methods`, t`Google, GitHub and other accounts people sign in with, and which sign-in methods are offered.`,
    "login methods sign in signin log in password social google github apple microsoft clerk oidc phone sms otp self registration passkeys two-step mfa"],
  sso: [t`Single sign-on`, t`Let an organization's own identity provider sign its people in.`, "sso saml oidc identity provider okta azure entra keycloak clerk"],
  "feature-defaults": [t`Feature defaults`, t`What a new space starts with and how many spaces use each feature.`, "feature defaults modules areas new space template"],
  stripe: [t`Stripe Connect`, t`Let hosted spaces take card payments through the platform's Stripe account.`, "stripe connect payments cards platform account"],
  email: [t`Platform email`, t`The server and address the platform sends email from.`, "email smtp sender from address mail server platform"],
  providers: [t`Messaging providers`, t`SMS, WhatsApp and app push accounts spaces can send through.`, "sms whatsapp twilio meta push fcm apns messaging providers credentials"],
  "chat-templates": [t`Chat templates`, t`The default wording of chat and SMS messages.`, "chat templates sms wording messages"],
  "mobile-apps": [t`Mobile apps`, t`The phone apps allowed to sign in, and the links that open them.`, "mobile apps android ios app links attestation"],
  wallet: [t`Platform wallet passes`, t`The wallet-pass credentials every space uses unless it sets its own.`, "wallet passes apple google platform credentials"],
  eraser: [t`Platform background eraser`, t`The background-removal service for card photos every space uses unless it sets its own.`, "background eraser cutout remove bg platform"],
  legal: [t`Privacy and terms`, t`The privacy policy and terms of use every space shows unless it writes its own.`, "privacy policy terms legal gdpr"],
  deployment: [t`Version & deployment`, t`Which version runs here and how this server is set up.`, "version deployment update release server hosting"],
  "platform-access": [t`People & roles (platform)`, t`Accounts, staff and Space Managers across every space.`, "accounts people staff space managers disable reset two-step"],
  "platform-security": [t`Platform security & audit`, t`IP rules, sign-in blocks, security locks for each space and the audit log.`, "ip rules blocks security locks audit log"],
  "platform-data": [t`Data & recovery`, t`Backups, offsite copies, restore drills and moving spaces between servers.`, "backup restore offsite drills migration move server"],
  "platform-limits": [t`Per-space limits`, t`Each space's limits, hosting other makerspaces and request rates.`, "limits quota plan rate hosting"],
});
