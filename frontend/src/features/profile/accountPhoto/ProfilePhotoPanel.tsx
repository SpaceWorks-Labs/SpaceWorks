import { formatLocale } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useId, useRef, useState } from "react";

import { BoxArt } from "../../../components/BoxSpinner";
import { PhotoPicker } from "../../../components/photo-crop/PhotoPicker";
import { ConfirmDialog, ErrorText, SettingsSection } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { PROFILE_PHOTO_ASPECT, useProfilePhoto, useRemoveProfilePhoto, useUploadProfilePhoto } from "./profilePhotoApi";
import { photoConsentText } from "../../members/memberCard/photoConsentVersion";

/**
 * The person's own profile photo: private, one per account, cropped here in the browser (the server re-encodes it and
 * strips EXIF anyway). It is NOT the public avatar. A member card or a join form only ever gets a copy when the
 * person chooses "Use my profile photo", and each copy carries that space's own consent.
 *
 * Consent gates the whole flow: nothing is presigned or uploaded until the box is ticked.
 */
export function ProfilePhotoPanel() {
  const photo = useProfilePhoto();
  const upload = useUploadProfilePhoto();
  const remove = useRemoveProfilePhoto();
  const consentId = useId();
  const [consent, setConsent] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const uploading = useRef(false);
  const has = Boolean(photo.data?.has_photo);
  const failure = upload.error ?? (confirmRemove ? null : remove.error);
  return <SettingsSection title={t`Profile photo`}>
    <div className="grid gap-3 py-4">
      <p className="text-sm text-muted">{t`Only you can see this photo. It is not your public avatar. Member cards and join forms get a copy only when you choose to use it.`}</p>
      <div className="flex flex-wrap items-center gap-4">
        {photo.data?.url
          ? <img src={photo.data.url} alt={t`Your profile photo`} className="h-24 w-24 rounded-full border border-line object-cover" />
          : <span className="inline-flex h-24 w-24 items-center justify-center rounded-full border border-dashed border-line text-xs text-muted">{t`No photo`}</span>}
        <p className="text-sm text-muted">{has && photo.data?.consent_at
          ? t`On file since ${ph({ consentAt: new Date(photo.data.consent_at).toLocaleDateString(formatLocale()) })}.` : t`No profile photo yet.`}</p>
      </div>
      <label className="flex items-start gap-3 text-sm text-ink" htmlFor={consentId}>
        <input id={consentId} type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
        <span>{photoConsentText("account")}</span>
      </label>
      <PhotoPicker aspect={PROFILE_PHOTO_ASPECT} disabled={!consent || remove.isPending} busy={upload.isPending}
        chooseLabel={has ? t`Replace photo` : t`Choose a photo`}
        onPhoto={(blob, box) => {
          if (!consent || remove.isPending || uploading.current) return;
          uploading.current = true;
          upload.mutate({ file: new File([blob], "profile-photo.jpg", { type: blob.type || "image/jpeg" }), box },
            { onSettled: () => { uploading.current = false; } });
        }} />
      {has ? <div><button type="button" className="desk-button-danger-outline min-h-11" disabled={remove.isPending || upload.isPending} onClick={() => { remove.reset(); setConfirmRemove(true); }}>
        {remove.isPending ? <><BoxArt size={16} mono />{t`Removing…`}</> : t`Remove photo`}</button></div> : null}
      <p role="status" aria-live="polite" className="text-xs text-muted">{upload.isSuccess && !upload.isPending ? t`Photo saved.` : ""}</p>
      {photo.error ? <ErrorText message={photo.error.message} onRetry={isRetryable(photo.error) ? () => { void photo.refetch(); } : undefined} /> : null}
      {failure ? <ErrorText message={failure.message} /> : null}
      <ConfirmDialog open={confirmRemove} title={t`Remove profile photo?`} tone="danger" confirmLabel={t`Remove photo`}
        message={t`This removes the private photo from your account. You can upload a new one at any time.`}
        pending={remove.isPending} error={remove.error} onCancel={() => { remove.reset(); setConfirmRemove(false); }}
        onConfirm={() => remove.mutate(undefined, { onSuccess: () => setConfirmRemove(false) })} />
    </div>
  </SettingsSection>;
}
