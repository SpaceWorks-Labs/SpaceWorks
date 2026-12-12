// Pure maths of the crop dialog (CARD-STUDIO-CANVA I2, B5). The picture is laid in the frame exactly the way the card renders an
// image layer (`imageBox`: cover fit, zoom 1-4, focal point 0-100 %), so the zoom and focal point the dialog hands back
// reproduce on the card what the dialog showed.
import type { CropAspect } from "./cropTypes";
import { clamp, imageBox, type Box } from "./studioMath";

export const FRAME_MAX = { w: 320, h: 280 };
export const ZOOM_MIN = 1;
export const ZOOM_MAX = 4;
export const BAKE_EDGE = 512;
export const KEY_STEP_PCT = 2;

export type Size = { w: number; h: number };

/** The crop window in screen pixels: the chosen aspect, or the picture's own shape when the aspect is free. */
export function frameSize(aspect: CropAspect, image: Size): Size {
  const ratio = aspect ?? (image.w > 0 && image.h > 0 ? image.w / image.h : 1);
  const w = Math.min(FRAME_MAX.w, FRAME_MAX.h * ratio);
  return { w: Math.round(w), h: Math.round(w / ratio) };
}

export const clampZoom = (zoom: number) => Math.round(clamp(zoom, ZOOM_MIN, ZOOM_MAX) * 100) / 100;

/** Where the picture sits in the frame for the current zoom and focal point. */
export function placement(frame: Size, image: Size, zoom: number, fx: number, fy: number): Box {
  const box = imageBox(frame.w, frame.h, image.w, image.h, "cover", zoom, fx, fy);
  return { ...box, x: box.x + 0, y: box.y + 0 };  // `+ 0` turns -0 into 0, so an axis with nothing to scroll reads 0 everywhere
}

/** Move the focal point by dragging the picture `dx`/`dy` screen pixels. An axis with nothing to scroll keeps its value. */
export function dragFocal(frame: Size, image: Size, zoom: number, fx: number, fy: number, dx: number, dy: number) {
  const box = placement(frame, image, zoom, fx, fy);
  const spareX = frame.w - box.w, spareY = frame.h - box.h;
  return {
    fx: spareX < -0.5 ? clamp(((box.x + dx) / spareX) * 100, 0, 100) : fx,
    fy: spareY < -0.5 ? clamp(((box.y + dy) / spareY) * 100, 0, 100) : fy,
  };
}

/** Size in pixels of the baked picture: the frame's shape at `BAKE_EDGE` on its longer side (never larger than the source). */
export function bakeSize(frame: Size, image: Size): Size {
  const longest = Math.max(frame.w, frame.h);
  const edge = Math.min(BAKE_EDGE, Math.max(image.w, image.h));
  return { w: Math.max(1, Math.round((frame.w / longest) * edge)), h: Math.max(1, Math.round((frame.h / longest) * edge)) };
}

/** Where to draw the source on the baked canvas so it shows what the frame showed. */
export function bakeBox(frame: Size, image: Size, zoom: number, fx: number, fy: number): Box & { out: Size } {
  const out = bakeSize(frame, image);
  const box = placement(frame, image, zoom, fx, fy);
  const k = out.w / frame.w;
  return { x: box.x * k, y: box.y * k, w: box.w * k, h: box.h * k, out };
}
