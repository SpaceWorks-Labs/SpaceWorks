// Card fonts for the canvas, loaded from THIS app (never from Google): the bytes come
// through the authenticated design route and are registered with the FontFace API.
import type { FontSubset, FontSubsetManifest } from "../../generated/api";
import { staffRequestBlob } from "../../lib/api";
import { loadStudioFont, studioFont } from "./studioFonts";

const loaded = new Map<string, Promise<boolean>>();
export const CARD_FONT_LOADED = "spaceworks-card-font-loaded";
type CodeRange = [number, number];
type Subset = Omit<FontSubset, "ranges"> & { ranges: CodeRange[] };
type FontManifest = Record<keyof FontSubsetManifest, Subset[]>;
type FontResource = (familySlug: string, weight: number, query?: URLSearchParams) => Promise<Blob>;
let manifest: Promise<FontManifest> | undefined;
const coverage = new Map<string, Promise<CodeRange[]>>();
const cjk = /[\u1100-\u11ff\u2e80-\ua4cf\ua960-\ua97f\uac00-\ud7ff\uf900-\ufaff\ufe10-\ufe6f\uff00-\uffef\u{16fe0}-\u{18dff}\u{1aff0}-\u{1b2ff}\u{1f200}-\u{1f2ff}\u{20000}-\u{323af}]/u;

/** Decision 220(c): designs stored before the release name Outfit "Gilroy"; it loads as Outfit. */
export function canonicalFamily(family: string) {
  return family === "Gilroy" ? "Outfit" : family;
}

export function cssFamily(family: string) {
  return `"SW Card ${canonicalFamily(family)}"`;
}

export function cardFontStack(family: string, weight: number) {
  return `${cssFamily(family)}, "SW Card CJK ${weight >= 600 ? "bold" : "regular"}", "${canonicalFamily(family)}", sans-serif`;
}

export function fontSlug(family: string) {
  return family.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

export function loadCardFont(designId: number, family: string, weight: number) {
  return loadPreviewFont(family, weight, previewFontResource(designId));
}

export function previewFontResource(designId: number, eventId?: number): FontResource | undefined {
  if (eventId) return (font, weight, options) => {
    const query = new URLSearchParams(options);
    query.set("font", font);
    query.set("weight", String(weight));
    return staffRequestBlob(`/admin/events/${eventId}/certificate-template/?${query}`);
  };
  if (designId > 0) return (font, weight, query) =>
    staffRequestBlob(`/admin/card-designs/${designId}/fonts/${font}/${weight}${query ? `?${query}` : ""}`);
}

export function loadPreviewFont(family: string, weight: number, resource?: FontResource) {
  const canonical = canonicalFamily(family);
  if (studioFont(canonical)) return loadStudioFont(canonical);
  return resource ? loadCardFontWith(canonical, weight, (slug) => resource(slug, weight)) : Promise.resolve(false);
}

function covered(code: number, ranges: CodeRange[]) {
  return ranges.some(([first, last]) => first <= code && code <= last);
}

export function neededSubsets(text: string, primary: CodeRange[], subsets: Subset[]) {
  const missing = [...new Set(text)].filter((character) => cjk.test(character))
    .map((character) => character.codePointAt(0)!).filter((code) => !covered(code, primary));
  return subsets.filter((subset) => missing.some((code) => covered(code, subset.ranges)));
}

export async function loadCardFallback(text: string, stored: string, weight: number, resource?: FontResource) {
  if (!resource || typeof FontFace === "undefined" || typeof document === "undefined" || !document.fonts || !cjk.test(text)) return;
  const family = canonicalFamily(stored);
  const key = `${family}:${weight}`;
  if (!coverage.has(key)) {
    coverage.set(key, resource(fontSlug(family), weight, new URLSearchParams({ coverage: "true" }))
      .then(async (blob) => (JSON.parse(await blob.text()) as { ranges: CodeRange[] }).ranges)
      .catch((error: unknown) => { coverage.delete(key); throw error; }));
  }
  try {
    const primary = await coverage.get(key)!;
    if (![...text].some((character) => cjk.test(character) && !covered(character.codePointAt(0)!, primary))) return;
    manifest ??= resource("canvas-fallback", 0).then(async (blob) => JSON.parse(await blob.text()) as FontManifest)
      .catch((error: unknown) => { manifest = undefined; throw error; });
    const label = weight >= 600 ? "bold" : "regular";
    const subsets = neededSubsets(text, primary, (await manifest)[label]);
    await Promise.all(subsets.map(({ id, ranges }) => {
      const unicodeRange = ranges.map(([first, last]) => `U+${first.toString(16)}-${last.toString(16)}`).join(",");
      return registerFont(`fallback:${id}`, `SW Card CJK ${label}`, { weight: "100 900", unicodeRange },
        () => resource("canvas-fallback", 0, new URLSearchParams({ subset: id })));
    }));
  } catch {
    // Keep the browser's system fallback available when a font request fails.
  }
}

/** The same registration with another source of the bytes (a holder's own card uses the member route). */
export function loadCardFontWith(stored: string, weight: number, fetchFont: (slug: string) => Promise<Blob>) {
  const family = canonicalFamily(stored);
  return registerFont(`${family}:${weight}`, `SW Card ${family}`, { weight: String(weight) }, () => fetchFont(fontSlug(family)));
}

function registerFont(key: string, family: string, descriptors: FontFaceDescriptors, fetchFont: () => Promise<Blob>) {
  if (typeof FontFace === "undefined" || typeof document === "undefined" || !document.fonts) return Promise.resolve(false);
  if (!loaded.has(key)) {
    loaded.set(key, fetchFont()
      .then((blob) => blob.arrayBuffer())
      .then(async (buffer) => {
        const face = new FontFace(family, buffer, descriptors);
        await face.load();
        document.fonts.add(face);
        document.fonts.dispatchEvent(new Event(CARD_FONT_LOADED));
        return true;
      })
      .catch(() => {
        loaded.delete(key);
        return false;
      }));
  }
  return loaded.get(key)!;
}
