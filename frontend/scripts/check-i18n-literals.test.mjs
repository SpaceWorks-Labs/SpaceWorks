// node --test scripts/check-i18n-literals.test.mjs (local only)
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import ts from "typescript";
import { findUnmarked } from "./i18n-literal-positions.mjs";
import { run, scanGenerators } from "./check-i18n-literals.mjs";

const scan = (code, name = "x.tsx") => findUnmarked(ts.createSourceFile(name, code, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX));

test("unmarked JSX text, attributes, toasts and errors fail", () => {
  const found = scan(`export const A = () => <div aria-label="Close dialog"><p>Save your changes</p></div>;
    toast("Saved the item."); throw new Error("Request failed");
    const STATUS_LABELS = { open: "Open now" };`);
  assert.deepEqual(new Set(found.map((f) => f.category)), new Set(["attribute", "jsx-text", "message", "error", "copy-map"]));
});

test("any Record<string, string> map of prose is a copy map, whatever its name", () => {
  const found = scan(`const KIND: Record<string, string> = { restock: "Restocked", internal_use: "Used in the space" };
    const READ_ONLY = { setting_locked: "The manager locked this." } as Record<string, string>;
    const statuses: Record<string, string> = { pending_prints: "pending", active: "in_progress" };
    const LAZY = (): Record<string, string> => ({ sale: "Sold" });`);
  assert.deepEqual(found.map((f) => f.category), ["copy-map", "copy-map", "copy-map", "copy-map"]);
});

test("a table column header is display copy", () => {
  const found = scan(`const columns = [{ key: "used", header: "Used" }, { key: "limit", header: t\`Limit\` }];`);
  assert.deepEqual(found.map((f) => f.category), ["property"]);
});

test("a function that returns a problem or a note returns display copy (screens-04 F7)", () => {
  const found = scan(`function valueProblem(v) { if (!v) return "Enter a value."; return ""; }
    const stockNote = (n) => { return n ? \`Only \${n} left\` : t\`Sold out\`; };`);
  assert.deepEqual(found.map((f) => f.category), ["label-function", "label-function"]);
});

for (const [prop, copy] of [
  ["pendingLabel", "Saving changes…"],
  ["disabledReason", "Choose a space first."],
  ["consequence", "This will remove the item."],
  ["lead", "Manage your bookings here."],
  ["searchLabel", "Search inventory"],
  ["tagline", "Tools for your next project"],
  ["doneContent", "Your changes were saved."],
]) {
  test(`${prop} flags raw copy and accepts translated copy`, () => {
    const raw = scan(`<Component ${prop}="${copy}" />;
      <Component {...{ ${prop}: "${copy}" }} />;
      function Example({ ${prop} = "${copy}" }) {}`);
    assert.deepEqual(raw, [
      { line: 1, category: "attribute" },
      { line: 2, category: "property" },
      { line: 3, category: "default-prop" },
    ]);
    assert.deepEqual(scan(`<Component ${prop}={t\`${copy}\`} />;
      <Component {...{ ${prop}: t\`${copy}\` }} />;
      function Example({ ${prop} = t\`${copy}\` }) {}`), []);
  });
}

test("copy-named props and `+` joined sentences are display copy (line-web-02-r6 F3)", () => {
  const found = scan(`<X recentTitle="Recent scans" />;
    <img alt={"Photo of " + name} />;
    <X trueLabel={t\`On\`} cameraLabel={t\`Hold the code inside the frame\`} className={"flex " + gap} />;`);
  assert.deepEqual(found, [{ line: 1, category: "attribute" }, { line: 2, category: "attribute" }]);
});

test("English words handed in as a placeholder value are found (line-web-placeholders-r2 F4)", () => {
  const found = scan(`const a = t\`Fingerprint: ${"${ph({ print: key ? key.slice(0, 12) : \"Not enrolled\" })}"}\`;
    const b = t\`${"${ph({ n: quantity })}"} expected${"${ph({ issued: seen ? `, ${count} at issue` : \"\" })}"}\`;
    const c = t\`${"${ph({ charges: words(count, \"pending charge\", \"pending charges\") })}"} to waive\`;
    const d = t\`Use ${"${ph({ numberToken: \"{number:4}\" })}"} by ${"${ph({ who: name ?? t`a staff member` })}"}, ${"${ph({ total: kind === \"Space Fee\" ? 1 : 2 })}"}\`;`);
  assert.deepEqual(found, [1, 2, 3, 3].map(line => ({ line, category: "placeholder" })));
});

test("English words that reach a sentence through a local are found (line-web-placeholders-r3 F3)", () => {
  const found = scan(`function label(v) {
      const count = v.n ? \` · ${"${v.n}"} left\` : "";
      const who = v.name || "One item";
      const key = v.kind === "Space Fee" ? v.a : v.b;
      const safe = v.name || t\`Someone\`;
      return [t\`Low${"${count}"}\`, t\`${"${ph({ who })}"} is gone\`, t\`${"${key}"} by ${"${safe}"}\`, rows.map((who) => t\`Hello ${"${who}"}\`)];
    }`);
  assert.deepEqual(found, [2, 3].map(line => ({ line, category: "placeholder" })));
});

test("a sentence returned by any function is display copy (screens-01b-r2 F6)", () => {
  const found = scan(`import { t } from "@lingui/core/macro";
    export function validatePlanForm(name: string) { if (!name) return "Give the plan a name."; return null; }
    export const validateDays = (max: number) => \`Use a number up to \${max}.\`;
    export function validateCode(code: string) { return code ? "invalid_code" : t\`Enter the code.\`; }
    export function kind() { return "Primary action"; }`);
  assert.deepEqual(found.map(({ line, category }) => [line, category]), [[2, "label-function"], [3, "label-function"]]);
});

test("marked, code-like and reasoned literals pass", () => {
  const found = scan(`import { t } from "@lingui/core/macro";
    export const A = () => <div aria-label={t\`Close dialog\`} className="flex gap-2"><p>{t\`Save\`}</p></div>;
    const x = { label: "primary-action" };
    // i18n-ignore: protocol value echoed by the API
    const y = { label: "Bearer Token" };`);
  assert.deepEqual(found, []);
});

test("a generator that emits a raw fallback into an excluded path fails", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gen-"));
  const script = path.join(dir, "fake-generator.mjs");
  fs.writeFileSync(script, `import fs from "node:fs"; fs.writeFileSync(process.env.FAKE_OUT, 'export function f() { throw new Error("Request failed"); }\\n');`);
  const findings = scanGenerators([{ script, env: "FAKE_OUT", name: "fake.ts" }], dir);
  assert.equal(findings.length, 1);
  assert.match(findings[0], /error$/);
});

test("the live tree is clean", () => {
  assert.deepEqual(run(), []);
});
