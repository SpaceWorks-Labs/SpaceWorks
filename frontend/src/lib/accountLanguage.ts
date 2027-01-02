import type { LocaleCode } from "../generated/locales";

/** PATCH /auth/me body for the account's language. `keepalive`: choosing a language reloads the page straight away. */
export const accountLanguageInit = (code: LocaleCode | null): RequestInit => ({
  method: "PATCH", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preferred_locale: code }),
});
