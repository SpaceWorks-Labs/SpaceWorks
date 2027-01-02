// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";

/**
 * aud-a11y F6 (WCAG 2.1.1, axe `scrollable-region-focusable`): a `<div>` that scrolls a `<table>` (its first child, or
 * one or two wrappers down; r2 F8 also counts `overflow-y-auto` and a `<pre>` that scrolls its own text)
 * must be reachable by keyboard, through `components/ui/ScrollRegion` or a `tabIndex` on the box or the table. The
 * desktop e2e never overflows these boxes, so axe alone does not catch a new one.
 */
const REVIEWED: Record<string, string> = {};

const hasTabIndex = (element: ts.JsxOpeningElement | ts.JsxSelfClosingElement) => element.attributes.properties
  .some(attribute => ts.isJsxAttribute(attribute) && attribute.name.getText() === "tabIndex");

const opening = (node: ts.Node) => ts.isJsxElement(node) ? node.openingElement : ts.isJsxSelfClosingElement(node) ? node : null;

/** The first element child, skipping whitespace text. */
function firstElement(node: ts.JsxElement): ts.JsxElement | ts.JsxSelfClosingElement | null {
  const first = node.children.find(child => !(ts.isJsxText(child) && !child.getText().trim()));
  return first && (ts.isJsxElement(first) || ts.isJsxSelfClosingElement(first)) ? first : null;
}

/** aud-a11y-r2 F8: the table may sit one or two plain wrappers below the scroll box. */
function tableBelow(node: ts.JsxElement): ts.JsxOpeningElement | ts.JsxSelfClosingElement | null {
  let child = firstElement(node);
  for (let depth = 0; child && depth < 3; depth += 1) {
    const tag = opening(child)!;
    if (tag.tagName.getText() === "table") return tag;
    if (hasTabIndex(tag) || !ts.isJsxElement(child)) return null;
    child = firstElement(child);
  }
  return null;
}

const SCROLLS = /\boverflow-([xy]-)?auto\b/;

function unreachable(source: string): number {
  const file = ts.createSourceFile("sample.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let sites = 0;
  const visit = (node: ts.Node): void => {
    const tag = ts.isJsxElement(node) ? node.openingElement : null;
    const name = tag?.tagName.getText();
    const className = tag?.attributes.properties.find(attribute => ts.isJsxAttribute(attribute) && attribute.name.getText() === "className");
    if (tag && className && SCROLLS.test(className.getText()) && !hasTabIndex(tag)) {
      // A <pre> scrolls its own text (r2 F8); a <div> counts when it scrolls a table.
      if (name === "pre") sites += 1;
      else if (name === "div") {
        const table = tableBelow(node as ts.JsxElement);
        if (table && !hasTabIndex(table)) sites += 1;
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return sites;
}

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return name.endsWith(".tsx") && !/\.test\.tsx$/.test(name) ? [path] : [];
  });
}

it("makes every box that scrolls a table reachable by keyboard", () => {
  const root = join(process.cwd(), "src");
  const found = walk(root).flatMap(path => {
    const source = readFileSync(path, "utf8");
    if (!SCROLLS.test(source) || !(source.includes("<table") || source.includes("<pre"))) return [];
    const file = relative(root, path).split(sep).join("/");
    return unreachable(source) && !REVIEWED[file] ? [file] : [];
  });
  expect(found, "wrap the table in <ScrollRegion label=...> (components/ui/ScrollRegion)").toEqual([]);
});

it.each([
  ["a plain scroll box", `const a = <div className="overflow-x-auto"><table /></div>;`, 1],
  ["a two-way scroll box", `const a = <div className="max-h-96 overflow-auto">\n  <table />\n</div>;`, 1],
  ["a focusable box", `const a = <div className="overflow-x-auto" tabIndex={0}><table /></div>;`, 0],
  ["a focusable table", `const a = <div className="overflow-x-auto"><table tabIndex={0} /></div>;`, 0],
  ["a ScrollRegion", `const a = <ScrollRegion label="x"><table /></ScrollRegion>;`, 0],
  // aud-a11y-r2 F8
  ["a scrolling pre", `const a = <pre className="overflow-x-auto"><code>{x}</code></pre>;`, 1],
  ["a focusable pre", `const a = <pre tabIndex={0} className="overflow-auto">{x}</pre>;`, 0],
  ["a vertical scroll box", `const a = <div className="max-h-64 overflow-y-auto"><table /></div>;`, 1],
  ["a wrapper between box and table", `const a = <div className="overflow-x-auto"><div className="min-w-max"><table /></div></div>;`, 1],
  ["a focusable wrapper", `const a = <div className="overflow-x-auto"><div tabIndex={0}><table /></div></div>;`, 0],
])("counts %s", (_name, source, sites) => {
  expect(unreachable(source)).toBe(sites);
});
