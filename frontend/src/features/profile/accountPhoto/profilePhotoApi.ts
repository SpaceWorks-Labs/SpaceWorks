// JOIN-D (decisions 11-13): the account-level profile photo. Server state only: a presign to the private staging key,
// one finalize that the server re-encodes (EXIF stripped), and a copy onto the member's own card in one space.
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { CropBox } from "../../../components/photo-crop/PhotoCropDialog";
import { memberRequest, memberRequestBlob } from "../../../lib/api";
import { memberCardKey } from "../../members/memberCard/api";
import { photoConsentRecord } from "../../members/memberCard/photoConsentVersion";
import { uploadToStorage } from "../../../lib/storageUpload";

/** The server re-encodes up to 8 MB; checked here so the person hears it before uploading. */
export const PROFILE_PHOTO_MAX_BYTES = 8 * 1024 * 1024;
/** The profile photo is a square; the card and join forms crop it again to their own photo frame. */
export const PROFILE_PHOTO_ASPECT = 1;

export type ProfilePhoto = {
  has_photo: boolean;
  /** A short-lived signed URL: never store it, never share it. */
  url: string | null;
  consent_at: string | null;
  consent_version: string;
  /** The language the consent text was shown in (decision 2099); "" for a photo stored before it was recorded. */
  consent_locale?: string;
  updated_at: string | null;
  width_px: number;
  height_px: number;
  crop: CropBox | null;
};

type Presigned = { object_key: string; content_type: string; url: string; fields?: Record<string, string>; method?: string; headers?: Record<string, string> };

/** Account-level (no space id): the photo belongs to the person, not to a makerspace. */
export const profilePhotoKey = ["member", "profile-photo"] as const;

export function useProfilePhoto(enabled = true) {
  return useQuery({
    queryKey: profilePhotoKey,
    queryFn: () => memberRequest<ProfilePhoto>("/member/profile-photo"),
    enabled, retry: false, staleTime: 60_000,
  });
}

async function sendToStorage(presigned: Presigned, file: File) {
  if (presigned.method === "PUT") {
    const upload = await uploadToStorage(presigned.url, { method: "PUT", body: file, headers: presigned.headers });
    if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
    return;
  }
  const form = new FormData();
  Object.entries(presigned.fields ?? {}).forEach(([key, value]) => form.append(key, value));
  form.append("file", file);
  const upload = await uploadToStorage(presigned.url, { method: "POST", body: form });
  if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
}

export function useUploadProfilePhoto() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, box }: { file: File; box?: CropBox }) => {
      if (file.size > PROFILE_PHOTO_MAX_BYTES) throw new Error(t`This photo is larger than 8 MB. Choose a smaller one or crop it first.`);
      const presigned = await memberRequest<Presigned>("/member/profile-photo", {
        method: "POST", body: JSON.stringify({ content_type: file.type || "application/octet-stream", size: file.size }) });
      await sendToStorage(presigned, file);
      // The PUT is what records the person's agreement, so it is only ever sent after the consent box is ticked.
      return memberRequest<ProfilePhoto>("/member/profile-photo", {
        method: "PUT", body: JSON.stringify({ object_key: presigned.object_key, consent: true, ...photoConsentRecord(), ...(box ? { crop: box } : {}) }) });
    },
    onSuccess: (saved) => client.setQueryData(profilePhotoKey, saved),
  });
}

export function useRemoveProfilePhoto() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => memberRequest<ProfilePhoto>("/member/profile-photo", { method: "DELETE" }),
    onSuccess: (saved) => client.setQueryData(profilePhotoKey, saved),
  });
}

/** Copy the profile photo onto the member's OWN card in this space. The card keeps its own copy and this space's consent. */
export function useCopyProfilePhotoToCard(makerspaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => memberRequest(`/member/makerspaces/${makerspaceId}/member-card/photo/from-profile`, {
      method: "POST", body: JSON.stringify({ consent: true, ...photoConsentRecord() }) }),
    onSuccess: () => client.invalidateQueries({ queryKey: memberCardKey(makerspaceId) }),
  });
}

/** The profile photo as a File (for prefilling a join form's photo, which uploads at submit with its own consent). */
export async function profilePhotoAsFile(): Promise<File> {
  const blob = await memberRequestBlob("/member/profile-photo/content");
  return new File([blob], "profile-photo.png", { type: blob.type || "image/png" });
}
