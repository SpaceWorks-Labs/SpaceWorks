// The ImageCropDialog contract (CARD-STUDIO-CANVA interface note 4). Lane L4 implements the dialog; other lanes only depend on
// these types. `zoomFocal` is non-destructive (it writes the layer's own zoom and focal point); `bake` returns a new PNG
// (a logo upload). The dialog never reads or writes the document itself.

import { t } from "@lingui/core/macro";
/** What `zoomFocal` hands back: the keys of an image, photo or background image. zoom 1-4, focal point 0-100 %. */
export type CropFocal = { zoom: number; focal_x_pct: number; focal_y_pct: number };
/** What `bake` hands back: the cropped picture as a PNG. */
export type CropBlob = { blob: Blob };
export type CropMode = "zoomFocal" | "bake";
/** Frame aspect (width / height); null = free. The presets are 1:1, 4:5, 3:4 and free. */
export type CropAspect = number | null;
export const CROP_ASPECTS: { label: string; aspect: CropAspect }[] = [
  { label: "1:1", aspect: 1 }, { label: "4:5", aspect: 4 / 5 }, { label: "3:4", aspect: 3 / 4 }, { get label() { return t`Free`; }, aspect: null },
];

export type ImageCropDialogProps = {
  /** A picked file, or the URL of an existing asset. */
  source: File | string;
  mode: CropMode;
  aspect: CropAspect;
  initial?: CropFocal;
  /** "circle" only changes the preview mask (a circular logo); the stored result is still rectangular. */
  shape: "rect" | "circle";
  onCirclePreviewChange?: (circle: boolean) => void;
  onApply: (result: CropFocal | CropBlob) => void;
  onCancel: () => void;
};
