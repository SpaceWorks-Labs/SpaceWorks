// Logo upload with crop (CARD-STUDIO-CANVA B5): pick a file, frame it in the crop dialog (square by default, circle preview
// optional), and the framed region is baked to a PNG and sent through the existing space-logo route.
import { t } from "@lingui/core/macro";
import { useState } from "react";

import { useSaveLogo } from "./brandApi";
import { ImageCropDialog } from "./ImageCropDialog";
import { CROP_ASPECTS } from "./cropTypes";
import { LiveStatus } from "../ui/LiveStatus";

const ACCEPT = "image/png,image/jpeg,image/webp";

export function LogoUpload({ designId, makerspaceId, disabled }: { designId: number; makerspaceId: number | undefined; disabled?: boolean }) {
  const [file, setFile] = useState<File | null>(null);
  const [round, setRound] = useState(false);
  const save = useSaveLogo(designId, makerspaceId);
  return <div className="grid gap-2">
    <label className={`desk-button min-h-11 cursor-pointer text-center has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-focus ${disabled || save.isPending ? "pointer-events-none !border-line !bg-surface !text-muted" : ""}`}>
      {save.isPending ? t`Uploading…` : t`Upload a logo`}
      <input type="file" accept={ACCEPT} className="sr-only" disabled={disabled || save.isPending} onChange={(event) => {
        const picked = event.target.files?.[0] ?? null;
        event.target.value = "";
        if (picked) { save.reset(); setFile(picked); }
      }} />
    </label>
    {save.isError ? <p role="alert" className="text-xs text-danger">{save.error instanceof Error ? save.error.message : t`The logo could not be uploaded.`}</p> : null}
    {save.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Logo saved.`}</LiveStatus> : null}
    {file ?
      <ImageCropDialog source={file} mode="bake" aspect={CROP_ASPECTS[0].aspect} shape={round ? "circle" : "rect"}
        onCirclePreviewChange={setRound} onCancel={() => setFile(null)}
        onApply={(result) => {
          if (!("blob" in result)) return;
          setFile(null);
          save.mutate(result.blob);
        }} /> : null}
  </div>;
}
