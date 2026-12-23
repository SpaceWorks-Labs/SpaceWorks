import { t } from "@lingui/core/macro";
import { useState } from "react";

import { PhotoConsent } from "./PhotoConsent";
import { BoxArt } from "../../../components/BoxSpinner";
import { isSurfaceOff, StructuredApiError } from "../../../lib/api/errors";
import { useCopyProfilePhotoToCard, useProfilePhoto } from "../../profile/accountPhoto/profilePhotoApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";


/**
 * "Use my profile photo for my card" (JOIN-D, decision 11). The card gets its OWN copy and this space's own consent, so
 * the box is ticked here even though the person already consented to keep the profile photo on their account.
 * Replacing or removing the profile photo later never changes the card.
 */
export function UseProfilePhoto({ makerspaceId }: { makerspaceId: number }) {
  const photo = useProfilePhoto();
  const copy = useCopyProfilePhotoToCard(makerspaceId);
  const [consent, setConsent] = useState(false);
  if (photo.isLoading || photo.error) return null;
  if (!photo.data?.has_photo) {
    return <p className="mt-3 text-sm text-muted">{t`Add a profile photo in your profile to reuse it for your card.`}</p>;
  }
  // The copy endpoint uses the same generic 404 for a disabled copy and a missing own card.
  const genericNotFound = copy.error instanceof StructuredApiError && copy.error.status === 404
    && (copy.error.code === "not_found" || copy.error.code === undefined);
  if (genericNotFound || isSurfaceOff(copy.error)) return <LiveStatus className="mt-3 text-sm text-muted">{t`This makerspace does not copy profile photos onto cards.`}</LiveStatus>;
  return <div className="mt-3 grid gap-2 rounded-lg border border-line p-3">
    <h4 className="text-sm font-semibold text-ink">{t`Use my profile photo`}</h4>
    <PhotoConsent context="profile" checked={consent} onChange={setConsent} />
    <div><button type="button" className="desk-button min-h-11" disabled={!consent || copy.isPending}
      onClick={() => copy.mutate(undefined, { onSuccess: () => setConsent(false) })}>
      {copy.isPending ? <><BoxArt size={16} mono />{t`Copying…`}</> : t`Use my profile photo for my card`}</button></div>
    <p role="status" aria-live="polite" className="text-xs text-muted">{copy.isSuccess && !copy.isPending ? t`Your card now has a copy of your profile photo.` : ""}</p>
    {copy.error ? <p role="alert" className="text-sm text-danger">{copy.error instanceof Error ? copy.error.message : t`Could not copy your photo.`}</p> : null}
  </div>;
}
