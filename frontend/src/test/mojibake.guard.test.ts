import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

/**
 * aud-a11y-r3 F4: UTF-8 text decoded as Windows-1252 and saved again (a curly apostrophe became three letters) reaches
 * a screen reader as nonsense and a translator as a new message.
 * r4 F4: the rule no longer lists damaged letters. Each run of two or more non-ASCII characters is mapped back to
 * the Windows-1252 bytes it would have come from; if those bytes are valid UTF-8, the run is damaged text. This finds
 * any letter or script (ß, Ü, ×, €, Devanagari), and the language files (`.po`) are read too.
 */
const CP1252: Record<number, number> = {
  0x20ac: 0x80, 0x201a: 0x82, 0x192: 0x83, 0x201e: 0x84, 0x2026: 0x85, 0x2020: 0x86, 0x2021: 0x87, 0x2c6: 0x88,
  0x2030: 0x89, 0x160: 0x8a, 0x2039: 0x8b, 0x152: 0x8c, 0x17d: 0x8e, 0x2018: 0x91, 0x2019: 0x92, 0x201c: 0x93,
  0x201d: 0x94, 0x2022: 0x95, 0x2013: 0x96, 0x2014: 0x97, 0x2dc: 0x98, 0x2122: 0x99, 0x161: 0x9a, 0x203a: 0x9b,
  0x153: 0x9c, 0x17e: 0x9e, 0x178: 0x9f,
};
const strict = new TextDecoder("utf-8", { fatal: true });

/** The Windows-1252 byte a character stands for, or null when no single byte gives it. */
function byteOf(char: string): number | null {
  const code = char.codePointAt(0)!;
  if (code >= 0x80 && code <= 0xff) return code; // Latin-1, and the five bytes Windows-1252 leaves undefined
  return CP1252[code] ?? null;
}

/** True when `line` holds a run that is UTF-8 read as Windows-1252. */
export function isDamaged(line: string): boolean {
  for (const [run] of line.matchAll(/[^\x00-\x7f]{2,}/gu)) {
    const bytes = [...run].map(byteOf);
    if (bytes.includes(null)) continue;
    try { strict.decode(new Uint8Array(bytes as number[])); return true; } catch { /* not UTF-8: real text */ }
  }
  return false;
}

const damage = (text: string) => Buffer.from(text, "utf8").toString("latin1")
  .replace(/[\x80-\x9f]/g, char => String.fromCodePoint(Number(Object.entries(CP1252).find(([, byte]) => byte === char.charCodeAt(0))?.[0] ?? char.charCodeAt(0))));

const SKIP = new Set(["node_modules", "dist", "coverage", "test-results", "playwright-report"]);
const TEXT = /\.(tsx?|mjs|css|json|md|html|po)$/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    if (SKIP.has(name)) return [];
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : TEXT.test(name) ? [path] : [];
  });
}

it("finds damaged text in any letter or script, and leaves real text alone", () => {
  for (const word of ["You\u2019re", "Stra\u00dfe", "\u00dcber", "\u00d6l", "\u00c0 la", "\u00c8re", "2 \u00d7 3", "10 \u20ac", "\u0915\u093e\u092e"]) {
    expect(isDamaged(damage(word)), word).toBe(true);
    expect(isDamaged(word), word).toBe(false);
  }
  expect(isDamaged("caf\u00e9 \u00b7 20\u00b0 \u2014 \u00bfqu\u00e9?")).toBe(false);
});

it("holds no mis-encoded text anywhere in the frontend, language files included", () => {
  const root = process.cwd();
  const damaged = ["src", "e2e", "scripts", "public"].flatMap(dir => {
    try { return files(join(root, dir)); } catch { return []; }
  }).flatMap(path => readFileSync(path, "utf8").split("\n").flatMap((line, index) =>
    isDamaged(line) ? [`${path.slice(root.length + 1)}:${index + 1}`] : []));
  expect(damaged).toEqual([]);
});
