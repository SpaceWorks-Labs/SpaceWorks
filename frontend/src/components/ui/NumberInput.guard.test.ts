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

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Every raw number box that keeps its text and converts it only on saving (`Number()`, `parseInt`, `parseFloat`,
 * `|| 0`) with no empty check anywhere in the file, so an emptied box would be saved as 0 (line-web-04b r3 F1).
 * A box marked `required` is refused by the browser and passes. */
export function textBlankIsZeroBoxes(source: string): number[] {
  const lines: number[] = [];
  for (const match of source.matchAll(/type="number"/g)) {
    const start = source.lastIndexOf("<input", match.index);
    const end = source.indexOf("/>", match.index);
    if (start < 0 || end < 0) continue;
    const tag = source.slice(start, end);
    const bound = /value=\{([^}]*)\}/.exec(tag)?.[1].trim();
    if (!bound || /\brequired\b/.test(tag)) continue;
    const x = escape(bound);
    if (!new RegExp(`(?:Number|parseInt|parseFloat)\\(\\s*${x}\\s*(?:\\|\\||[,)])|${x}\\s*\\|\\|\\s*0\\b`).test(source)) continue;
    const zero = new RegExp(`${x}\\)?\\s*\\|\\|\\s*0\\b`).test(source);
    const checked = new RegExp([`${x}(?:\\.trim\\(\\))?\\s*[!=]==?\\s*(?:""|'')`, `${x}\\.trim\\(\\)`, `!${x}(?![\\w.])`, `${x}\\s*(?:\\?|&&)`,
      `parseIntegerDraft\\(\\s*${x}`, `Number\\(${x}\\)\\s*&&`, `Number\\(${x}\\)\\s*\\|\\|\\s*[1-9]`].join("|")).test(source);
    if (zero || !checked) lines.push(source.slice(0, match.index).split("\n").length);
  }
  return lines;
}

/** Reviewed by hand: each converts on saving but refuses a blank through a range check the pattern cannot see. */
const REVIEWED_TEXT_BOXES: Record<string, string> = {
  "features/spaceDisplay/DisplayConfigFields.tsx": "within(...) needs 10-600 and 5-120, so a blank (0) is refused",
  "features/staff/QuantityStepper.tsx": "String(value).trim() === \"\" gives NaN; the caller validates",
  "features/staff/eventCredentials/designer/PageAndSample.tsx": "valid needs 100-420; a blank reverts on blur",
  "features/staff/panels/LinkedConsumableUse.tsx": "begin() refuses an amount below 1",
  "features/staff/platformSpaces/ScheduleDialog.tsx": "canSubmit needs grace days of 1 or more",
};

it("r3 F1: the guard spots a text box converted on saving, and passes one that is checked or required", () => {
  expect(textBlankIsZeroBoxes(`<input type="number" value={draft.price} />; save(Number(draft.price))`)).toEqual([1]);
  expect(textBlankIsZeroBoxes(`<input type="number" value={minutes} />; save(Number(minutes || 0))`)).toEqual([1]);
  expect(textBlankIsZeroBoxes(`<input type="number" value={draft.price} />; ok = draft.price.trim() !== ""; save(Number(draft.price))`)).toEqual([]);
  expect(textBlankIsZeroBoxes(`<input type="number" required value={minutes} />; save(Number(minutes || 0))`)).toEqual([]);
});

it("r3 F1: no number box kept as text saves an emptied value as 0 (decision 2273)", () => {
  const root = join(process.cwd(), "src");
  const offenders = walk(root).flatMap(path => {
    const name = relative(root, path).replace(/\\/g, "/");
    return name in REVIEWED_TEXT_BOXES ? [] : textBlankIsZeroBoxes(readFileSync(path, "utf8")).map(line => `${name}:${line}`);
  });
  expect(offenders).toEqual([]);
}, 30_000);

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
