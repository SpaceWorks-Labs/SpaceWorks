// Image adjustments (`adjust`: brightness, contrast, saturation, blur): the TypeScript twin of
// apps/card_designs/rendering_adjust.py. The preview applies a CSS `filter` string in CSS order
// (`brightness() contrast() saturate() blur()`); the server applies the same functions as explicit arithmetic, so the browser
// preview and the PDF / PNG agree to within +-2/255 per channel (fixtures/image_adjust.json holds the cases and the tolerance).
// `adjustPixel` is the explicit-matrix twin of the server step, used by tests and by anything that must predict a pixel.
import type { ImageAdjust } from "./cardTypes";

export const ADJUST_DEFAULTS = { brightness_pct: 100, contrast_pct: 100, saturation_pct: 100, blur_mm: 0 } as const;
export const ADJUST_MAX = { brightness_pct: 200, contrast_pct: 200, saturation_pct: 200, blur_mm: 4 } as const;
export type AdjustKey = keyof typeof ADJUST_DEFAULTS;

/** True when `adjust` changes anything (an empty object or all defaults is the identity). */
export const hasAdjust = (adjust: ImageAdjust | null | undefined) =>
  Boolean(adjust) && (Object.keys(ADJUST_DEFAULTS) as AdjustKey[]).some((key) => (adjust![key] ?? ADJUST_DEFAULTS[key]) !== ADJUST_DEFAULTS[key]);

/** A sparse `adjust` with `key` set; a value at its default drops the key, and an empty result is null (the server omits it). */
export function withAdjust(adjust: ImageAdjust | null | undefined, key: AdjustKey, value: number): ImageAdjust | null {
  const next: ImageAdjust = { ...(adjust ?? {}) };
  if (value === ADJUST_DEFAULTS[key]) delete next[key]; else next[key] = value;
  return Object.keys(next).length ? next : null;
}

const trim = (value: number, places = 3) => String(Math.round(value * 10 ** places) / 10 ** places);

/** The CSS filter the preview applies: `px` is CSS pixels per millimetre. Undefined when nothing changes. */
export function adjustFilter(adjust: ImageAdjust | null | undefined, px: number): string | undefined {
  if (!adjust) return undefined;
  const parts: string[] = [];
  for (const [key, name] of [["brightness_pct", "brightness"], ["contrast_pct", "contrast"], ["saturation_pct", "saturate"]] as const) {
    const value = adjust[key] ?? 100;
    if (value !== 100) parts.push(`${name}(${trim(value / 100, 6)})`);
  }
  if (adjust.blur_mm) parts.push(`blur(${trim(adjust.blur_mm * px)}px)`);
  return parts.length ? parts.join(" ") : undefined;
}

const clamp = (value: number) => Math.min(1, Math.max(0, value));

/** One straight RGB pixel (0-255) through brightness, contrast and the CSS saturate matrix (blur is spatial, not here). */
export function adjustPixel(rgb: [number, number, number], adjust: ImageAdjust): [number, number, number] {
  const b = (adjust.brightness_pct ?? 100) / 100, c = (adjust.contrast_pct ?? 100) / 100, s = (adjust.saturation_pct ?? 100) / 100;
  const [r, g, bl] = rgb.map((value) => clamp(c * (clamp((value / 255) * b) - 0.5) + 0.5));
  const out = [
    (0.213 + 0.787 * s) * r + (0.715 - 0.715 * s) * g + (0.072 - 0.072 * s) * bl,
    (0.213 - 0.213 * s) * r + (0.715 + 0.285 * s) * g + (0.072 - 0.072 * s) * bl,
    (0.213 - 0.213 * s) * r + (0.715 - 0.715 * s) * g + (0.072 + 0.928 * s) * bl,
  ];
  return out.map((value) => Math.round(clamp(value) * 255)) as [number, number, number];
}
