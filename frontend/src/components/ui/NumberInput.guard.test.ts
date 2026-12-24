import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.tsx$/.test(name) && !/\.test\.tsx$/.test(name) && !/\.stories\./.test(name)) out.push(path);
  }
  return out;
}

// `valueAsNumber` is NaN for an empty box, and a fallback of 1 or more is not 0, so neither is flagged.
const READS_NUMBER = /Number\(\w+\.(?:target|currentTarget)\.value\)/;
const HANDLES_BLANK = /===\s*(?:""|'')|\.value\s*\?|\.value\.trim\(\)|\|\|\s*[1-9]/;
const BLANK_IS_ZERO = /\|\|\s*0\b/;

/** Every raw number box whose change handler would turn an emptied box into 0 (decision 2273, line-web-04b r2 F2). */
export function blankIsZeroBoxes(source: string): number[] {
  const lines: number[] = [];
  for (const match of source.matchAll(/type="number"/g)) {
    const start = source.lastIndexOf("<input", match.index);
    const end = source.indexOf("/>", match.index);
    if (start < 0 || end < 0) continue;
    const handler = (source.slice(start, end).split("onChange=")[1] ?? "").split(/\s on[A-Z]\w*=/)[0];
    if ((READS_NUMBER.test(handler) && !HANDLES_BLANK.test(handler)) || BLANK_IS_ZERO.test(handler))
      lines.push(source.slice(0, match.index).split("\n").length);
  }
  return lines;
}

it("the guard spots a box that turns an emptied value into 0, and passes one that refuses it", () => {
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(Number(e.target.value))} />`)).toEqual([1]);
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(Math.max(0, Number(e.target.value) || 0))} />`)).toEqual([1]);
  expect(blankIsZeroBoxes(`<input type="number" value={n} onChange={e => set(e.target.value === "" ? null : Number(e.target.value))} />`)).toEqual([]);
  expect(blankIsZeroBoxes(`<NumberInput value={n} onChange={set} />`)).toEqual([]);
});

it("no number box in the product saves an emptied value as 0 (decision 2273)", () => {
  const root = join(process.cwd(), "src");
  const offenders = walk(root).flatMap(path => blankIsZeroBoxes(readFileSync(path, "utf8")).map(line => `${relative(root, path)}:${line}`));
  expect(offenders).toEqual([]);
}, 30_000);
