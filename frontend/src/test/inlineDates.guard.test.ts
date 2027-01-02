// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/**
 * screens-06-r2 F7: a relative date after a word needs its sentence form, or people read "Due In 2 days" and
 * "Läuft ab In 2 Tagen". CSS `lowercase` is no way out: it breaks German nouns.
 */
const FOLLOWS_A_WORD = [
  /<Trans>[^<]*\w:? <RelativeTime(?![^>]*\binline\b)/g,
  /\w:? ?`\}\s*(?:<span[^>]*>)?<RelativeTime(?![^>]*\binline\b)/g,
  // A date kept in a variable goes into a `<Trans>` sentence below it.
  /const \w+ = (?:[\w.]+ \? )?<RelativeTime(?![^>]*\binline\b)/g,
  /className="[^"]*\blowercase\b[^"]*"[^>]*><RelativeTime/g,
];

const SRC = join(process.cwd(), "src");
function screens(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return screens(path);
    return entry.name.endsWith(".tsx") && !entry.name.includes(".test.") ? [path] : [];
  });
}

it("a relative date after a word uses its sentence form", () => {
  const found = screens(SRC).flatMap((file) => {
    const code = readFileSync(file, "utf8");
    return FOLLOWS_A_WORD.flatMap((pattern) => [...code.matchAll(pattern)]
      .map((hit) => `${relative(SRC, file).replaceAll("\\", "/")}: ${hit[0].slice(-70)}`));
  });
  expect(found, "write <Trans>Due <RelativeTime date={…} inline /></Trans>").toEqual([]);
});
