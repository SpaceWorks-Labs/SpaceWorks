// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { expect, it } from "vitest";

/**
 * Line-web-02-r5 F3 (ARIA 1.2, axe `aria-prohibited-attr`): a `<div>`, `<span>` or `<p>` without a role is `generic`,
 * and a name on a generic element is dropped, so its `aria-label` is never read. Name a titled region with a
 * `<section>`, a cluster of controls with `role="group"`, or move the label into `sr-only` text. The lending lane owns
 * `features/kiosk` and `features/inventory`.
 */
const GENERIC_LABEL = /<(div|span|p)\b[^>]*aria-label=[^>]*/g;
const SKIPPED = /^features\/(kiosk|inventory)\//;
/** Reviewed exceptions, each with its reason. May only shrink. */
const REVIEWED: Record<string, { sites: number; why: string }> = {};

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.tsx$/.test(name) && !/\.test\.tsx$/.test(name) ? [path] : [];
  });
}

it("names no generic element with aria-label", () => {
  const root = join(process.cwd(), "src");
  const found: Record<string, number> = {};
  for (const path of walk(root)) {
    const file = relative(root, path).split(sep).join("/");
    if (SKIPPED.test(file)) continue;
    const sites = (readFileSync(path, "utf8").match(GENERIC_LABEL) ?? []).filter(tag => !/\brole=/.test(tag)).length;
    if (sites) found[file] = sites;
  }
  expect(found).toEqual(Object.fromEntries(Object.entries(REVIEWED).map(([file, row]) => [file, row.sites])));
});
