// Eyedropper (K1). `pickColour` uses the browser's native EyeDropper when it exists (Chromium). Otherwise the studio samples
// the server's exact-proof PNG (see EyedropperButton): `sampleImage` reads one pixel of a decoded image, and `moveCrosshair`
// is the keyboard path (arrow keys step the crosshair, Shift steps by ten pixels).
import { HEX } from "./documentColours";

type NativeEyeDropper = { open: (options?: { signal?: AbortSignal }) => Promise<{ sRGBHex: string }> };
type EyeDropperWindow = Window & { EyeDropper?: new () => NativeEyeDropper };

export const hasNativeEyeDropper = () => typeof window !== "undefined" && typeof (window as EyeDropperWindow).EyeDropper === "function";

const toHex = (r: number, g: number, b: number) => `#${[r, g, b].map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase()}`;

/** The colour the person clicks anywhere on screen, as #RRGGBB; null when they cancel, or the browser has no EyeDropper. */
export async function pickColour(signal?: AbortSignal): Promise<string | null> {
  const Native = (window as EyeDropperWindow).EyeDropper;
  if (!Native) return null;
  try {
    const { sRGBHex } = await new Native().open({ signal });
    const hex = sRGBHex.toUpperCase();
    return HEX.test(hex) ? hex : null;
  } catch {
    return null; // Escape or an aborted pick
  }
}

/** The opaque colour of pixel (x, y) of a canvas context; null for a transparent pixel or one outside the image. */
export function sampleImage(context: Pick<CanvasRenderingContext2D, "getImageData">, x: number, y: number): string | null {
  const [r, g, b, a] = context.getImageData(Math.floor(x), Math.floor(y), 1, 1).data;
  return a === 0 ? null : toHex(r, g, b);
}

export function moveCrosshair(point: { x: number; y: number }, key: string, shift: boolean, width: number, height: number) {
  const step = shift ? 10 : 1;
  const dx = key === "ArrowLeft" ? -step : key === "ArrowRight" ? step : 0;
  const dy = key === "ArrowUp" ? -step : key === "ArrowDown" ? step : 0;
  return { x: Math.min(width - 1, Math.max(0, point.x + dx)), y: Math.min(height - 1, Math.max(0, point.y + dy)) };
}
