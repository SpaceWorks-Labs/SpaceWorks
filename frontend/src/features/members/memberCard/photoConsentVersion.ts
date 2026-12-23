// Decision 2099 (line-web-03-r2 F3): the photo-storage consent is versioned, and every finalise that records it sends
// the version and the language the person read it in, as waiver acceptances do (2094).
import { i18n } from "@lingui/core";
import { t } from "@lingui/core/macro";

export type PhotoConsentContext = "join" | "upload" | "profile" | "account" | "renewal" | "wallet";

/**
 * The consent text version shown today. Changing any text below means a NEW version: add a new entry with its own
 * messages (one Lingui message per version), point this constant at it, and add the version to the server's known
 * set (`accounts/profile_photo_storage.PROFILE_PHOTO_CONSENT_VERSIONS`, `makerspaces/member_card_storage.PHOTO_CONSENT_VERSIONS`
 * for the member card, join and renewal photos, `card_designs/photos.CARD_PHOTO_CONSENT_VERSIONS` for the wallet). The server
 * refuses a version it does not know.
 */
export const PHOTO_CONSENT_VERSION = "2026-12";

const TEXTS: Record<typeof PHOTO_CONSENT_VERSION, Record<PhotoConsentContext, () => string>> = {
  "2026-12": {
    join: () => t`I agree to my photo being stored privately for my member card and for staff to check it at the door. It is never shown publicly.`,
    upload: () => t`I agree to my photo being stored privately for staff to check my card at the door. It is never shown publicly, and it is deleted when this card is revoked.`,
    profile: () => t`I agree to this photo being stored privately on my member card for staff to check my card at the door. It is never shown publicly, and it is deleted when this card is revoked.`,
    account: () => t`I agree to keep this photo privately on my account. I can replace or remove it at any time.`,
    renewal: () => t`I agree to this photo being stored for my membership.`,
    wallet: () => t`I agree my photo is stored privately and printed on this card.`,
  },
};

export const photoConsentText = (context: PhotoConsentContext) => TEXTS[PHOTO_CONSENT_VERSION][context]();

export type PhotoConsentRecord = { consent_version: string; consent_locale: string };

/** What the finalise request records with `consent: true`: the text version and the language it was shown in. */
export const photoConsentRecord = (): PhotoConsentRecord => ({ consent_version: PHOTO_CONSENT_VERSION, consent_locale: i18n.locale });
