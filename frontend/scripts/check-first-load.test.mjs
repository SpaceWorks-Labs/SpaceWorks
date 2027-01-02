import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { BUDGETS, firstLoadHas, firstLoadWith, measure, overBudget } from "./check-first-load.mjs";

/** A build whose entry statically imports `shared.js` and only dynamically `later.js`. */
function build() {
  const dist = mkdtempSync(join(tmpdir(), "first-load-"));
  mkdirSync(join(dist, "assets"));
  const asset = (name, text) => writeFileSync(join(dist, "assets", name), text);
  writeFileSync(join(dist, "index.html"), '<script type="module" src="/assets/index-a.js"></script><link rel="stylesheet" href="/assets/index-a.css">');
  asset("index-a.js", 'import{a}from"./shared-a.js";const later=()=>import("./later-a.js");');
  asset("index-a.css", "body{margin:0}");
  asset("shared-a.js", "export const a=1;");
  asset("later-a.js", "export const b=2;");
  asset("MemberArea-a.js", 'import{a}from"./shared-a.js";import"./hub-a.js";');
  asset("hub-a.js", "export const c=3;");
  return dist;
}

test("counts static imports once and leaves dynamic ones out", () => {
  const sizes = measure(build());
  assert.equal(sizes["first load"].files, 3);
  assert.equal(sizes["member hub"].files, 2);
});

test("fails above a budget and for a surface that has no chunk", () => {
  const sizes = measure(build());
  assert.deepEqual(overBudget(sizes, { "first load": sizes["first load"].gzip }), []);
  assert.match(overBudget(sizes, { "first load": sizes["first load"].gzip - 1 })[0], /budget/);
  assert.match(overBudget(sizes, { "staff console": 1 })[0], /no chunk found/);
});

test("names a first-load file that holds unwanted code, and not a lazy one", () => {
  assert.deepEqual(firstLoadWith(build(), ["const a=1"]), ["shared-a.js"]);
  assert.deepEqual(firstLoadWith(build(), ["const b=2"]), []);
  assert.equal(firstLoadHas(build(), "shared"), true);
  assert.equal(firstLoadHas(build(), "later"), false);
});

test("the command exits with 1 over budget", () => {
  assert.ok(Object.keys(BUDGETS).length >= 3, "the budgets are set");
  // The fixture has no staff console chunk, so the real budgets cannot pass it.
  const run = spawnSync(process.execPath, [join(import.meta.dirname, "check-first-load.mjs"), build()]);
  assert.equal(run.status, 1);
});
