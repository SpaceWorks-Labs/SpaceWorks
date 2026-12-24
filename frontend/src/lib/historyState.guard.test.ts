import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

const SRC = join(__dirname, "..");
function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!["node_modules", "generated", "test"].includes(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}

/** The router keeps its place in the browser history inside `history.state`. A page that replaces it with nothing makes
 *  the router lose count, and it can then no longer undo a Back press to ask about unsaved work (screens-01b L1). */
it("no page wipes the router's history state", () => {
  const offenders = sources(SRC).filter(file => /history\.(?:replace|push)State\(\s*(?:null|undefined|\{\s*\})\s*,/.test(readFileSync(file, "utf8")))
    .map(file => relative(SRC, file).split("\\").join("/"));
  expect(offenders).toEqual([]);
});
