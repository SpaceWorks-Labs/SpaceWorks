// Image and photo layers of the studio: framing (zoom and focal point), masks, sticker outline, shadow.
// Static drawing; the canvas adds interaction. (Split from layerViewsMedia; lane L3 owns this file.)
import { t } from "@lingui/core/macro";
import { ImageOff } from "lucide-react";
import { useId, type ReactNode } from "react";

import type { Layer } from "./cardTypes";
import { usePhotoFilter } from "./layerExtras";
import { pickPhoto, SAMPLE_PHOTO, type PhotoState } from "./photoVariant";
import { adjustFilter } from "./imageAdjust";
import { imageFrameStyle, maskCss } from "./studioMath";
import { OutlineFilter, shadowStyle } from "./studioSvg";

/** A head-and-shoulders silhouette used as the designer's sample cut-out. */
export function SampleCutout({ colour }: { colour: string }) {
  return <svg viewBox="0 0 100 125" className="h-full w-full" aria-hidden="true" preserveAspectRatio="xMidYMax meet">
    <ellipse cx="50" cy="40" rx="21" ry="25" fill={colour} />
    <path d="M6 125 C8 92 28 76 50 76 C72 76 92 92 94 125 Z" fill={colour} />
  </svg>;
}

/** The layer's brightness / contrast / saturation / blur, applied to the framed image BEFORE the mask (the server order). */
function Adjusted({ layer, px, children }: { layer: Layer; px: number; children: ReactNode }) {
  const filter = adjustFilter(layer.adjust, px);
  return filter ? <div className="h-full w-full overflow-hidden" style={{ filter }}>{children}</div> : <>{children}</>;
}

type PhotoProps = { layer: Layer; px: number; values: Record<string, string>; mono: boolean; photo: string | null;
  /** The person on the card: their cut-out and choice, or a sample person (silhouette). */ state?: PhotoState };

export function PhotoLayerView({ layer, px, values, mono, photo, state = SAMPLE_PHOTO }: PhotoProps) {
  const { filter, defs } = usePhotoFilter(layer, mono);
  const id = `o${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  // A cut-out is drawn unmasked (its alpha is the shape); with none ready the original is used, masked (server rule).
  const pick = pickPhoto(layer.variant, state);
  const useCutout = pick !== "original";
  const mask = useCutout ? {} : maskCss(layer.shape === "circle" || layer.shape === "arch" ? layer.shape
    : layer.shape === "square" ? undefined : "rounded", layer.w_mm, layer.h_mm, px, layer.radius_mm);
  const frame = imageFrameStyle("cover", layer.zoom, layer.focal_x_pct, layer.focal_y_pct);
  const flip = `${layer.flip_x ? "scaleX(-1) " : ""}${layer.flip_y ? "scaleY(-1)" : ""}`.trim();
  const transform = `${frame.transform ?? ""} ${flip}`.trim() || undefined;
  const initials = (values.name ?? "").split(/\s+/).slice(0, 2).map((word) => word[0] ?? "").join("").toUpperCase();
  let body;
  if (pick === "cutout") {
    // Same framing as the server: cover, zoom and focal point inside the box, then the flips.
    body = <div className="h-full w-full overflow-hidden"><Adjusted layer={layer} px={px}>
      <img src={state.cutout!} alt={layer.alt ?? ""} style={{ ...frame, transform, filter }} /></Adjusted></div>;
  } else if (pick === "silhouette") {
    body = <SampleCutout colour={mono ? "#9A9A9A" : "#2F8F83"} />;
  } else if (photo) {
    body = <div className="h-full w-full overflow-hidden" style={mask}><Adjusted layer={layer} px={px}>
      <img src={photo} alt={layer.alt ?? ""} style={{ ...frame, transform, filter }} /></Adjusted></div>;
  } else {
    body = <div className="grid h-full w-full place-items-center font-bold" style={{ ...mask, fontSize: layer.h_mm * px * 0.36,
      background: mono ? "#E6E6E6" : "#D7E9E5", color: mono ? "#000000" : "#142C2A" }}>{initials}</div>;
  }
  return <div className="h-full w-full" style={{ filter: shadowStyle(layer.shadow, px) }}>
    {defs}
    {layer.outline ? <OutlineFilter id={id} outline={layer.outline} px={px} /> : null}
    <div className="h-full w-full" style={{ filter: layer.outline ? `url(#${id})` : undefined }}>{body}</div>
  </div>;
}

export function ImageLayerView({ layer, px, url, mono, failed }: {
  layer: Layer; px: number; url: string | null; mono: boolean; failed?: boolean;
}) {
  const id = `o${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const { filter: tone, defs } = usePhotoFilter(layer, false);  // an image layer takes the grey / duotone filter too
  const frame = imageFrameStyle(layer.fit ?? "contain", layer.zoom, layer.focal_x_pct, layer.focal_y_pct);
  const flip = `${layer.flip_x ? "scaleX(-1) " : ""}${layer.flip_y ? "scaleY(-1)" : ""}`.trim();
  const transform = `${frame.transform ?? ""} ${flip}`.trim() || undefined;
  if (failed) return <div role="img" aria-label={t`Image could not be loaded`}
    className="grid h-full w-full place-items-center overflow-hidden border border-dashed border-danger-line bg-surface text-danger">
    <ImageOff aria-hidden="true" className="h-1/2 w-1/2" />
  </div>;
  if (!url) return <div className="h-full w-full bg-surface" />;
  return <div className="h-full w-full" style={{ filter: shadowStyle(layer.shadow, px) }}>
    {defs}
    {layer.outline ? <OutlineFilter id={id} outline={layer.outline} px={px} /> : null}
    <div className="h-full w-full" style={{ filter: layer.outline ? `url(#${id})` : undefined }}>
      <div className="h-full w-full overflow-hidden" style={maskCss(layer.mask, layer.w_mm, layer.h_mm, px, layer.radius_mm)}>
        <Adjusted layer={layer} px={px}>
          <img src={url} alt={layer.alt ?? ""} style={{ ...frame, transform, filter: mono ? "grayscale(1)" : tone }} />
        </Adjusted>
      </div>
    </div>
  </div>;
}
