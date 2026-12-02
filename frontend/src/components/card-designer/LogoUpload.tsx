// Logo upload with crop (CARD-STUDIO-CANVA B5): pick a file, frame it in the crop dialog (square by default, circle preview
// optional), and the framed region is baked to a PNG and sent through the existing space-logo route.
import { t } from "@lingui/core/macro";
import { useState } from "react";

import { useSaveLogo } from "./brandApi";
import { ImageCropDialog } from "./ImageCropDialog";
import { CROP_ASPECTS } from "./cropTypes";

const ACCEPT = "image/png,image/jpeg,image/webp";

export function LogoUpload({ designId, makerspaceId, disabled }: { designId: number; makerspaceId: number | undefined; disabled?: boolean }) {
  const [file, setFile] = useState<File | null>(null);
  const [round, setRound] = useState(false);
  const save = useSaveLogo(designId, makerspaceId);
  return <div className="grid gap-2">
    <label className={`desk-button min-h-11 cursor-pointer text-center ${disabled || save.isPending ? "pointer-events-none opacity-60" : ""}`}>
      {save.isPending ? t`Uploading…` : t`Upload a logo`}
      <input type="file" accept={ACCEPT} className="sr-only" disabled={disabled || save.isPending} onChange={(event) => {
        const picked = event.target.files?.[0] ?? null;
        event.target.value = "";
        if (picked) { save.reset(); setFile(picked); }
      }} />
    </label>
    {save.isError ? <p role="alert" className="text-xs text-danger">{save.error instanceof Error ? save.error.message : t`The logo could not be uploaded.`}</p> : null}
    {save.isSuccess ? <p role="status" className="text-sm text-muted">{t`Logo saved.`}</p> : null}
    {file ? <>
      <ImageCropDialog source={file} mode="bake" aspect={CROP_ASPECTS[0].aspect} shape={round ? "circle" : "rect"}
        onCancel={() => setFile(null)}
        onApply={(result) => {
          if (!("blob" in result)) return;
          setFile(null);
          save.mutate(result.blob);
        }} />
      <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={round} onChange={(event) => setRound(event.target.checked)} />{t`Preview as a circle`}</label>
    </> : null}
  </div>;
}
