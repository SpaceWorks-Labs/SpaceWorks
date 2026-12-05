// Domains whose designs have no back (EVENT-DESIGNS, decision 999): an event ticket or pass is one sheet. Twin of
// `layout_domains.FRONT_ONLY_DOMAINS` on the server, which switches the back off on every save and publish. A badge
// (`event_card`) turns over on its lanyard and keeps the full front-and-back studio like every ID card.
import type { CardDocument } from "./cardTypes";

export const FRONT_ONLY_DOMAINS = ["event_ticket"] as const;
export const isFrontOnly = (domain?: string) => (FRONT_ONLY_DOMAINS as readonly string[]).includes(domain ?? "");

/** The document as a front-only design shows it: an older two-sided ticket's back is switched off, never drawn or offered. */
export function forDomain(document: CardDocument, domain?: string): CardDocument {
  return isFrontOnly(domain) && document.back_enabled ? { ...document, back_enabled: false } : document;
}
