// The holder's card photo in "My cards": take or choose a photo, crop it to the card's photo
// frame, upload it with consent, and optionally clean up its background on the server.
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { PhotoPicker } from "../../../components/photo-crop/PhotoPicker";
import { ErrorBlock } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api/errors";
import { CutoutPanel } from "../../cardEraser/CutoutPanel";
import { cardPath, myCardsKey, uploadCardPhoto, type MyCard } from "./api";
import { PhotoCleanup } from "./PhotoCleanup";
import { photoConsentText } from "../memberCard/photoConsentVersion";

export function CardPhotoSection({ card }: { card: MyCard }) {
  const client = useQueryClient();
  const [consent, setConsent] = useState(false);
  const [state, setState] = useState<{ busy: boolean; error: unknown; done: boolean; retryPhoto?: Blob }>({ busy: false, error: null, done: false });

  async function upload(photo: Blob) {
    if (!consent || state.busy) return;
    setState({ busy: true, error: null, done: false });
    try {
      await uploadCardPhoto(card, photo);
      setState({ busy: false, error: null, done: true });
      await client.invalidateQueries({ queryKey: myCardsKey });
      await client.invalidateQueries({ queryKey: ["member", "card-image"] });
      await client.invalidateQueries({ queryKey: ["member", "card-face"] });
    } catch (error) {
      const retryable = error instanceof TypeError || (error instanceof StructuredApiError && error.status >= 500);
      setState({ busy: false, error: error instanceof Error ? error : new Error(t`The photo couldn't be uploaded.`),
        done: false, retryPhoto: retryable ? photo : undefined });
    }
  }

  return <fieldset className="grid gap-2"><legend className="text-sm font-semibold text-ink">{t`Card photo`}</legend>
    <p className="text-xs text-muted">{card.photo_set ? t`A photo is on this card.` : t`No photo on this card yet.`}</p>
    <p className="text-xs text-muted">{t`You crop it to the card's photo spot before it is uploaded.`}</p>
    <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-5 w-5" checked={consent}
      disabled={state.busy} onChange={(event) => { setConsent(event.target.checked); if (!event.target.checked) setState({ busy: false, error: null, done: false }); }} />{photoConsentText("wallet")}</label>
    <PhotoPicker aspect={card.photo_aspect || 18 / 22} disabled={!consent} busy={state.busy}
      chooseLabel={card.photo_set ? t`Change the photo` : t`Choose a photo`} onPhoto={(photo) => void upload(photo)} />
    <p role="status" aria-live="polite" className="text-sm text-success-ink">{state.done ? t`Photo saved.` : ""}</p>
    <ErrorBlock error={state.error} onRetry={consent && state.retryPhoto ? () => { if (state.retryPhoto) void upload(state.retryPhoto); } : undefined} />
    <PhotoCleanup card={card} />
    <CutoutPanel target={{ scope: "member", cardPath: cardPath(card) }} photoSet={card.photo_set}
      onChanged={() => { void client.invalidateQueries({ queryKey: ["member", "card-image"] }); void client.invalidateQueries({ queryKey: ["member", "card-face"] }); }} />
  </fieldset>;
}
