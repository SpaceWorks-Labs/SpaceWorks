// Server state for the space brand kit (CARD-STUDIO-CANVA lane L4). The read is the design's own brand-kit route (it already
// carries the logo colours and the saved fonts/colours); writes go to the space route with `expected_revision`, so a 409 means
// someone else changed the kit. The logo is saved through the EXISTING `PUT /admin/makerspace/<id>/logo` route, unchanged.
import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { uploadPublicImage } from "../../features/staff/ImageUploader";
import type { CardBrandKit, CardBrandKitUpdate } from "../../generated/api";
import type { BrandKit } from "./brandKitTypes";

/** What the brand-kit route returns once lane L4's server work is in: the base kit plus the editable part. */
export type SpaceBrandKit = BrandKit & Pick<CardBrandKit, "makerspace_id" | "makerspace_name" | "logo_url" | "revision">;
export type BrandKitChange = Omit<CardBrandKitUpdate, "expected_revision">;

export const MAX_SAVED_COLOURS = 12;
export const brandKitKey = (designId: number, makerspaceId?: number) => ["card-design-brand-kit", designId, makerspaceId ?? null] as const;
/** Every cached kit (design or space read): a save or a new logo refreshes all of them. */
export const brandKitScope = ["card-design-brand-kit"] as const;

export function saveBrandKit(makerspaceId: number, expectedRevision: number, change: BrandKitChange) {
  return staffRequest<SpaceBrandKit>(`/admin/makerspaces/${makerspaceId}/card-brand-kit`, {
    method: "PUT", body: JSON.stringify({ expected_revision: expectedRevision, ...change }),
  });
}

/** Save fonts or colours; the cached kit (and every swatch row built from it) refreshes on success. */
export function useSaveBrandKit(_designId: number, kit: SpaceBrandKit | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: BrandKitChange) => {
      if (!kit) throw new Error(t`The brand kit has not loaded yet.`);
      return saveBrandKit(kit.makerspace_id, kit.revision, change);
    },
    onSettled: () => client.invalidateQueries({ queryKey: brandKitScope }),
  });
}

export const logoEndpoint = (makerspaceId: number) => `/admin/makerspace/${makerspaceId}/logo`;

/** Send a PNG (a cropped upload or the logo maker's drawing) through the existing logo route: presign, store, attach. */
export function uploadSpaceLogo(makerspaceId: number, blob: Blob) {
  return uploadPublicImage(logoEndpoint(makerspaceId), new File([blob], "logo.png", { type: "image/png" }));
}

export function useSaveLogo(_designId: number, makerspaceId: number | undefined) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (blob: Blob) => {
      if (!makerspaceId) throw new Error(t`The space is not known yet.`);
      return uploadSpaceLogo(makerspaceId, blob);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: brandKitScope }),
  });
}
