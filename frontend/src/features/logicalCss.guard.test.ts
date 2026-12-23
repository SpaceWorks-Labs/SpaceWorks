import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/** line-web-02-r3 F18 (P2-F21 right-to-left part): these stylesheets lay out with logical properties, so a
 *  right-to-left locale mirrors the hero art, spacing and the docs sidebar. A four-value margin/padding/inset whose
 *  inline sides differ is physical too. */
const FILES = ["discover/spaces/spaces.css", "docs/docs.css"];
const PHYSICAL = /(?:^|[\s;{])((?:margin|padding|border)-(?:left|right)|left|right)\s*:|text-align\s*:\s*(?:left|right)/g;
const SHORTHAND = /(?:^|[\s;{])(margin|padding|inset)\s*:\s*([^;}]+)/g;

function findings(file: string) {
  const css = readFileSync(join(__dirname, file), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const found = [...css.matchAll(PHYSICAL)].map(match => match[0].trim());
  for (const [, property, value] of css.matchAll(SHORTHAND)) {
    const parts = value.trim().split(/\s+/);
    if (parts.length === 4 && parts[1] !== parts[3]) found.push(`${property}: ${value.trim()}`);
  }
  return found;
}

describe("logical CSS", () => {
  it.each(FILES)("%s uses no physical left/right property", file => {
    expect(findings(file)).toEqual([]);
  });
});
