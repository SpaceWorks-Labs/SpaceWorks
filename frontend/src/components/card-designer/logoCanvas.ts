// The logo maker's drawing (CARD-STUDIO-CANVA B4): initials on a shape, with an optional icon. One shape description (an SVG
// path) feeds both the on-screen SVG preview and the canvas that bakes the PNG, so what you see is what is saved. The logo
// route accepts raster images only, so the saved file is always a 512 px transparent PNG.
import { t } from "@lingui/core/macro";
import { iconPaths } from "./IconLayerView";
import { luminance, rgb } from "./contrast";
import { nearestWeight, loadStudioFont } from "./studioFonts";
import { polygonPoints } from "./studioMath";

export type LogoShape = "circle" | "rounded" | "hexagon" | "star";
export type LogoSpec = { initials: string; shape: LogoShape; background: string; foreground: string; font: string; icon?: string };

export const LOGO_SIZE = 512;
export const MAX_INITIALS = 3;
export const LOGO_SHAPES: LogoShape[] = ["circle", "rounded", "hexagon", "star"];

/** Up to three capitals from a name: first letters of the first words ("Maker Hub Kochi" -> "MHK"), else its first letters. */
export function initialsOf(name: string, max = MAX_INITIALS): string {
  const words = name.trim().split(/[\s\-_.]+/).filter(Boolean);
  const letters = words.length > 1 ? words.map((word) => Array.from(word)[0]) : Array.from(words[0] ?? "").slice(0, max);
  return letters.slice(0, max).join("").toUpperCase();
}

const round = (value: number) => Math.round(value * 100) / 100;

/** The shape's outline as one SVG path in a size x size box. */
export function shapePath(shape: LogoShape, size: number): string {
  if (shape === "circle") {
    const r = size / 2;
    return `M ${r} 0 A ${r} ${r} 0 1 1 ${r} ${size} A ${r} ${r} 0 1 1 ${r} 0 Z`;
  }
  if (shape === "rounded") {
    const r = round(size * 0.22), far = size - r;
    return `M ${r} 0 H ${far} A ${r} ${r} 0 0 1 ${size} ${r} V ${far} A ${r} ${r} 0 0 1 ${far} ${size} H ${r} A ${r} ${r} 0 0 1 0 ${far} V ${r} A ${r} ${r} 0 0 1 ${r} 0 Z`;
  }
  return `M ${polygonPoints(shape, size, size).map(([x, y]) => `${round(x)} ${round(y)}`).join(" L ")} Z`;
}

/** Where the artwork sits, as fractions of the box: the icon (when set) above the initials, or the initials alone. */
export function layout(spec: Pick<LogoSpec, "initials" | "icon">) {
  const long = Array.from(spec.initials).length > 2;
  if (spec.icon) return { icon: { x: 0.31, y: 0.16, size: 0.38 }, text: { y: 0.7, size: long ? 0.2 : 0.24 } };
  return { icon: null, text: { y: 0.52, size: long ? 0.34 : 0.44 } };
}

/** WCAG contrast of the lettering on the shape; below 4.5 the maker warns (the saved logo itself is never blocked). */
export function pairRatio(foreground: string, background: string) {
  const [hi, lo] = [luminance(rgb(foreground)), luminance(rgb(background))].sort((a, b) => b - a);
  return (hi + 0.05) / (lo + 0.05);
}

export const fontFace = (family: string) => `SW Card ${family}`;
export const logoWeight = (family: string) => nearestWeight(family, 700);

type Canvas = { width: number; height: number; getContext: (kind: "2d") => CanvasRenderingContext2D | null;
  toBlob: (callback: (blob: Blob | null) => void, type?: string) => void };

async function ensureFont(family: string) {
  await loadStudioFont(family);
  const fonts = typeof document !== "undefined" ? (document as Document & { fonts?: FontFaceSet }).fonts : undefined;
  if (fonts) await fonts.load(`${logoWeight(family)} 64px "${fontFace(family)}"`, "ABC");
}

/** Bake the logo to a transparent PNG. Waits for the font first, or the canvas would draw in a fallback face. */
export async function renderLogoPng(spec: LogoSpec, size = LOGO_SIZE, makeCanvas: () => Canvas = () => document.createElement("canvas")): Promise<Blob> {
  try { await ensureFont(spec.font); } catch { /* a font that cannot load falls back to the browser's sans face */ }
  const canvas = makeCanvas();
  canvas.width = size; canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) throw new Error(t`This browser cannot draw the logo.`);
  context.clearRect(0, 0, size, size);
  context.fillStyle = spec.background;
  context.fill(new Path2D(shapePath(spec.shape, size)));
  const place = layout(spec);
  if (place.icon && spec.icon) {
    context.save();
    context.translate(place.icon.x * size, place.icon.y * size);
    context.scale((place.icon.size * size) / 24, (place.icon.size * size) / 24);
    context.fillStyle = spec.foreground;
    iconPaths(spec.icon).forEach((d) => context.fill(new Path2D(d), "evenodd"));
    context.restore();
  }
  context.fillStyle = spec.foreground;
  context.textAlign = "center"; context.textBaseline = "middle";
  context.font = `${logoWeight(spec.font)} ${Math.round(place.text.size * size)}px "${fontFace(spec.font)}", sans-serif`;
  context.fillText(spec.initials, size / 2, place.text.y * size);
  return new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error(t`The logo could not be saved as a picture.`))), "image/png"));
}
