import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

/** line-web-02-r3 F7: `lib/` is below the features, so a non-test file in it never imports from `src/features/`.
 *  These predate the rule and are listed for the coordinator; the list may only shrink. */
const PREDATING = ["api/sessionTokens.ts", "charges.ts", "telemetry/legacy.ts", "telemetry/providers.ts", "telemetry/runtime.ts"];

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) sources(full, out);
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}

it("no lib file imports a feature module", () => {
  const offenders = sources(__dirname).filter(file => /from\s+["'](?:\.\.\/)+features\//.test(readFileSync(file, "utf8")))
    .map(file => relative(__dirname, file).split("\\").join("/")).sort();
  expect(offenders).toEqual([...PREDATING].sort());
  expect(offenders).not.toContain("urlSafety.ts");
});
