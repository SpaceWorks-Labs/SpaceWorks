// Replace and crop a picture layer (CARD-STUDIO-CANVA I2, I9). Replace uploads a new picture and patches ONLY `asset_id`: the
// layer's frame, fit, mask, outline, shadow and adjustments all stay, and the old picture stays in the space library (the
// deletion rules are unchanged). Crop is non-destructive: it writes the layer's own zoom and focal point.
import { t } from "@lingui/core/macro";
import { useState } from "react";

import { UploadButton } from "./BackgroundPicker";
import type { Layer } from "./cardTypes";
import { useAssetUrl } from "./CardLayerView";
import { ImageCropDialog } from "./ImageCropDialog";

export function ReplaceImage({ layer, designId, disabled, onChange, onAssetColour }: {
  layer: Layer; designId: number; disabled: boolean; onChange: (patch: Partial<Layer>) => void;
  onAssetColour?: (assetId: string, colour: string) => void;
}) {
  const [cropping, setCropping] = useState(false);
  const url = useAssetUrl(designId, layer.asset_id);
  return <div className="grid gap-2">
    <UploadButton designId={designId} kind="image" label={t`Replace image`} disabled={disabled}
      onUploaded={(asset_id, mean) => { onAssetColour?.(asset_id, mean); onChange({ asset_id }); }} />
    <button type="button" className="desk-button min-h-11" disabled={disabled || !url} onClick={() => setCropping(true)}>{t`Crop…`}</button>
    <p className="text-xs text-muted">{t`Replacing keeps the frame, shape and effects. Cropping changes only what shows inside the frame.`}</p>
    {cropping && url ? <ImageCropDialog source={url} mode="zoomFocal" aspect={layer.h_mm > 0 ? layer.w_mm / layer.h_mm : null} shape="rect"
      initial={{ zoom: layer.zoom ?? 1, focal_x_pct: layer.focal_x_pct ?? 50, focal_y_pct: layer.focal_y_pct ?? 50 }}
      onCancel={() => setCropping(false)}
      onApply={(result) => {
        setCropping(false);
        if ("zoom" in result) onChange(result);
      }} /> : null}
  </div>;
}
